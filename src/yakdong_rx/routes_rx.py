"""처방전 API 라우터 — 미리보기·저장·열기·지우기·되살리기·발행(001-N7).

화면은 **편집 상태(사람이 친 문자열)만** 보낸다. 계산·정규화·검증은 서버가 한다(ADR-002 3).
입력칸으로 돌아가는 숫자는 전부 ``format_exact`` 문자열이다 — 스키마에서 ``str``로 둬 화면이
숫자를 문자열로 바꿀 일이 없게 한다(ADR-002 3-4).

저장 응답의 모양(ADR-002 3-8):

- ``422`` ``{blocking, warnings}`` — 막는 사유. 저장하지 않았다.
- ``409`` ``{warnings}`` — 경고만 있고 ``confirm_warnings``가 거짓. 저장하지 않았다. 화면은 오류가
  아니라 확인 대화상자로 보이고, 확인하면 같은 편집 상태에 ``confirm_warnings: true``를 붙여 다시 보낸다.
"""
from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, replace
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from yakdong_rx import extension as ext
from yakdong_rx import (
    compare,
    db,
    exthost,
    formulary,
    herbs,
    infoboard,
    numfmt,
    patients,
    prescriptions,
    publish,
    routes_common,
    rules,
    settings,
    sheetmap,
    textnorm,
    userformula,
)
from yakdong_rx.routes_patient import MAX_ROW_ID, PatientRef, to_ref

# 접두·태그 줄은 001-N18이 쓰고 이후 아무도 고치지 않는다(ADR-002 2-2).
router = APIRouter(prefix="/api/prescription", tags=["prescription"])

# 요청 크기의 문턱. 칸별 길이 규칙은 `rules.validate_for_save`가 문장으로 막고, 이 값들은
# 터무니없이 큰 요청을 받지 않는 문턱일 뿐이다. 약재 줄 수는 30줄 넘침을 검증이 문장으로
# 알릴 수 있게 넉넉히 둔다.
_MAX_TEXT = 1000
_MAX_ITEMS = 100
#: 처방 찾기 입력 칸 하나의 상한(ADR-009 1-1). 환자 찾기와 같은 값을 따로 둔다.
_FIND_MAX_FIELD = 200

#: 발행 위치 확장 호출 상한(초, ADR-004 12-6). 망 드라이브의 큰 보관 폴더 나열을 자르지 않는다.
PLACE_TIMEOUT = 10.0

SettingsSnapshot = Annotated[settings.Settings, Depends(routes_common.settings_snapshot)]
Text = Annotated[str, Field(max_length=_MAX_TEXT)]

# 행 번호(경로·본문). 상한은 `routes_patient.MAX_ROW_ID` 하나다.
RowIdPath = Annotated[int, Path(ge=1, le=MAX_ROW_ID)]
RowId = Annotated[int, Field(ge=1, le=MAX_ROW_ID)]
RowIdQuery = Annotated[int, Query(ge=1, le=MAX_ROW_ID)]


# --------------------------------------------------------------------------- 모양


class DraftItem(BaseModel):
    herb_name: Text = ""
    processing: Text = ""
    don: Text = ""


class LiquidAuto(BaseModel):
    """자동 계산. **숫자 칸이 스키마에 없다** — 화면이 계산한 총물량을 받을 자리가 없다."""

    model_config = ConfigDict(extra="forbid")
    liquid_source: Literal["auto"]


class LiquidManual(BaseModel):
    """사람이 직접 넣은 총물량 두 줄. 서버가 검증·파싱한다(ADR-001 §3-3)."""

    model_config = ConfigDict(extra="forbid")
    liquid_source: Literal["manual"]
    total_liquid_cc: Text
    total_liquid2_cc: Text


class DraftIn(BaseModel):
    """처방전 편집 상태 — 사람이 친 문자열 그대로. 계산 결과 칸이 없다."""

    pres_date: Text = ""
    formula_name: Text = ""
    formula_source: Text = ""
    medicine_kind_slot: int | None = None
    chub_count: Text = ""
    dose_cc: Text = ""
    po_count: Text = ""
    don_to_gram: Text = ""
    items: list[DraftItem] = Field(default_factory=list, max_length=_MAX_ITEMS)
    liquid: Annotated[LiquidAuto | LiquidManual, Field(discriminator="liquid_source")]
    caution_tags: list[Text] = Field(default_factory=list, max_length=len(sheetmap.CAUTION_ITEMS))
    reference_tags: list[Text] = Field(
        default_factory=list, max_length=len(sheetmap.REFERENCE_ITEMS)
    )
    reference: Text = ""
    etc_caution: Text = ""
    memo: Text = ""
    payment_amount: Text = ""
    payment_date: Text = ""
    payment_method: Literal["cash", "card"] | None = None


class DraftOut(BaseModel):
    """서버가 화면에 돌려주는 편집 상태. 숫자는 전부 ``format_exact`` 문자열이다."""

    pres_date: str
    formula_name: str
    formula_source: str
    medicine_kind_slot: int | None
    chub_count: str
    dose_cc: str
    po_count: str
    don_to_gram: str
    items: list[DraftItem]
    liquid_source: Literal["auto", "manual"]
    total_liquid_cc: str
    total_liquid2_cc: str
    caution_tags: list[str]
    reference_tags: list[str]
    reference: str
    etc_caution: str
    memo: str
    payment_amount: str
    payment_date: str
    payment_method: Literal["cash", "card"] | None


