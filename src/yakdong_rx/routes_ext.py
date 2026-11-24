"""확장 중개 라우터 — 이름도 기능도 없는 틀(ADR-004 결정 3).

확장은 자기 HTTP 라우트를 내지 않는다. 이 라우터가 같은 프로세스 안에서 확장의 호출 함수를
부른다. 확장이 없으면 ``/api/ext/slots``는 빈 값이고 ``/api/ext/{ext}/...``는 전부 404다.
토큰·교차 출처 검사·``no-store``는 다른 ``/api``와 같다 — 예외 경로를 만들지 않는다.

확장 호출은 확장마다 따로 둔 일꾼에서 돌고(``exthost``), 응답은 상한에서 끊는다. 확장 예외는
종류만 로그에 남기고 정해진 응답으로 바꾼다 — 500으로 화면에 새지 않는다.
"""
from __future__ import annotations

import asyncio
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Request
from pydantic import BaseModel
from pydantic import Field as PField
from starlette.concurrency import run_in_threadpool

from fastapi.responses import JSONResponse

from yakdong_rx import db, formulary, herbs, numfmt, patients, routes_patient, rules, textnorm
from yakdong_rx import extension as ext
from yakdong_rx import exthost
from yakdong_rx.routes_formula import AppliedFormulaOut, AppliedItemOut
from yakdong_rx.routes_patient import PatientRef
from yakdong_rx.routes_rx import _MAX_TEXT as MAX_REQUEST_TEXT
from yakdong_rx.routes_rx import MessageOut, Text

# 접두·태그 줄은 고치지 않는다(ADR-002 2-2, ADR-004 3-1).
router = APIRouter(prefix="/api/ext", tags=["ext"])

#: 목록 ``rows``·지목 ``resolve`` 응답 상한(초).
LIST_TIMEOUT = 5.0

#: 화면에 넘기는 목록 줄 상한(결정 3-5).
MAX_ROWS = 200

ExtId = Annotated[str, Path(pattern=ext.ID_PATTERN.pattern)]


def _registry(request: Request) -> exthost.Registry:
    return request.app.state.ext


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Not Found")


# ── 자리 목록 ────────────────────────────────────────────────────────────────


class ListSlotOut(BaseModel):
    ext_id: str
    title: str
    poll_seconds: int


class ActionOut(BaseModel):
    ext_id: str
    action_id: str
    label: str
    needs: ext.Needs


class StatusOut(BaseModel):
    ext_id: str
    title: str
    state: exthost.State
    message: str


class FormulaSourceOut(BaseModel):
    ext_id: str
    label: str


class PlaceOut(BaseModel):
    ext_id: str
    title: str


class SlotsOut(BaseModel):
    list: ListSlotOut | None
    actions: list[ActionOut]
    status: list[StatusOut]
    formula_source: FormulaSourceOut | None
    place: PlaceOut | None


@router.get("/slots")
def slots(request: Request) -> SlotsOut:
    """확장 자리. 확장이 없으면 ``{list: null, actions: [], status: [], formula_source: null, place: null}``."""
    registry = _registry(request)
    owner = registry.list_owner
    source = registry.source_owner
    place = registry.place_owner
    return SlotsOut(
        list=(
            ListSlotOut(
                ext_id=owner.extension.id,
                title=owner.extension.title,
                poll_seconds=owner.list_slot.poll_seconds,
            )
            if owner is not None and owner.list_slot is not None
            else None
        ),
        actions=[
            ActionOut(ext_id=reg.extension.id, action_id=a.id, label=a.label, needs=a.needs)
            for reg, a in registry.actions()
        ],
        status=[StatusOut(**vars(s)) for s in registry.status()],
        formula_source=(
            FormulaSourceOut(ext_id=source.extension.id, label=source.formula_source.label)
            if source is not None and source.formula_source is not None
            else None
        ),
        place=PlaceOut(ext_id=place.extension.id, title=place.extension.title) if place is not None else None,
    )


