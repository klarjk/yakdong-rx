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

from collections.abc import Callable, Coroutine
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
    db,
    exthost,
    herbs,
    numfmt,
    patients,
    prescriptions,
    publish,
    routes_common,
    settings,
    sheetmap,
    textnorm,
)
from yakdong_rx.routes_patient import MAX_ROW_ID, PatientRef, to_ref

# 접두·태그 줄은 001-N18이 쓰고 이후 아무도 고치지 않는다(ADR-002 2-2).
router = APIRouter(prefix="/api/prescription", tags=["prescription"])

# 요청 크기의 문턱. 칸별 길이 규칙은 `rules.validate_for_save`가 문장으로 막고, 이 값들은
# 터무니없이 큰 요청을 받지 않는 문턱일 뿐이다. 약재 줄 수는 30줄 넘침을 검증이 문장으로
# 알릴 수 있게 넉넉히 둔다.
_MAX_TEXT = 1000
_MAX_ITEMS = 100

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
    총물량 둘째 식 사용 여부(끄면 화면이 둘째 줄을 숨긴다)."""

    new_draft: DraftOut
    kinds: list[KindOption]
    caution_items: list[TagOption]
    reference_items: list[TagOption]
    liquid2_enabled: bool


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


class ExportOut(BaseModel):
    """발행 결과. ``opened``가 거짓이면 파일은 만들어졌고 열기만 실패했다(ADR-002 7-1)."""

    file_name: str
    warnings: list[str]
    missing_highlights: int
    opened: bool


class OpenedOut(BaseModel):
    opened: bool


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


# --------------------------------------------------------------------------- 라우트
# 고정 경로(`/options`·`/preview`·`/deleted`·`/herbs`)를 번호 경로(`/{prescription_id}`)보다 먼저 둔다.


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


@router.get("/herbs")
def herb_suggestions(q: str = "") -> HerbSuggestions:
    """약재명 후보 — 과거 처방 이력에서만. 이명을 바꿔 넣지 않는다(결정 8)."""
    with db.connect() as conn:
        found = herbs.search_herbs(conn, q)
    return HerbSuggestions(names=[s.name for s in found])


@router.post("/export-folder/open")
def open_export_folder(snapshot: SettingsSnapshot) -> OpenedOut:
    """설정의 발행물 저장 폴더를 연다. 화면이 경로를 보내는 자리가 없다(ADR-002 7-1)."""
    return OpenedOut(opened=publish.open_export_folder(snapshot))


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
    """저장된 처방을 발행하고 연결 프로그램으로 연다. 발행 실패는 409 ``{message}``.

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
        opened=done.opened,
    )