class KindOption(BaseModel):
    """약종 한 칸. 고르면 세 칸이 이 문자열 그대로 채워진다(``format_exact``)."""

    slot: int
    name: str
    chub_count: str
    dose_cc: str
    po_count: str


class TagOption(BaseModel):
    key: str
    label: str


class Options(BaseModel):
    """처방전 화면이 처음 읽는 것 — 새 처방의 처음 상태 · 이름이 있는 약종 · 태그 12개 문구 ·
    총물량 둘째 식 사용 여부(끄면 화면이 둘째 줄을 숨긴다) · 앱 안 인쇄가 발행과 같이 따르는 결제 정보
    인쇄·흑백 인쇄 설정."""

    new_draft: DraftOut
    kinds: list[KindOption]
    caution_items: list[TagOption]
    reference_items: list[TagOption]
    liquid2_enabled: bool
    payment_print: bool
    mono_print: bool


class TidyOut(BaseModel):
    """칸을 벗어난 뒤 그 칸에 넣을 문자열 — 저장한 뒤 열면 돌아올 값과 같다. ``null``은 바꾸지 않음."""

    pres_date: str | None
    payment_amount: str | None


class PreviewOut(BaseModel):
    """미리보기 — 저장되지 않는다. ``grams``는 편집 상태의 약재 줄과 같은 순서다.

    ``liquid_exact``는 직접 입력으로 바꿀 때 입력칸에 넣을 폼 복귀 문자열이다. 입력에 숫자로
    읽히지 않는 칸이 있으면 ``null``이다.
    """

    grams: list[str | None]
    don_sum: str | None
    total_herb_g: str
    total_liquid_cc_1: str
    total_liquid_cc_2: str
    liquid_exact: list[str] | None
    warnings: list[str]
    tidy: TidyOut


class PrescriptionOut(BaseModel):
    id: int
    revision: int
    deleted: bool
    patient: PatientRef
    patient_no: str
    patient_name: str
    name_changed: bool
    draft: DraftOut
    #: 엑셀에서 가져온 뒤 다시 저장하지 않은 처방 — 화면이 원본 값 경고 띠를 띄운다(ADR-003 §6-7).
    imported_original: bool
    #: 미발행 표시(ADR-004 결정 17-2). 저장 응답에서는 언제나 참이다.
    unexported: bool


class CopyOut(BaseModel):
    """과거 처방을 복사한 새 초안. 처방 번호가 없다 — 저장하면 새 행이 생긴다(ADR-004 결정 17-1)."""

    patient: PatientRef
    draft: DraftOut


class NewPatientIn(BaseModel):
    """저장 때 등록(ADR-004 §5-3). 차트번호는 싣지 않는다 — 서버가 지목 기록에서 꺼낸다."""

    pick_id: str = Field(min_length=1, max_length=64)
    name: str = Field(max_length=200)


class SaveIn(BaseModel):
    """``patient_id``와 ``new_patient``는 정확히 하나만 온다. ``new_patient``는 새 처방에만."""

    prescription_id: RowId | None = None
    patient_id: RowId | None = None
    new_patient: NewPatientIn | None = None
    confirm_warnings: bool = False
    draft: DraftIn


class SavedOut(BaseModel):
    prescription: PrescriptionOut
    #: 상단 띠의 「저장됨 HH:MM」 — 서버 시각이다.
    saved_at: str


class SaveBlockedOut(BaseModel):
    blocking: list[str]
    warnings: list[str]
    #: 저장 때 등록이 거절된 칸(ADR-004 §5-3의 3). 그 밖의 거절에는 없다.
    field: Literal["chart_no", "name"] | None = None


class NeedsConfirmOut(BaseModel):
    warnings: list[str]


class MessageOut(BaseModel):
    message: str


class DeleteIn(BaseModel):
    patient_id: RowId


class DeletedEntryOut(BaseModel):
    id: int
    deleted_at: str
    date: str
    patient_no: str
    patient_name: str
    formula_name: str


class DeletedListOut(BaseModel):
    entries: list[DeletedEntryOut]
    total: int


class PatientEntryOut(BaseModel):
    id: int
    date: str
    formula_name: str
    unexported: bool


class PatientListOut(BaseModel):
    entries: list[PatientEntryOut]
    total: int
    #: 지우지 않은 처방 가운데 가장 늦은 처방일(목록과 같은 표기). 없으면 ``null``.
    latest_date: str | None


class HerbSuggestions(BaseModel):
    names: list[str]


class FoundRowOut(BaseModel):
    """처방 찾기 한 줄(ADR-009 1-2). 네 동작이 모두 ``id``만 쓴다."""

    id: int
    date: str
    formula_name: str
    formula_source: str | None
    chub_count: str | None
    patient: PatientRef
    #: 가져온 뒤 한 번도 다시 저장하지 않은 처방 — 처방 읽기 응답의 같은 이름 칸과 같은 뜻.
    imported_original: bool


class FoundPeriodOut(BaseModel):
    """서버가 읽은 기간의 화면 표기 — 표시 전용. 화면은 기간 칸에 되써 넣지 않는다."""

    start: str | None
    end: str | None


class PrescriptionFoundOut(BaseModel):
    rows: list[FoundRowOut]
    #: 상한 밖에 더 있다 — 질의·기간을 좁혀야 한다.
    more: bool
    period: FoundPeriodOut


class ExportOut(BaseModel):
    """발행 결과. 만든 파일은 열지 않는다 — 종이는 앱 안 인쇄로 찍는다(DEV_PLAN-005 전제 10)."""

    file_name: str
    warnings: list[str]
    missing_highlights: int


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


# ── 비교(ADR-005 결정 2) ──