# ── 서식 출처 얹기(결정 11-5·11-6) ─────────────────────────────────────────────

#: 확장 서식 얹기 응답 상한(초) — 목록 ``resolve``와 같은 급.
SOURCE_GET_TIMEOUT = 5.0
_MAX_MEMO_NOTE = ext.MAX_TEXT


class FormulaApplyIn(BaseModel):
    ref: str = PField(min_length=1, max_length=ext.MAX_REF)
    #: 요청 순간의 메모 칸 값. 서버가 덧붙일 글과 합친다.
    memo: Text = ""


class ExtAppliedOut(BaseModel):
    """``formula``는 얹기 모양, ``memo``는 합친 메모 전문(``null`` = 메모를 건드리지 않음).

    ``unfamiliar``는 얹을 약재 가운데 처방 이력에 없는 이름이다 — 표시만 하고 바꾸지 않는다(결정 17-4).
    """

    formula: AppliedFormulaOut
    memo: str | None
    unfamiliar: list[str]


class _NotApplied(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


_TOO_LONG = "확장 서식을 얹지 못했습니다 — 칸이 너무 깁니다"
_EMPTY = "확장 서식을 얹지 못했습니다 — 내용이 비어 있습니다"


def _short(value: object) -> str:
    if not isinstance(value, str):
        raise _NotApplied(_EMPTY)
    text = textnorm.clean(value)
    if len(text) > ext.MAX_SOURCE_TEXT:
        raise _NotApplied(_TOO_LONG)
    return text


def _don(value: object) -> str | None:
    """돈 칸 — 비면 ``None``, 숫자로 읽히면 ``format_exact``, 안 읽히면 원문(저장 검증이 막는다)."""
    text = _short(value)
    if not text:
        return None
    number = rules.parse_number(text)
    return text if number is None else numfmt.format_exact(number)


def rebuild(found: object, memo: str) -> ExtAppliedOut:
    """확장이 준 서식을 본체 정규화로 다시 만든다(11-6). 확장 문자열을 그대로 화면에 넘기지 않는다.

    첩수·용량·포수·환산·복용주의는 ``None``(건드리지 않음). 약재 이름은 바꾸지 않는다(11-7).
    ``unfamiliar``는 비워 둔다 — 이력 대조는 DB를 읽는 라우트가 채운다(17-4).
    """
    if not isinstance(found, ext.SourceFormula):
        raise _NotApplied(_EMPTY)
    name = _short(found.name)
    source = _short(found.source)
    herbs = found.items
    if isinstance(herbs, (str, bytes)) or not isinstance(herbs, (list, tuple)):
        raise _NotApplied(_EMPTY)
    if len(herbs) > ext.MAX_SOURCE_HERBS:
        raise _NotApplied(_TOO_LONG)
    items = []
    for herb in herbs:
        if not isinstance(herb, ext.SourceHerb):
            raise _NotApplied(_EMPTY)
        items.append(
            AppliedItemOut(herb_name=_short(herb.herb_name), processing=_short(herb.processing), don=_don(herb.don))
        )
    if not isinstance(found.memo_note, str):
        raise _NotApplied(_EMPTY)
    if len(found.memo_note) > _MAX_MEMO_NOTE:
        raise _NotApplied(_TOO_LONG)
    if not name or not items:
        raise _NotApplied(_EMPTY)
    merged = formulary.append_memo(memo, found.memo_note)
    # 처방전 요청 칸의 상한을 넘는 메모를 화면에 넣으면 다음 미리보기·저장이 문장 없는 422로 막힌다.
    # 저장 상한(200자) 초과는 저장 검증이 문장으로 막으므로 얹기를 막지 않는다(11-6).
    if merged is not None and len(merged) > MAX_REQUEST_TEXT:
        raise _NotApplied(_TOO_LONG)
    return ExtAppliedOut(
        formula=AppliedFormulaOut(
            formula_name=name,
            formula_source=source or None,
            chub_count=None,
            dose_cc=None,
            po_count=None,
            don_to_gram=None,
            caution_tags=None,
            items=items,
        ),
        memo=merged,
        unfamiliar=[],
    )


def _message(status: int, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"message": message})


