"""처방 서식 API 라우터 — 찾기·얹기·내 서식 저장·지우기(001-N10).

얹기 응답은 화면 계약 ``AppliedFormula``(ADR-002 2-6 #13)의 모양이다. 숫자는 전부 ``format_exact``
문자열이고 ``null``은 "화면의 현재 값을 건드리지 않는다"이다. 두 테이블의 복용주의 ``NULL`` 뜻
차이는 서버가 흡수한다(``formulary``·``userformula``).

화면은 질의어·처방명을 다듬지 않고 보낸다. 정규화는 서버의 ``textnorm.clean`` 한 곳이다(ADR-002 3-5).
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from typing import Annotated, Literal, Union

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from yakdong_rx import (
    db,
    exthost,
    formulary,
    prescriptions,
    routes_common,
    rules,
    settings,
    sheetmap,
    textnorm,
    userformula,
)
from yakdong_rx import extension as ext
from yakdong_rx.prescriptions import DraftItem as ItemDraft
# 얹기 모양은 처방전 라우터가 갖는다 — 과거 처방의 약재만 얹기(ADR-005 결정 4-4)가 같은 모양을 쓰고,
# 이 모듈이 처방전 라우터를 읽으므로 거꾸로 읽으면 순환한다.
from yakdong_rx.routes_rx import AppliedFormulaOut, AppliedItemOut, DraftItem, MessageOut, RowId, RowIdPath, Text
from yakdong_rx.routes_rx import applied_out as _applied_out

logger = logging.getLogger(__name__)

# 접두·태그 줄은 001-N18이 쓰고 이후 아무도 고치지 않는다(ADR-002 2-2).
router = APIRouter(prefix="/api/formula", tags=["formula"])

SettingsSnapshot = Annotated[settings.Settings, Depends(routes_common.settings_snapshot)]

# 찾기 한 번의 후보 상한. 내 서식이 먼저 `userformula.USER_LIMIT`까지, 남는 자리를 기본 서식이 채운다.
# 서식 출처가 등록돼 있으면 기본 서식은 `TEMPLATE_LIMIT_WITH_SOURCE`까지만 받고 나머지가 확장 서식 몫이다
# (ADR-004 11-4).
_TOTAL_LIMIT = 20
TEMPLATE_LIMIT_WITH_SOURCE = 10
#: 확장 서식 찾기를 기다리는 상한(초, 11-2). 넘기면 확장 몫은 비고 ``unavailable``에 실린다.
SOURCE_SEARCH_TIMEOUT = 1.0
# 확장이 돌려준 줄 중 살펴보는 상한 — 어긋난 줄만 끝없이 나와도 순회가 길어지지 않게.
_MAX_SCANNED = 200
# 터무니없이 큰 요청을 받지 않는 문턱. 30줄 넘침은 저장 검증이 문장으로 막는다.
_MAX_ITEMS = 100


# --------------------------------------------------------------------------- 모양


class FormulaCandidate(BaseModel):
    """찾기 후보. ``origin``으로 어느 서식인지 가른다 — 얹기·지우기 경로가 다르다."""

    origin: Literal["user", "template"]
    id: int
    formula_name: str
    formula_source: str | None
    #: 참이면 얹을 때 복용주의를 건드리지 않는 내 서식 — 화면이 「복용주의 그대로」 딱지를 단다(ADR-007 5-1).
    caution_kept: bool = False


class ExtFormulaCandidate(BaseModel):
    """확장 서식 후보(ADR-004 11-5). ``id``는 확장 몫 안의 순번이고 얹기는 ``ref``로 한다."""

    origin: Literal["ext"]
    id: int
    formula_name: str
    formula_source: str | None
    ext_id: str
    ref: str
    badge: str


class SearchOut(BaseModel):
    candidates: list[Annotated[Union[FormulaCandidate, ExtFormulaCandidate], Field(discriminator="origin")]]
    #: 지금 찾지 못한 서식 출처의 이름. 비지 않으면 화면이 한 줄로 알린다.
    unavailable: list[str]


class FormulaDraftIn(BaseModel):
    """서식으로 저장할 처방전 칸 — 사람이 친 문자열 그대로. 그램 칸이 없다(서버가 다시 계산한다)."""

    formula_name: Text = ""
    formula_source: Text = ""
    chub_count: Text = ""
    dose_cc: Text = ""
    po_count: Text = ""
    don_to_gram: Text = ""
    items: list[DraftItem] = Field(default_factory=list, max_length=_MAX_ITEMS)
    caution_tags: list[Text] = Field(default_factory=list, max_length=len(sheetmap.CAUTION_ITEMS))


class SaveUserIn(BaseModel):
    formula: FormulaDraftIn
    #: 같은 이름이 있을 때 덮어쓸지. 거짓이면 409로 먼저 묻는다.
    overwrite: bool = False


class SaveFromPrescriptionIn(BaseModel):
    """찾기 결과 줄 서식 저장(ADR-009 8-1) — 처방 번호·이름 칸 글자·덮어쓰기 여부뿐이다. 숫자·그램을 받지 않는다."""

    prescription_id: RowId
    formula_name: Text = ""
    overwrite: bool = False


# 찾기 결과 줄의 이름 칸 거절 문장(DECISIONS-010 7·10). 화면이 머리말을 붙인다.
_FROM_PRESCRIPTION_REASONS = {
    userformula.NO_NAME_MESSAGE: "서식 이름이 비어 있습니다.",
    userformula.NAME_TOO_LONG_MESSAGE: f"서식 이름이 너무 깁니다 — {rules.MAX_SHORT_TEXT}자 이내로 줄여 주세요.",
}


class SavedUserOut(BaseModel):
    id: int
    formula_name: str
    replaced: bool


class SaveUserBlockedOut(BaseModel):
    blocking: list[str]


# --------------------------------------------------------------------------- 변환


def _not_found() -> JSONResponse:
    return JSONResponse(status_code=404, content={"message": "서식을 찾지 못했습니다."})


# --------------------------------------------------------------------------- 라우트


def _hit_ok(hit: object) -> bool:
    """확장 줄 하나가 글자 수·타입 상한 안인가(11-1·11-4). 어긋난 줄은 그 줄만 뺀다."""
    if not isinstance(hit, ext.SourceHit):
        return False
    fields = (hit.ref, hit.name, hit.source, hit.badge)
    if not all(isinstance(value, str) for value in fields):
        return False
    return (
        0 < len(hit.ref) <= ext.MAX_REF
        and 0 < len(textnorm.clean(hit.name)) <= ext.MAX_SOURCE_TEXT
        and len(hit.source) <= ext.MAX_SOURCE_TEXT
        and len(hit.badge) <= ext.MAX_SOURCE_LABEL
    )


async def _source_hits(
    registry: exthost.Registry, reg: exthost.Registered, query: str
) -> tuple[list[ext.SourceHit], list[str]]:
    """확장 서식 찾기. 어떤 실패도 올리지 않는다 — 확장 몫이 비고 출처 이름이 ``unavailable``에 실린다."""
    source = reg.formula_source
    assert source is not None
    missed = ([], [source.label])
    try:
        raw = await registry.call(reg, source.search, query, _TOTAL_LIMIT, timeout=SOURCE_SEARCH_TIMEOUT)
    except ext.FormulaSourceNotReady:
        return missed  # 치는 동안 줄마다 쌓이므로 로그에 남기지 않는다
    except (exthost.Busy, TimeoutError):
        return missed
    except Exception as exc:  # noqa: BLE001 - 확장 예외는 무엇이든 확장 몫만 비운다
        registry.log_failure(reg, "formula_search", exc)
        return missed
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        registry.log_failure(reg, "formula_search", TypeError("not a sequence"))
        return missed
    hits: list[ext.SourceHit] = []
    dropped = 0
    for hit in raw[:_MAX_SCANNED]:
        if len(hits) >= _TOTAL_LIMIT:
            break
        if _hit_ok(hit):
            hits.append(hit)
        else:
            dropped += 1
    if dropped:
        # 이름을 싣지 않는다 — 종류와 수만.
        logger.warning("확장 서식 줄을 뺐습니다 (ext=%s, count=%d)", reg.extension.id, dropped)
    return hits, []


@router.get("/search")
async def search(request: Request, q: str = "") -> SearchOut:
    """처방명 찾기 — 내 서식이 먼저, 남는 자리를 기본 서식이, 서식 출처가 있으면 그 뒤를 확장 서식이 채운다.

    긴 질의어를 422로 거절하지 않는다 — 처방명 상한을 넘는 부분은 서버가 잘라 찾는다
    (``formulary.normalize_query``). 화면은 친 글자를 다듬지 않는다.

    내 서식·기본 서식(DB)은 공용 풀에서, 확장 찾기는 그 확장의 일꾼에서 **동시에** 돈다. 확장이 죽거나
    느려도 내 서식·기본 서식 후보는 언제나 뜬다(ADR-004 11-2).
    """
    normalized = formulary.normalize_query(q)
    if not normalized:
        return SearchOut(candidates=[], unavailable=[])
    registry: exthost.Registry = request.app.state.ext
    owner = registry.source_owner

    def from_db() -> tuple[list[formulary.Suggestion], list[formulary.Suggestion]]:
        with db.connect() as conn:
            user = userformula.search(conn, normalized, limit=min(userformula.USER_LIMIT, _TOTAL_LIMIT))
            room = _TOTAL_LIMIT - len(user)
            if owner is not None:
                room = min(room, TEMPLATE_LIMIT_WITH_SOURCE)
            template = formulary.search_templates(conn, normalized, limit=room)
        return user, template

    if owner is None:
        user, template = await run_in_threadpool(from_db)
        hits: list[ext.SourceHit] = []
        unavailable: list[str] = []
    else:
        (user, template), (hits, unavailable) = await asyncio.gather(
            run_in_threadpool(from_db), _source_hits(registry, owner, normalized)
        )
    room = max(0, _TOTAL_LIMIT - len(user) - len(template))
    badge_default = owner.formula_source.label if owner is not None and owner.formula_source else ""
    return SearchOut(
        candidates=[
            *(FormulaCandidate(origin="user", **s.__dict__) for s in user),
            *(FormulaCandidate(origin="template", **s.__dict__) for s in template),
            *(
                ExtFormulaCandidate(
                    origin="ext",
                    id=n,
                    formula_name=textnorm.clean(hit.name),
                    formula_source=textnorm.clean(hit.source) or None,
                    ext_id=owner.extension.id,
                    ref=hit.ref,
                    badge=textnorm.clean(hit.badge) or badge_default,
                )
                for n, hit in enumerate(hits[:room], start=1)
                if owner is not None
            ),
        ],
        unavailable=unavailable,
    )


@router.get("/template/{template_id}", responses={404: {"model": MessageOut}})
def template_applied(template_id: RowIdPath) -> AppliedFormulaOut:
    """기본 서식 1건을 얹기 모양으로. 읽기만 한다 — 서식은 복사되어 처방전에 들어간다."""
    with db.connect() as conn:
        found = formulary.applied_template(conn, template_id)
    if found is None:
        return _not_found()  # type: ignore[return-value]
    return _applied_out(found)


@router.get("/user/{formula_id}", responses={404: {"model": MessageOut}})
def user_applied(formula_id: RowIdPath) -> AppliedFormulaOut:
    with db.connect() as conn:
        found = userformula.applied(conn, formula_id)
    if found is None:
        return _not_found()  # type: ignore[return-value]
    return _applied_out(found)


@router.post(
    "/user",
    responses={422: {"model": SaveUserBlockedOut}, 409: {"model": MessageOut}},
)
def save_user(body: SaveUserIn, snapshot: SettingsSnapshot) -> SavedUserOut:
    """현재 처방전을 내 서식으로 저장. 같은 이름이면 ``overwrite`` 없이는 409로 묻는다."""
    f = body.formula
    draft = userformula.Draft(
        formula_name=f.formula_name,
        formula_source=f.formula_source,
        chub_count=f.chub_count,
        dose_cc=f.dose_cc,
        po_count=f.po_count,
        don_to_gram=f.don_to_gram,
        items=tuple(ItemDraft(herb_name=i.herb_name, processing=i.processing, don=i.don) for i in f.items),
        caution_tags=tuple(f.caution_tags),
    )
    with db.connect() as conn:
        try:
            saved = userformula.save(conn, draft, settings=snapshot, overwrite=body.overwrite)
        except userformula.Blocked as exc:
            return JSONResponse(status_code=422, content={"blocking": exc.reasons})  # type: ignore[return-value]
        except userformula.NameTaken:
            return JSONResponse(  # type: ignore[return-value]
                status_code=409, content={"message": "같은 이름의 서식이 이미 있습니다."}
            )
    return SavedUserOut(id=saved.id, formula_name=saved.formula_name, replaced=saved.replaced)


@router.post(
    "/user/from-prescription",
    responses={422: {"model": SaveUserBlockedOut}, 409: {"model": MessageOut}, 404: {"model": MessageOut}},
)
def save_user_from_prescription(body: SaveFromPrescriptionIn, snapshot: SettingsSnapshot) -> SavedUserOut:
    """찾기 결과 줄의 처방을 내 서식으로 저장(ADR-009 8-2). 장부를 읽기만 하고 쓰기는 ``userformula.save`` 하나다."""
    with db.connect() as conn:
        loaded = prescriptions.load(conn, body.prescription_id)
        if loaded is None or loaded.deleted:
            return JSONResponse(  # type: ignore[return-value]
                status_code=404, content={"message": "그 처방을 찾지 못했습니다."}
            )
        draft = userformula.from_prescription(loaded, body.formula_name)
        try:
            saved = userformula.save(conn, draft, settings=snapshot, overwrite=body.overwrite)
        except userformula.Blocked as exc:
            reasons = [_FROM_PRESCRIPTION_REASONS.get(reason, reason) for reason in exc.reasons]
            return JSONResponse(status_code=422, content={"blocking": reasons})  # type: ignore[return-value]
        except userformula.NameTaken:
            return JSONResponse(  # type: ignore[return-value]
                status_code=409, content={"message": "같은 이름의 서식이 이미 있습니다."}
            )
    return SavedUserOut(id=saved.id, formula_name=saved.formula_name, replaced=saved.replaced)


@router.post("/user/{formula_id}/delete", responses={404: {"model": MessageOut}})
def delete_user(formula_id: RowIdPath) -> MessageOut:
    with db.connect() as conn:
        name = userformula.delete(conn, formula_id)
    if name is None:
        return _not_found()  # type: ignore[return-value]
    return MessageOut(message="서식을 지웠습니다.")