#: 담는 수 상한(ADR-005 결정 1-3). 화면의 한도와 따로 지킨다.
MAX_COMPARE_PICKS = 3
#: 확장 서식 칸을 기다리는 상한(초, 결정 3-2) — 서식 찾기와 같다. 얹기의 5초가 아니다.
COMPARE_SOURCE_TIMEOUT = 1.0

_GONE_FORMULA = "그 서식을 찾지 못했습니다 — 다시 찾아 담아 주세요"
_GONE_PRESCRIPTION = "그 처방이 지워져 불러오지 못했습니다"
APPLY_NOTE_FORMULA = "처방명·약재만 얹습니다 — 첩수·용량·결제·복용주의·메모는 옮기지 않습니다"


class PickUser(BaseModel):
    kind: Literal["user"]
    id: RowId


class PickTemplate(BaseModel):
    kind: Literal["template"]
    id: RowId


class PickPrescription(BaseModel):
    kind: Literal["prescription"]
    id: RowId


class PickExt(BaseModel):
    kind: Literal["ext"]
    ext_id: str = Field(pattern=ext.ID_PATTERN.pattern)
    ref: str = Field(min_length=1, max_length=ext.MAX_REF)


ComparePick = Annotated[
    PickUser | PickTemplate | PickPrescription | PickExt, Field(discriminator="kind")
]


class CompareIn(BaseModel):
    """작성 중 초안(없으면 ``null``)과 담은 참조. 판 번호는 싣지 않는다 — 대조는 화면 열쇠가 한다(결정 2-5)."""

    draft: DraftIn | None = None
    #: 처방전의 지금 환자 — 과거 처방 칸의 얹기 갈래(``apply_as``) 판정에만 쓴다.
    patient_id: RowId | None = None
    picks: list[ComparePick] = Field(default_factory=list, max_length=MAX_COMPARE_PICKS)


class CompareCounts(BaseModel):
    same: int
    diff: int
    extra: int
    missing: int


class CompareItemOut(BaseModel):
    """칸의 약재 한 줄. 수치(법제)는 싣지 않는다(결정 2-3)."""

    no: int
    herb_name: str
    don: str
    gram: str
    mark: Literal["extra", "more", "less", "diff"] | None


class CompareColumnOut(BaseModel):
    status: Literal["ok"]
    title: str
    badge: str
    #: 담은 칸은 ``같음 a · 다름 b · 더 있음 c · 없음 d``(작성 중이 없으면 ``null``), 작성 중 칸은 ``약재 n종 · m첩``.
    summary: str | None
    counts: CompareCounts | None
    chub_count: str
    herb_count: str
    total_herb_g: str
    #: 과거 처방 칸만 값이 있다(결정 4-4).
    apply_as: Literal["copy", "formula"] | None
    apply_note: str | None
    items: list[CompareItemOut]


class CompareUnreadableOut(BaseModel):
    status: Literal["unreadable"]
    reason: Literal["busy", "gone", "invalid"]
    message: str
    retry: bool


class AlignedRowOut(BaseModel):
    """``cells[0]``은 작성 중 칸, ``cells[i+1]``은 ``columns[i]``의 ``no``. 그 칸에 없으면 ``null``."""

    cells: list[int | None]
    all_same: bool


class CompareOut(BaseModel):
    draft: CompareColumnOut | None
    columns: list[Annotated[CompareColumnOut | CompareUnreadableOut, Field(discriminator="status")]]
    #: 「같은 약재 같은 줄」. 원래 순서는 각 칸의 ``items`` 순서 그대로다.
    rows: list[AlignedRowOut]
    #: 용량까지 같은 줄 수 — [차이 나는 줄만]의 「같은 약재 N줄 숨김」.
    same_rows: int


# ── 정보판(ADR-005 결정 5) ──


class InfoHerbOut(BaseModel):
    name: str
    count: str
    bar: int


class InfoFormulaOut(BaseModel):
    name: str
    badge: str | None
    count: str


class InfoBoardOut(BaseModel):
    """숫자는 천 단위 쉼표 문자열이다. 환자 이름·차트번호를 싣지 않는다."""

    patients: str
    prescriptions: str
    user_formulas: str
    this_month: str
    herbs_caption: str
    herbs: list[InfoHerbOut]
    formulas_caption: str
    formulas: list[InfoFormulaOut]


# --------------------------------------------------------------------------- 변환


def _to_draft(body: DraftIn) -> prescriptions.Draft:
    manual = body.liquid if isinstance(body.liquid, LiquidManual) else None
    return prescriptions.Draft(
        pres_date=body.pres_date,
        formula_name=body.formula_name,
        formula_source=body.formula_source,
        medicine_kind_slot=body.medicine_kind_slot,
        chub_count=body.chub_count,
        dose_cc=body.dose_cc,
        po_count=body.po_count,
        don_to_gram=body.don_to_gram,
        items=tuple(
            prescriptions.DraftItem(herb_name=i.herb_name, processing=i.processing, don=i.don)
            for i in body.items
        ),
        liquid_source=body.liquid.liquid_source,
        liquid_manual=None if manual is None else (manual.total_liquid_cc, manual.total_liquid2_cc),
        caution_tags=tuple(body.caution_tags),
        reference_tags=tuple(body.reference_tags),
        reference=body.reference,
        etc_caution=body.etc_caution,
        memo=body.memo,
        payment_amount=body.payment_amount,
        payment_date=body.payment_date,
        payment_method=body.payment_method,
    )