@router.post(
    "/{ext_id}/formula/apply",
    responses={404: {"model": MessageOut}, 502: {"model": MessageOut}, 503: {"model": MessageOut}},
)
async def formula_apply(ext_id: ExtId, body: FormulaApplyIn, request: Request) -> ExtAppliedOut:
    """확장 서식 1건을 얹기 모양으로. 본체 DB에 아무것도 쓰지 않는다(11-8)."""
    registry = _registry(request)
    reg = registry.get(ext_id)
    if reg is None or reg.formula_source is None:
        raise _not_found()
    try:
        found = await registry.call(reg, reg.formula_source.get, body.ref, timeout=SOURCE_GET_TIMEOUT)
    except exthost.Busy:
        return _message(503, "확장이 바쁩니다")  # type: ignore[return-value]
    except (TimeoutError, ext.FormulaSourceNotReady):
        return _message(503, "확장이 응답하지 않습니다")  # type: ignore[return-value]
    except Exception as exc:  # noqa: BLE001 - 확장 예외
        registry.log_failure(reg, "formula_get", exc)
        return _message(503, "확장이 응답하지 않습니다")  # type: ignore[return-value]
    if found is None:
        return _message(404, "서식을 찾지 못했습니다 — 다시 찾아 주세요")  # type: ignore[return-value]
    try:
        applied = rebuild(found, body.memo)
    except _NotApplied as exc:
        registry.log_failure(reg, "formula_get", TypeError("bad formula"))
        return _message(502, exc.message)  # type: ignore[return-value]

    def unfamiliar() -> list[str]:
        with db.connect() as conn:
            return herbs.unfamiliar(conn, [item.herb_name for item in applied.formula.items])

    applied.unfamiliar = await run_in_threadpool(unfamiliar)
    return applied


# ── 목록 ────────────────────────────────────────────────────────────────────


ListState = Literal["ok", "connecting", "offline", "stopped", "no_answer", "busy", "broken"]


class ListOut(BaseModel):
    """목록 줄과 상태. 상태가 ``ok``가 아니면 줄은 비어 있고 ``message``가 있을 수 있다."""

    state: ListState
    rows: list[ext.Row]
    more: bool
    message: str


def _list_slot(request: Request, ext_id: str) -> exthost.Registered:
    reg = _registry(request).get(ext_id)
    if reg is None or reg.list_slot is None:
        raise _not_found()
    return reg


def _empty(state: ListState, message: str = "") -> ListOut:
    return ListOut(state=state, rows=[], more=False, message=message)


@router.get("/{ext_id}/list")
async def list_rows(ext_id: ExtId, request: Request) -> ListOut:
    registry = _registry(request)
    reg = _list_slot(request, ext_id)
    if reg.state == "stopped":
        return _empty("stopped", exthost.MESSAGES["stopped"])
    try:
        raw = await registry.call(reg, reg.list_slot.rows, timeout=LIST_TIMEOUT)
    except exthost.Busy:
        return _empty("busy", "확장이 바쁩니다")
    except TimeoutError:
        return _empty("no_answer")
    except Exception as exc:  # noqa: BLE001 - 확장 예외
        registry.log_failure(reg, "rows", exc)
        return _empty("broken", "확장에서 오류가 났습니다")
    try:
        result: ext.Rows = exthost.revalidate(ext.Rows, raw)
    except Exception as exc:  # noqa: BLE001 - 서술 모델을 지나지 못함
        registry.log_failure(reg, "rows", exc)
        return _empty("broken", "확장 응답을 그리지 못했습니다")
    if result.state != "ok":
        # 끊김·연결 중이면 줄을 비운다 — 낡은 명단으로 엉뚱한 환자를 열지 않게.
        return _empty(result.state)
    rows = list(result.rows)
    return ListOut(state="ok", rows=rows[:MAX_ROWS], more=len(rows) > MAX_ROWS, message="")


