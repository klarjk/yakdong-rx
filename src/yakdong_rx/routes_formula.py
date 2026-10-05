"""처방 서식 API 라우터 — 찾기·얹기·내 서식 저장·지우기(001-N10).

얹기 응답은 화면 계약 ``AppliedFormula``(ADR-002 2-6 #13)의 모양이다. 숫자는 전부 ``format_exact``
문자열이고 ``null``은 "화면의 현재 값을 건드리지 않는다"이다. 두 테이블의 복용주의 ``NULL`` 뜻
차이는 서버가 흡수한다(``formulary``·``userformula``).

화면은 질의어·처방명을 다듬지 않고 보낸다. 정규화는 서버의 ``textnorm.clean`` 한 곳이다(ADR-002 3-5).
"""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from yakdong_rx import db, formulary, routes_common, settings, sheetmap, userformula
from yakdong_rx.prescriptions import DraftItem as ItemDraft
from yakdong_rx.routes_rx import DraftItem, MessageOut, RowIdPath, Text

# 접두·태그 줄은 001-N18이 쓰고 이후 아무도 고치지 않는다(ADR-002 2-2).
router = APIRouter(prefix="/api/formula", tags=["formula"])

SettingsSnapshot = Annotated[settings.Settings, Depends(routes_common.settings_snapshot)]

# 찾기 한 번의 후보 상한. 내 서식이 먼저 `userformula.USER_LIMIT`까지, 남는 자리를 기본 서식이 채운다.
_TOTAL_LIMIT = 20
# 터무니없이 큰 요청을 받지 않는 문턱. 30줄 넘침은 저장 검증이 문장으로 막는다.
_MAX_ITEMS = 100


# --------------------------------------------------------------------------- 모양


class FormulaCandidate(BaseModel):
    """찾기 후보. ``origin``으로 어느 서식인지 가른다 — 얹기·지우기 경로가 다르다."""

    origin: Literal["user", "template"]
    id: int
    formula_name: str
    formula_source: str | None


class SearchOut(BaseModel):
    candidates: list[FormulaCandidate]


class AppliedItemOut(BaseModel):
    herb_name: str
    processing: str
    don: str | None


class AppliedFormulaOut(BaseModel):
    """화면 계약 ``AppliedFormula``. ``caution_tags``: ``[]`` = 전부 해제, ``null`` = 건드리지 않음."""

    formula_name: str
    formula_source: str | None
    chub_count: str | None
    dose_cc: str | None
    po_count: str | None
    don_to_gram: str | None
    caution_tags: list[str] | None
    items: list[AppliedItemOut]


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


class SavedUserOut(BaseModel):
    id: int
    formula_name: str
    replaced: bool


class SaveUserBlockedOut(BaseModel):
    blocking: list[str]


# --------------------------------------------------------------------------- 변환


def _applied_out(found: formulary.Applied) -> AppliedFormulaOut:
    return AppliedFormulaOut(
        formula_name=found.formula_name,
        formula_source=found.formula_source,
        chub_count=found.chub_count,
        dose_cc=found.dose_cc,
        po_count=found.po_count,
        don_to_gram=found.don_to_gram,
        caution_tags=None if found.caution_tags is None else list(found.caution_tags),
        items=[
            AppliedItemOut(herb_name=i.herb_name, processing=i.processing, don=i.don)
            for i in found.items
        ],
    )


def _not_found() -> JSONResponse:
    return JSONResponse(status_code=404, content={"message": "서식을 찾지 못했습니다."})


# --------------------------------------------------------------------------- 라우트


@router.get("/search")
def search(q: str = "") -> SearchOut:
    """처방명 찾기 — 내 서식이 먼저, 남는 자리를 기본 서식이 채운다.

    긴 질의어를 422로 거절하지 않는다 — 처방명 상한을 넘는 부분은 서버가 잘라 찾는다
    (``formulary.normalize_query``). 화면은 친 글자를 다듬지 않는다.
    """
    with db.connect() as conn:
        user = userformula.search(conn, q, limit=min(userformula.USER_LIMIT, _TOTAL_LIMIT))
        template = formulary.search_templates(conn, q, limit=_TOTAL_LIMIT - len(user))
    return SearchOut(
        candidates=[
            *(FormulaCandidate(origin="user", **s.__dict__) for s in user),
            *(FormulaCandidate(origin="template", **s.__dict__) for s in template),
        ]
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


@router.post("/user/{formula_id}/delete", responses={404: {"model": MessageOut}})
def delete_user(formula_id: RowIdPath) -> MessageOut:
    with db.connect() as conn:
        name = userformula.delete(conn, formula_id)
    if name is None:
        return _not_found()  # type: ignore[return-value]
    return MessageOut(message="서식을 지웠습니다.")