def _draft_out(draft: prescriptions.Draft) -> DraftOut:
    liquid1, liquid2 = draft.liquid_manual or ("", "")
    return DraftOut(
        pres_date=draft.pres_date,
        formula_name=draft.formula_name,
        formula_source=draft.formula_source,
        medicine_kind_slot=draft.medicine_kind_slot,
        chub_count=draft.chub_count,
        dose_cc=draft.dose_cc,
        po_count=draft.po_count,
        don_to_gram=draft.don_to_gram,
        items=[
            DraftItem(herb_name=i.herb_name, processing=i.processing, don=i.don)
            for i in draft.items
        ],
        liquid_source=draft.liquid_source,  # type: ignore[arg-type]
        total_liquid_cc=liquid1,
        total_liquid2_cc=liquid2,
        caution_tags=list(draft.caution_tags),
        reference_tags=list(draft.reference_tags),
        reference=draft.reference,
        etc_caution=draft.etc_caution,
        memo=draft.memo,
        payment_amount=draft.payment_amount,
        payment_date=draft.payment_date,
        payment_method=draft.payment_method,  # type: ignore[arg-type]
    )


def _prescription_out(loaded: prescriptions.Loaded) -> PrescriptionOut:
    return PrescriptionOut(
        id=loaded.id,
        revision=loaded.revision,
        deleted=loaded.deleted,
        patient=to_ref(loaded.patient),
        patient_no=loaded.patient_no,
        patient_name=loaded.patient_name,
        name_changed=loaded.name_changed,
        draft=_draft_out(loaded.draft),
        imported_original=loaded.imported_original,
        unexported=loaded.unexported,
    )


def _message(status: int, text: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"message": text})


def applied_out(found: formulary.Applied) -> AppliedFormulaOut:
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


@dataclass(frozen=True)
class _Read:
    """비교 칸 하나를 읽은 것. ``full``이 있으면 그 편집 상태를 그대로 미리보기한다(같은 환자 과거 처방).
    없으면 약재 줄에 첩수·환산(``None`` = 작성 중 값)을 끼운다(결정 2-2)."""

    title: str
    badge: str
    items: tuple[tuple[str, str, str | None], ...] = ()
    chub_count: str | None = None
    don_to_gram: str | None = None
    full: prescriptions.Draft | None = None
    apply_as: Literal["copy", "formula"] | None = None


def _unreadable(reason: Literal["busy", "gone", "invalid"], message: str) -> CompareUnreadableOut:
    return CompareUnreadableOut(status="unreadable", reason=reason, message=message, retry=reason == "busy")


def _title(name: str) -> str:
    return textnorm.clean(name) or "이름 없는 처방"


def _from_applied(found: formulary.Applied, badge: str, apply_as=None) -> _Read:
    return _Read(
        title=_title(found.formula_name),
        badge=badge,
        items=tuple((i.herb_name, i.processing, i.don) for i in found.items),
        chub_count=found.chub_count,
        don_to_gram=found.don_to_gram,
        apply_as=apply_as,
    )


def _read_pick(conn, pick, patient_id: int | None) -> _Read | CompareUnreadableOut:
    """DB 칸 하나 — 얹기와 같은 읽기 함수를 지난다. 확장 칸은 여기 오지 않는다."""
    if isinstance(pick, PickUser):
        found = userformula.applied(conn, pick.id)
        return _unreadable("gone", _GONE_FORMULA) if found is None else _from_applied(found, "내 서식")
    if isinstance(pick, PickTemplate):
        found = formulary.applied_template(conn, pick.id)
        return _unreadable("gone", _GONE_FORMULA) if found is None else _from_applied(found, "기본 서식")
    loaded = prescriptions.load(conn, pick.id)
    if loaded is None or loaded.deleted:
        return _unreadable("gone", _GONE_PRESCRIPTION)
    badge = f"과거 처방 {loaded.draft.pres_date}"
    if patient_id is not None and loaded.patient.id == patient_id:
        return _Read(title=_title(loaded.draft.formula_name), badge=badge, full=loaded.draft, apply_as="copy")
    found = prescriptions.applied_from(conn, pick.id)
    if found is None:  # 두 읽기 사이에 지워졌다
        return _unreadable("gone", _GONE_PRESCRIPTION)
    return _from_applied(found, badge, apply_as="formula")


async def _read_ext(registry: exthost.Registry, pick: PickExt) -> _Read | CompareUnreadableOut:
    """확장 서식 칸 — 볼 때마다 ``get``을 다시 부른다(결정 3). 늦은 결과는 버린다."""
    # 확장 라우터가 이 모듈을 읽으므로 여기서 늦게 읽는다 — 얹기와 같은 다시 만들기 함수를 지난다.
    from yakdong_rx import routes_ext

    reg = registry.get(pick.ext_id)
    if reg is None or reg.formula_source is None:
        return _unreadable("gone", _GONE_FORMULA)
    label = textnorm.clean(reg.formula_source.label)
    busy = _unreadable("busy", f"{label} 서식을 지금 불러오지 못했습니다")
    try:
        found = await registry.call(reg, reg.formula_source.get, pick.ref, timeout=COMPARE_SOURCE_TIMEOUT)
    except (ext.FormulaSourceNotReady, exthost.Busy, TimeoutError):
        return busy
    except Exception as exc:  # noqa: BLE001 - 확장 예외는 무엇이든 그 칸만 못 읽은 칸이다
        registry.log_failure(reg, "formula_compare", exc)
        return busy
    if found is None:
        return _unreadable("gone", _GONE_FORMULA)
    try:
        rebuilt = routes_ext.rebuild(found, "")
    except routes_ext._NotApplied as exc:
        registry.log_failure(reg, "formula_compare", TypeError("bad formula"))
        return _unreadable("invalid", exc.message)
    formula = rebuilt.formula
    return _Read(
        title=_title(formula.formula_name),
        badge=label,
        items=tuple((i.herb_name, i.processing, i.don) for i in formula.items),
    )