# ── 지목(결정 5) ────────────────────────────────────────────────────────────


class PickIn(BaseModel):
    ref: str = PField(min_length=1, max_length=ext.MAX_REF)


PickStatus = Literal[
    "invalid", "ambiguous", "found", "mismatch", "pending_cleanup", "new", "gone", "busy", "no_answer", "broken"
]


class PickOut(BaseModel):
    """지목 판정. 누르는 것만으로는 아무것도 쓰지 않는다.

    - ``found``·``mismatch``·(등록돼 있으면) ``ambiguous`` — ``patient``는 등록부 행
    - ``ambiguous``·``new`` — ``chart_no``는 정본 번호
    - ``mismatch``·``new`` — ``name``은 대기실 시스템이 준 이름
    - ``new`` — ``pick_id``는 저장 때 등록에 쓰는 지목 번호
    """

    status: PickStatus
    chart_no: str = ""
    name: str = ""
    patient: PatientRef | None = None
    pick_id: str = ""
    message: str = ""


@router.post("/{ext_id}/list/pick")
async def pick(ext_id: ExtId, body: PickIn, request: Request) -> PickOut:
    registry = _registry(request)
    reg = _list_slot(request, ext_id)
    if reg.state == "stopped":
        return PickOut(status="gone")
    try:
        found = await registry.call(reg, reg.list_slot.resolve, body.ref, timeout=LIST_TIMEOUT)
    except exthost.Busy:
        return PickOut(status="busy", message="확장이 바쁩니다")
    except TimeoutError:
        return PickOut(status="no_answer")
    except Exception as exc:  # noqa: BLE001 - 확장 예외
        registry.log_failure(reg, "resolve", exc)
        return PickOut(status="broken", message="확장에서 오류가 났습니다")
    if isinstance(found, ext.Gone):
        return PickOut(status="gone")
    if not (
        isinstance(found, ext.Candidate)
        and isinstance(found.chart_no, str)
        and isinstance(found.name, str)
        and isinstance(found.same_number_names, (frozenset, set, list, tuple))
        and len(found.same_number_names) <= ext.MAX_FIELDS
        and all(isinstance(n, str) and len(n) <= ext.MAX_TITLE for n in found.same_number_names)
        and len(found.chart_no) <= ext.MAX_REF
        and len(found.name) <= ext.MAX_TITLE
    ):
        registry.log_failure(reg, "resolve", TypeError("not a candidate"))
        return PickOut(status="broken", message="확장 응답을 그리지 못했습니다")

    def judge() -> exthost.Judged:
        with db.connect() as conn:
            return exthost.judge_pick(conn, found)

    judged = await run_in_threadpool(judge)
    patient = routes_patient.to_ref(judged.patient) if judged.patient is not None else None
    if judged.status == "new":
        pick_id = registry.picks.record(judged.chart_no, judged.name, ext_id)
        return PickOut(status="new", chart_no=judged.chart_no, name=judged.name, pick_id=pick_id)
    if judged.status == "mismatch":
        return PickOut(status="mismatch", name=judged.name, patient=patient)
    if judged.status == "ambiguous":
        return PickOut(status="ambiguous", chart_no=judged.chart_no, patient=patient)
    return PickOut(status=judged.status, patient=patient)


# ── 단계(결정 4-3·4-3-1) ────────────────────────────────────────────────────

#: 단계 응답 상한(초). ``confirm``만 길다.
STEP_TIMEOUT = 30.0
CONFIRM_TIMEOUT = 60.0

_InputKey = Annotated[str, PField(pattern=ext.ID_PATTERN.pattern)]
_InputValue = Annotated[str, PField(max_length=ext.MAX_TEXT)]

#: 「오늘」 단추 글자의 요일(결정 14-1).
_WEEKDAYS = "월화수목금토일"