def _column_draft(read: _Read, fallback: prescriptions.Draft, base: prescriptions.Draft) -> prescriptions.Draft:
    if read.full is not None:
        return read.full
    return replace(
        fallback,
        items=tuple(
            prescriptions.DraftItem(herb_name=name, processing=processing, don=don or "")
            for name, processing, don in read.items
        ),
        chub_count=base.chub_count if read.chub_count is None else read.chub_count,
        don_to_gram=base.don_to_gram if read.don_to_gram is None else read.don_to_gram,
    )


def _measured(draft: prescriptions.Draft, snapshot: settings.Settings) -> tuple[list[compare.Herb], str]:
    result = prescriptions.preview(draft, snapshot)
    named = compare.herbs([(item.herb_name, item.don) for item in draft.items], result.grams)
    return named, result.total_herb_g


def _column_out(
    *,
    title: str,
    badge: str,
    summary: str | None,
    counts: compare.Counts | None,
    draft: prescriptions.Draft,
    named: list[compare.Herb],
    total: str,
    marks: list[str | None],
    apply_as: Literal["copy", "formula"] | None,
) -> CompareColumnOut:
    return CompareColumnOut(
        status="ok",
        title=title,
        badge=badge,
        summary=summary,
        counts=None if counts is None else CompareCounts(**counts.__dict__),
        chub_count=compare.display_number(textnorm.clean(draft.chub_count)),
        herb_count=str(len(named)),
        total_herb_g=total,
        apply_as=apply_as,
        apply_note=APPLY_NOTE_FORMULA if apply_as == "formula" else None,
        items=[
            CompareItemOut(
                no=h.no, herb_name=h.herb_name, don=compare.display_number(h.don), gram=h.gram, mark=mark  # type: ignore[arg-type]
            )
            for h, mark in zip(named, marks)
        ],
    )


# --------------------------------------------------------------------------- 라우트
# 고정 경로(`/options`·`/preview`·`/deleted`·`/find`·`/herbs`·`/info-board`)를 번호 경로(`/{prescription_id}`)보다 먼저 둔다.


@router.get("/options")
def options(snapshot: SettingsSnapshot) -> Options:
    with db.connect() as conn:
        kinds = settings.medicine_kinds(conn)
    return Options(
        new_draft=_draft_out(prescriptions.new_draft(snapshot)),
        kinds=[
            KindOption(
                slot=kind.slot,
                name=kind.name,
                # 약종 프리셋이 채우는 세 칸도 폼 복귀 경로다 — 표시용 반올림을 쓰지 않는다(ADR-001 §3-6).
                chub_count=numfmt.format_exact(kind.chub_count),
                dose_cc=numfmt.format_exact(kind.dose_cc),
                po_count=numfmt.format_exact(kind.po_count),
            )
            for kind in kinds
            if textnorm.clean(kind.name)
        ],
        caution_items=[TagOption(key=k, label=v) for k, v in sheetmap.CAUTION_ITEMS],
        reference_items=[TagOption(key=k, label=v) for k, v in sheetmap.REFERENCE_ITEMS],
        liquid2_enabled=snapshot.liquid2_enabled,
        payment_print=snapshot.payment_print,
        mono_print=snapshot.mono_print,
    )


@router.post("/preview")
def preview(body: DraftIn, snapshot: SettingsSnapshot) -> PreviewOut:
    """미리보기. 상태를 바꾸지 않지만 본문이 커서 POST다(토큰·출처 검사를 그대로 지난다)."""
    draft = _to_draft(body)
    result = prescriptions.preview(draft, snapshot)
    tidy = prescriptions.tidy(draft)
    return PreviewOut(
        grams=result.grams,
        don_sum=result.don_sum,
        total_herb_g=result.total_herb_g,
        total_liquid_cc_1=result.total_liquid_cc_1,
        total_liquid_cc_2=result.total_liquid_cc_2,
        liquid_exact=None if result.liquid_exact is None else list(result.liquid_exact),
        warnings=result.warnings,
        tidy=TidyOut(pres_date=tidy.pres_date, payment_amount=tidy.payment_amount),
    )


@router.get("/deleted")
def deleted() -> DeletedListOut:
    with db.connect() as conn:
        entries, total = prescriptions.deleted_entries(conn)
    return DeletedListOut(
        entries=[DeletedEntryOut(**entry.__dict__) for entry in entries], total=total
    )


@router.get("/patient/{patient_id}", responses={404: {"model": MessageOut}})
def patient_list(patient_id: RowIdPath) -> PatientListOut:
    with db.connect() as conn:
        if patients.get(conn, patient_id) is None:
            return _message(404, "환자를 찾지 못했습니다.")  # type: ignore[return-value]
        entries, total = prescriptions.patient_entries(conn, patient_id)
    return PatientListOut(
        entries=[PatientEntryOut(**entry.__dict__) for entry in entries],
        total=total,
        # 목록이 처방일 늦은 순이라 첫 줄이 가장 늦은 날이다.
        latest_date=entries[0].date if entries else None,
    )