class TableValueIn(BaseModel):
    """표 줄 하나의 값. 줄은 확장이 준 ``key``로 가리킨다(결정 14-3)."""

    key: str = PField(min_length=1, max_length=ext.MAX_REF)
    cells: dict[_InputKey, _InputValue] = PField(default_factory=dict, max_length=ext.MAX_TABLE_COLUMNS)
    removed: bool = False


class TodayOut(BaseModel):
    """서버 날짜. ``value``는 날짜 칸이 받는 ``yyyy-mm-dd``, ``label``은 단추 글자 ``오늘 M/D(요일)``."""

    value: str
    label: str


def _today() -> TodayOut:
    day = date.today()
    return TodayOut(value=day.isoformat(), label=f"오늘 {day.month}/{day.day}({_WEEKDAYS[day.weekday()]})")


class StepIn(BaseModel):
    """단계 요청. 환자는 번호로만 보낸다 — 본체가 등록부(또는 지목 기록)에서 다시 읽는다."""

    session: str = PField(default="", max_length=64)
    intent: ext.Intent
    inputs: dict[_InputKey, _InputValue] = PField(default_factory=dict, max_length=ext.MAX_FIELDS)
    #: 표 칸 이름 → 줄 값(결정 14-3).
    tables: dict[_InputKey, Annotated[list[TableValueIn], PField(max_length=ext.MAX_TABLE_ROWS)]] = PField(
        default_factory=dict, max_length=ext.MAX_FIELDS
    )
    revision: int = PField(default=0, ge=0, le=2**31)
    field: _InputKey | None = None
    query: str | None = PField(default=None, max_length=ext.MAX_TITLE)
    patient_id: int | None = PField(default=None, ge=1, le=routes_patient.MAX_ROW_ID)
    prescription_id: int | None = PField(default=None, ge=1, le=routes_patient.MAX_ROW_ID)
    pick_id: str | None = PField(default=None, max_length=64)
    #: 앞선 요청 경고 단계에서 「확인했습니다, 계속」을 눌렀다.
    acknowledge: bool = False


class SubjectOut(BaseModel):
    name: str
    chart_no: str


class StepOut(BaseModel):
    """다음 화면 서술. ``prior``가 있으면 ``screen`` 대신 앞선 요청 경고 단계를 보인다.

    ``revision``은 요청의 판 번호를 그대로 돌려준다 — 화면은 지금 판과 같을 때만 반영한다.
    ``session``이 비면 그 세션은 끝났다.
    """

    session: str
    revision: int
    screen: ext.Screen | None
    prior: exthost.Prior | None = None
    subject: SubjectOut | None = None
    #: 날짜 칸 「오늘」 단추가 쓰는 서버 날짜. 본체가 응답마다 싣는다(결정 14-1).
    today: TodayOut


_UNKNOWN = ext.Result(
    tone="unknown",
    title="결과를 알 수 없습니다",
    message="다시 누르지 말고 원래 프로그램에서 들어갔는지 확인하세요.",
    locked=True,
)


def _result(tone: str, message: str) -> ext.Result:
    return ext.Result(tone=tone, message=message)