@router.get("/find", responses={422: {"model": MessageOut}})
def find(q: str = "", start: str = "", end: str = "") -> PrescriptionFoundOut:
    """처방명·약재명·기간으로 지우지 않은 처방을 찾는다(ADR-009). 정규화·낱말 나누기·날짜 해석은 서버가 한다.

    로그를 남기지 않는다 — 질의어·처방명·환자가 모두 남기면 안 되는 값이다(결정 10).
    """
    with db.connect() as conn:
        try:
            found = prescriptions.find(
                conn, q[:_FIND_MAX_FIELD], start[:_FIND_MAX_FIELD], end[:_FIND_MAX_FIELD]
            )
        except prescriptions.PeriodInvalid as exc:
            return _message(422, exc.message)  # type: ignore[return-value]
    return PrescriptionFoundOut(
        rows=[
            FoundRowOut(
                id=row.id,
                date=row.date,
                formula_name=row.formula_name,
                formula_source=row.formula_source,
                chub_count=row.chub_count,
                patient=to_ref(row.patient),
                imported_original=row.imported_original,
            )
            for row in found.rows
        ],
        more=found.more,
        period=FoundPeriodOut(
            start=rules.format_pres_date(found.start) if found.start else None,
            end=rules.format_pres_date(found.end) if found.end else None,
        ),
    )


@router.get("/herbs")
def herb_suggestions(q: str = "") -> HerbSuggestions:
    """약재명 후보 — 과거 처방 이력에서만. 이명을 바꿔 넣지 않는다(결정 8)."""
    with db.connect() as conn:
        found = herbs.search_herbs(conn, q)
    return HerbSuggestions(names=[s.name for s in found])


@router.get("/info-board")
def info_board() -> InfoBoardOut:
    """정보판 집계 — 읽기만 한다. 오늘은 서버의 날짜다(ADR-005 결정 5)."""
    with db.connect() as conn:
        found = infoboard.board(conn, date.today())
    return InfoBoardOut(
        patients=found.patients,
        prescriptions=found.prescriptions,
        user_formulas=found.user_formulas,
        this_month=found.this_month,
        herbs_caption=found.herbs_caption,
        herbs=[InfoHerbOut(**h.__dict__) for h in found.herbs],
        formulas_caption=found.formulas_caption,
        formulas=[InfoFormulaOut(**f.__dict__) for f in found.formulas],
    )


@router.post("/compare")
async def compare_picks(body: CompareIn, request: Request, snapshot: SettingsSnapshot) -> CompareOut:
    """담은 처방과 작성 중 처방을 견준다(ADR-005 결정 2). 아무것도 쓰지 않는다.

    DB 칸은 공용 풀에서, 확장 칸은 그 확장의 일꾼에서 **동시에** 읽는다. 확장 칸이 늦거나 죽어도 그 칸만
    못 읽은 칸이고 나머지는 견준다.
    """
    registry: exthost.Registry = request.app.state.ext

    def from_db() -> list[_Read | CompareUnreadableOut | None]:
        with db.connect() as conn:
            return [
                None if isinstance(pick, PickExt) else _read_pick(conn, pick, body.patient_id)
                for pick in body.picks
            ]

    ext_picks = [(n, pick) for n, pick in enumerate(body.picks) if isinstance(pick, PickExt)]
    db_reads, *ext_reads = await asyncio.gather(
        run_in_threadpool(from_db), *(_read_ext(registry, pick) for _, pick in ext_picks)
    )
    reads = list(db_reads)
    for (n, _), read in zip(ext_picks, ext_reads):
        reads[n] = read

    fallback = prescriptions.new_draft(snapshot)
    base = None if body.draft is None else _to_draft(body.draft)
    draft_named, draft_total = ([], "") if base is None else _measured(base, snapshot)
    measured: list[tuple[prescriptions.Draft, list[compare.Herb], str] | None] = []
    for read in reads:
        if isinstance(read, _Read):
            column = _column_draft(read, fallback, base or fallback)
            measured.append((column, *_measured(column, snapshot)))
        else:
            measured.append(None)
    aligned = compare.align(draft_named or None, [None if m is None else m[1] for m in measured])

    draft_out = None
    if base is not None and draft_named:
        chub = compare.display_number(textnorm.clean(base.chub_count))
        draft_out = _column_out(
            title=_title(base.formula_name),
            badge="작성 중 · 기준",
            summary=f"약재 {len(draft_named)}종 · {chub}첩" if chub else f"약재 {len(draft_named)}종",
            counts=None,
            draft=base,
            named=draft_named,
            total=draft_total,
            marks=[None] * len(draft_named),
            apply_as=None,
        )
    columns: list[CompareColumnOut | CompareUnreadableOut] = []
    for read, m, marks, counts in zip(reads, measured, aligned.marks, aligned.counts):
        if not isinstance(read, _Read) or m is None:
            columns.append(read)  # type: ignore[arg-type]
            continue
        column, named, total = m
        columns.append(
            _column_out(
                title=read.title,
                badge=read.badge,
                summary=None
                if counts is None
                else f"같음 {counts.same} · 다름 {counts.diff} · 더 있음 {counts.extra} · 없음 {counts.missing}",
                counts=counts,
                draft=column,
                named=named,
                total=total,
                marks=marks,
                apply_as=read.apply_as,
            )
        )
    return CompareOut(
        draft=draft_out,
        columns=columns,
        rows=[AlignedRowOut(cells=cells, all_same=same) for cells, same in aligned.rows],
        same_rows=aligned.same_rows,
    )


def _threshold_reasons(exc: RequestValidationError) -> list[str] | None:
    """요청 문턱에 걸린 저장을 막는 사유 문장으로 바꾼다. 넣은 값은 문장에 담지 않는다.

    문턱이 아닌 거절(모양이 틀린 요청)이 하나라도 섞이면 ``None`` — 기본 스키마 거절로 둔다.
    화면이 그런 요청을 만들 수 없고, 만들었다면 사람이 고칠 칸이 아니다.
    """
    reasons: list[str] = []
    for error in exc.errors():
        if error["type"] == "too_long" and error["loc"][-1] == "items":
            # 31~100줄을 막는 저장 검증과 같은 문장 — 같은 상황에 안내가 둘이면 안 된다.
            reason = prescriptions.too_many_items_message()
        elif error["type"] == "string_too_long":
            reason = "너무 긴 칸이 있습니다 — 긴 칸을 줄여 주세요."
        else:
            return None
        if reason not in reasons:
            reasons.append(reason)
    return reasons


class _SaveRoute(APIRoute):
    """저장 요청이 문턱(``_MAX_TEXT``·``_MAX_ITEMS``)에 걸려도 화면이 사유를 문장으로 보이게
    ``{blocking, warnings}`` 모양으로 돌려준다. 기본 422는 사유 없이 "저장하지 못했습니다"만 남긴다."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def guarded(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as exc:
                reasons = _threshold_reasons(exc)
                if reasons is None:
                    raise
                return JSONResponse(
                    status_code=422, content={"blocking": reasons, "warnings": []}
                )

        return guarded


def save(body: SaveIn, snapshot: SettingsSnapshot, request: Request) -> SavedOut:
    """저장. 서버가 다시 계산한 값을 저장하고, 저장된 처방을 폼 복귀 문자열로 돌려준다."""
    new_patient = None
    picks = request.app.state.ext.picks
    if body.new_patient is not None:
        pick = picks.get(body.new_patient.pick_id)
        if pick is None:
            # 앱을 다시 켰거나 12시간이 지났다 — 편집은 화면에 그대로 남는다.
            return JSONResponse(  # type: ignore[return-value]
                status_code=422,
                content={"blocking": ["대기실 목록에서 환자를 다시 골라 주세요."], "warnings": []},
            )
        new_patient = prescriptions.NewPatient(chart_no=pick.chart_no, name=body.new_patient.name)
    with db.connect() as conn:
        try:
            outcome = prescriptions.save(
                conn,
                _to_draft(body.draft),
                patient_id=body.patient_id,
                new_patient=new_patient,
                prescription_id=body.prescription_id,
                settings=snapshot,
                kinds=settings.medicine_kinds(conn),
                confirm_warnings=body.confirm_warnings,
                today=date.today(),
            )
        except patients.PatientRejected as exc:
            # 저장 때 등록 거절(빈 이름·길이·정리 대기 충돌) — 처방도 넣지 않았다.
            return JSONResponse(  # type: ignore[return-value]
                status_code=422,
                content={"blocking": [str(exc)], "warnings": [], "field": exc.field},
            )
        except prescriptions.SaveBlocked as exc:
            return JSONResponse(  # type: ignore[return-value]
                status_code=422, content={"blocking": exc.blocking, "warnings": exc.warnings}
            )
        except prescriptions.NeedsConfirm as exc:
            return JSONResponse(  # type: ignore[return-value]
                status_code=409, content={"warnings": exc.warnings}
            )
        except prescriptions.Rejected as exc:
            # 대상이 없거나 다른 환자의 것 — 화면에서는 막는 사유와 같은 자리에 보인다.
            return JSONResponse(  # type: ignore[return-value]
                status_code=422, content={"blocking": [str(exc)], "warnings": []}
            )
        loaded = prescriptions.load(conn, outcome.prescription_id)
    assert loaded is not None  # 방금 같은 커넥션으로 커밋한 행이다
    if new_patient is not None:
        picks.forget_chart(new_patient.chart_no)
    # 저장 응답은 언제나 미발행이다 — 발행했던 처방을 고쳐 저장했으면 그 발행물은 낡은 파일이다(결정 17-2).
    saved = _prescription_out(loaded).model_copy(update={"unexported": True})
    return SavedOut(prescription=saved, saved_at=outcome.saved_at[11:16])


router.add_api_route(
    "",
    save,
    methods=["POST"],
    responses={422: {"model": SaveBlockedOut}, 409: {"model": NeedsConfirmOut}},
    route_class_override=_SaveRoute,
)


@router.get("/{prescription_id}", responses={404: {"model": MessageOut}})
def get_prescription(prescription_id: RowIdPath) -> PrescriptionOut:
    with db.connect() as conn:
        loaded = prescriptions.load(conn, prescription_id)
    if loaded is None:
        return _message(404, "처방을 찾지 못했습니다.")  # type: ignore[return-value]
    return _prescription_out(loaded)


@router.get("/{prescription_id}/copy", responses={404: {"model": MessageOut}})
def copy_prescription(prescription_id: RowIdPath, patient_id: RowIdQuery) -> CopyOut:
    """과거 처방을 복사한 오늘 날짜의 새 초안. 쓰지 않는다 — 원본 처방은 그대로다."""
    with db.connect() as conn:
        copied = prescriptions.copy_draft(conn, prescription_id, patient_id=patient_id)
    if copied is None:
        return _message(404, "그 처방을 찾지 못했습니다.")  # type: ignore[return-value]
    patient, draft = copied
    return CopyOut(patient=to_ref(patient), draft=_draft_out(draft))


@router.get("/{prescription_id}/applied", responses={404: {"model": MessageOut}})
def applied_prescription(prescription_id: RowIdPath) -> AppliedFormulaOut:
    """과거 처방의 처방명·출전·약재 줄만 서식 얹기 모양으로(ADR-005 결정 4-4). 쓰지 않는다.

    환자 대조가 없다 — 그 처방의 첩수·용량·결제·복용주의·메모·환자 칸을 애초에 싣지 않는다.
    """
    with db.connect() as conn:
        found = prescriptions.applied_from(conn, prescription_id)
    if found is None:
        return _message(404, "그 처방을 찾지 못했습니다.")  # type: ignore[return-value]
    return applied_out(found)


@router.post("/{prescription_id}/delete", responses={409: {"model": MessageOut}})
def delete(prescription_id: RowIdPath, body: DeleteIn) -> MessageOut:
    """지우기 — 묘비 표시만 한다. 행을 지우는 경로는 없다."""
    with db.connect() as conn:
        try:
            prescriptions.delete(conn, prescription_id, patient_id=body.patient_id)
        except prescriptions.Rejected as exc:
            return _message(409, str(exc))  # type: ignore[return-value]
    return MessageOut(message="지웠습니다. 되돌리기 화면에서 되살릴 수 있습니다.")


@router.post("/{prescription_id}/restore", responses={409: {"model": MessageOut}})
def restore(prescription_id: RowIdPath) -> MessageOut:
    with db.connect() as conn:
        try:
            prescriptions.restore(conn, prescription_id)
        except prescriptions.Rejected as exc:
            return _message(409, str(exc))  # type: ignore[return-value]
    return MessageOut(message="되살렸습니다.")


async def _placement(
    registry: exthost.Registry,
    reg: exthost.Registered,
    values: tuple[str, str, date],
    snapshot: settings.Settings,
) -> ext.Placement:
    """발행 위치 확장에 자리를 묻는다. 어떤 실패든 :class:`publish.PublishRejected`다(결정 12-6).

    확장 풀에서 부른다 — 공용 풀은 확장 호출을 기다리지 않는다(결정 3-4-1).
    """
    assert reg.place is not None
    unreadable: list[bool] = []

    def existing_folders() -> tuple[str, ...]:
        try:
            return publish.folder_names(publish.export_dir(snapshot))
        except Exception:
            unreadable.append(True)  # 빈 목록이 아니라 실패로 알린다(결정 12-3)
            raise

    chart_no, name, pres_date = values
    request = ext.PlaceRequest(
        chart_no=chart_no, name=name, pres_date=pres_date, existing_folders=existing_folders
    )
    try:
        answer = await registry.call(reg, reg.place.place, request, timeout=PLACE_TIMEOUT)
    except exthost.Busy:
        raise publish.place_failed("확장이 다른 일을 하는 중입니다") from None
    except TimeoutError:
        registry.log_failure(reg, "place", TimeoutError())
        raise publish.place_failed("확장이 제때 응답하지 않았습니다") from None
    except Exception as exc:  # noqa: BLE001 - 확장 예외는 무엇이든 발행 거절이다
        registry.log_failure(reg, "place", exc)
        if unreadable:
            raise publish.place_failed("저장 폴더의 폴더 목록을 읽지 못했습니다") from None
        raise publish.place_failed("확장이 오류를 냈습니다") from None
    if isinstance(answer, ext.PlaceRefused):
        message = textnorm.clean(answer.message) if isinstance(answer.message, str) else ""
        if message and len(message) <= ext.MAX_PLACE_MESSAGE:
            publish.logger.warning("발행 위치 거절 (reason=refused)")
            raise publish.place_failed(message)
    elif isinstance(answer, ext.Placement):
        if unreadable:
            # 목록을 못 읽었는데 자리를 냈다 — 기존 폴더를 모른 채 조립한 이름일 수 있다(결정 12-3).
            raise publish.place_failed("저장 폴더의 폴더 목록을 읽지 못했습니다")
        return answer
    publish.logger.warning("발행 위치 거절 (reason=shape)")
    raise publish.place_failed("확장이 낸 값이 발행 위치 모양이 아닙니다")


@router.post("/{prescription_id}/export", responses={409: {"model": MessageOut}})
async def export_prescription(
    request: Request, prescription_id: RowIdPath, snapshot: SettingsSnapshot
) -> ExportOut:
    """저장된 처방을 발행한다(파일을 열지 않는다). 발행 실패는 409 ``{message}``.

    발행 위치 자리가 등록돼 있으면 먼저 확장에 자리를 묻는다(결정 12-7). 확장이 자리를 정하지 못하면
    발행하지 않는다 — 다른 자리에 놓지 않는다.
    """
    registry: exthost.Registry = request.app.state.ext
    owner = registry.place_owner

    def values() -> tuple[str, str, date]:
        with db.connect() as conn:
            return publish.place_values(publish.published_row(conn, prescription_id))

    def run(placement: ext.Placement | None, expect: tuple[str, str, date] | None) -> publish.Published:
        with db.connect() as conn:
            return publish.publish(
                conn,
                prescription_id,
                snapshot,
                name_format=snapshot.name_format,
                placement=placement,
                expect=expect,
            )

    try:
        if owner is None:
            done = await run_in_threadpool(run, None, None)
        else:
            expect = await run_in_threadpool(values)
            placement = await _placement(registry, owner, expect, snapshot)
            done = await run_in_threadpool(run, placement, expect)
    except publish.PublishRejected as exc:
        return _message(409, str(exc))  # type: ignore[return-value]
    return ExportOut(
        file_name=done.file_name,
        warnings=done.warnings,
        missing_highlights=done.missing_highlights,
    )