class _Refused(Exception):
    """확장을 부르지 않고 돌려보낸다."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _context(
    registry: exthost.Registry, ext_id: str, action: ext.Action, body: StepIn
) -> tuple[ext.Context, tuple[str, str, str] | None, tuple[str, str] | None]:
    """화면이 보낸 번호로 ``Context``를 만든다. 화면이 보낸 값을 믿지 않는다(결정 2-1)."""
    if body.patient_id is not None:
        with db.connect() as conn:
            found = patients.get(conn, body.patient_id)
        if found is None:
            raise _Refused("환자를 다시 골라 주세요.")
        patient = ext.Patient(found.id, found.chart_no, found.name)
        prescription_id = body.prescription_id
        if action.needs == "prescription":
            if prescription_id is None:
                raise _Refused("저장한 뒤 쓸 수 있습니다.")
            with db.connect() as conn:
                if exthost.read_prescription(conn, prescription_id, found.id) is None:
                    raise _Refused("처방을 다시 열어 주세요.")

        def prescription() -> ext.Prescription | None:
            if prescription_id is None:
                return None
            with db.connect() as conn:
                return exthost.read_prescription(conn, prescription_id, found.id)

        context = ext.Context(patient=patient, _prescription=prescription)
        # 열쇠는 정본 차트번호 하나 — 등록 전에 실행하고 저장으로 등록된 같은 사람도 같은 기록을 본다.
        return context, (ext_id, action.id, f"c{found.chart_no}"), (found.name, found.chart_no)
    if body.pick_id is not None:
        pick = registry.picks.get(body.pick_id)
        if pick is None:
            raise _Refused("대기실 목록에서 환자를 다시 골라 주세요.")
        if action.needs == "prescription":
            raise _Refused("저장한 뒤 쓸 수 있습니다.")
        candidate = ext.UnverifiedCandidate(chart_no=pick.chart_no, name=pick.name)
        return ext.Context(candidate=candidate), (ext_id, action.id, f"c{pick.chart_no}"), (pick.name, pick.chart_no)
    if action.needs != "none":
        raise _Refused("환자를 고른 뒤 쓸 수 있습니다.")
    return ext.Context(), None, None


def _subject(session: exthost.Session) -> SubjectOut | None:
    return SubjectOut(name=session.subject[0], chart_no=session.subject[1]) if session.subject else None


def _settle_late(book: exthost.SessionBook, key: tuple[str, str, str] | None):
    """상한 뒤에 끝난 ``confirm``의 결과로 판정 불가 기록을 바꾼다. 화면에 밀어 넣지 않는다."""

    def done(future) -> None:
        ok = False
        if not future.cancelled() and future.exception() is None:
            try:
                value = exthost.revalidate(ext.Screen, future.result())
                ok = isinstance(value, ext.Result) and value.tone in ("ok", "blocked", "error")
                ok = ok or isinstance(value, ext.Form)
            except Exception:  # noqa: BLE001 - 모양이 틀리면 결과 모름
                ok = False
        book.mark(key, None if ok else "unknown")

    return done


@router.post("/{ext_id}/actions/{action_id}/step")
async def step(ext_id: ExtId, action_id: ExtId, body: StepIn, request: Request) -> StepOut:
    registry = _registry(request)
    reg = registry.get(ext_id)
    action = reg.actions.get(action_id) if reg is not None else None
    if reg is None or action is None:
        raise _not_found()
    book = registry.sessions

    def out(session_id: str, screen, session: exthost.Session | None = None) -> StepOut:
        return StepOut(
            session=session_id,
            revision=body.revision,
            screen=screen,
            subject=_subject(session) if session is not None else None,
            today=_today(),
        )

    # ── 세션 정하기 ──
    if body.intent == "start":
        try:
            context, key, subject = await run_in_threadpool(_context, registry, ext_id, action, body)
        except _Refused as exc:
            return out("", _result("blocked", exc.message))
        prior = book.prior(key)
        if prior is not None and not body.acknowledge:
            return StepOut(
                session="",
                revision=body.revision,
                screen=None,
                prior=prior,
                subject=SubjectOut(name=subject[0], chart_no=subject[1]) if subject else None,
                today=_today(),
            )
        book.mark(key, None)
        session = exthost.Session(ext_id, action_id, context, key, subject)
        session_id = book.open(session)
    else:
        session_id = body.session
        session = book.get(session_id, ext_id, action_id)
        if session is None:
            message = "이미 처리한 요청입니다." if body.intent == "confirm" else "작업이 끝났습니다 — 처음부터 다시 해 주세요."
            return out("", _result("blocked", message))

    call = ext.Step(
        intent=body.intent,
        inputs=dict(body.inputs),
        context=session.context,
        state=session.state,
        field=body.field,
        query=body.query,
        tables={
            name: tuple(ext.TableValue(key=row.key, cells=dict(row.cells), removed=row.removed) for row in rows)
            for name, rows in body.tables.items()
        },
    )

    # ── 같은 세션의 앞 호출이 끝나기를 기다린다 ──
    while session.inflight is not None and not session.inflight.done():
        try:
            await asyncio.wait_for(asyncio.shield(session.inflight), STEP_TIMEOUT)
        except Exception:  # noqa: BLE001 - 앞 호출의 결과는 그 요청이 처리했다
            pass
        if not session.inflight.done():
            return out(session_id, _result("error", "확장이 응답하지 않습니다."), session)

    # ── 확인(1회용) ──
    if body.intent == "confirm":
        if session.last_kind != "confirm":
            return out(session_id, _result("blocked", "확인 단계에서만 실행합니다."), session)
        # 확장을 부르기 전에 지운다 — 두 번 누름은 확장에 닿지 않는다. 꺼낸 쪽만 실행한다(get과 take
        # 사이에 await가 생겨도 1회용이 깨지지 않게).
        if book.take(session_id) is not session:
            return out("", _result("blocked", "이미 처리한 요청입니다."))
        try:
            future = registry.call_future(reg, action.step, call)
        except exthost.Busy:
            book.put_back(session_id, session)  # 아무것도 돌지 않았다
            return out(session_id, _result("error", "확장이 바쁩니다 — 잠시 뒤 다시 눌러 주세요."), session)
        book.mark(session.key, "running")
        try:
            raw = await asyncio.wait_for(asyncio.shield(future), CONFIRM_TIMEOUT)
        except TimeoutError:
            future.add_done_callback(_settle_late(book, session.key))
            return out("", _UNKNOWN, session)
        except asyncio.CancelledError:
            # 화면이 끊겼다 — 확장은 끝까지 돈다. 그 결과로 기록을 바꾼다.
            future.add_done_callback(_settle_late(book, session.key))
            raise
        except Exception as exc:  # noqa: BLE001 - 바깥 쓰기가 이미 일어났을 수 있다
            registry.log_failure(reg, "confirm", exc)
            book.mark(session.key, "unknown")
            return out("", _UNKNOWN, session)
        try:
            screen = exthost.revalidate(ext.Screen, raw)
        except Exception as exc:  # noqa: BLE001
            registry.log_failure(reg, "confirm", exc)
            book.mark(session.key, "unknown")
            return out("", _UNKNOWN, session)
        if isinstance(screen, ext.Form):
            # 확장의 "쓰지 않았다, 고쳐서 다시" — 새 세션으로 입력을 이어 간다.
            book.mark(session.key, None)
            session.last_kind = "form"
            return out(book.open(session), screen, session)
        if isinstance(screen, ext.Result) and screen.tone != "unknown":
            book.mark(session.key, None)
            return out("", screen, session)
        book.mark(session.key, "unknown")
        return out("", _UNKNOWN, session)

    # ── 쓰기 없는 다섯 의도 ──
    try:
        future = registry.call_future(reg, action.step, call)
        session.inflight = future
        raw = await asyncio.wait_for(asyncio.shield(future), STEP_TIMEOUT)
    except exthost.Busy:
        return out(session_id, _result("error", "확장이 바쁩니다 — 잠시 뒤 다시 해 주세요."), session)
    except TimeoutError:
        return out(session_id, _result("error", "확장이 응답하지 않습니다."), session)
    except Exception as exc:  # noqa: BLE001
        registry.log_failure(reg, body.intent, exc)
        book.drop(session_id)
        return out("", _result("error", "확장에서 오류가 났습니다."), session)
    try:
        screen = exthost.revalidate(ext.Screen, raw)
    except Exception as exc:  # noqa: BLE001
        registry.log_failure(reg, body.intent, exc)
        book.drop(session_id)
        return out("", _result("error", "확장 응답을 그리지 못했습니다."), session)
    if isinstance(screen, ext.Result):
        book.drop(session_id)
        return out("", screen, session)
    session.last_kind = screen.kind
    return out(session_id, screen, session)
