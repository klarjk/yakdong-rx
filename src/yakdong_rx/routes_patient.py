"""환자 API 라우터. 001-N7이 최소분(차트번호로 찾기·확정·신규 등록)을 두고 001-N8이 이어받는다.

``PatientRef``의 모양은 001-N7이 정하고 001-N8은 바꾸지 않는다(ADR-002 2-6 #14) — 필드를 더해야
하면 보고한다. 처방전 화면은 이 타입만 받는다.
"""
from __future__ import annotations

from typing import Literal

from typing import Annotated

from fastapi import APIRouter, Path
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from yakdong_rx import db, patients, rules

# 접두·태그 줄은 001-N18이 쓰고 이후 아무도 고치지 않는다(ADR-002 2-2).
router = APIRouter(prefix="/api/patients", tags=["patients"])

# 요청 글자 칸의 크기 상한. 길이 규칙은 `patients`가 문장으로 막고, 이 값은 터무니없이 큰
# 요청을 받지 않는 문턱일 뿐이다.
_MAX_FIELD = 200

# 행 번호 상한 — SQLite 정수 범위. 넘는 값은 바인딩에서 터져 500이 되므로 여기서 422로 막는다.
# 처방·서식 경로(`routes_rx.RowIdPath`·`RowId`)도 이 값을 쓴다.
MAX_ROW_ID = 2**63 - 1

# 경로의 환자 번호.
PatientId = Annotated[int, Path(ge=1, le=MAX_ROW_ID)]


class PatientRef(BaseModel):
    """환자 찾기 결과의 모양 — ADR-002 2-6 #14. 저장 요청은 ``id``(= ``patient_id``)를 보낸다."""

    id: int
    chart_no: str
    name: str


class PatientLookup(BaseModel):
    """차트번호 조회 결과. ``name_mismatch``는 **확정하지 않은** 상태다 — 사람이 등록된 이름을
    보고 고른다(ADR-001 §2-1-2)."""

    status: Literal["found", "not_found", "name_mismatch"]
    patient: PatientRef | None


class PatientRegister(BaseModel):
    chart_no: str = Field(max_length=_MAX_FIELD)
    name: str = Field(max_length=_MAX_FIELD)


class PatientError(BaseModel):
    message: str
    #: 사유가 걸린 칸. 등록·고치기 거절에만 있다 — 화면이 그 칸 아래에 문장을 단다(사양서 2-1).
    field: Literal["chart_no", "name"] | None = None


def _rejected(exc: patients.PatientRejected) -> JSONResponse:
    return JSONResponse(status_code=422, content={"message": str(exc), "field": exc.field})


class PatientListItem(BaseModel):
    """환자 화면 결과 표의 한 줄. ``last_date``는 서버가 화면 표기(``2026.7.24``)로 만든다."""

    patient: PatientRef
    last_date: str | None


class PatientSearch(BaseModel):
    """검색·목록 결과. ``more``가 참이면 보인 것보다 더 있다 — 질의를 좁혀야 한다."""

    patients: list[PatientListItem]
    more: bool


def to_ref(patient: patients.Patient) -> PatientRef:
    return PatientRef(id=patient.id, chart_no=patient.chart_no, name=patient.name)


@router.get("")
def search(q: str = "") -> PatientSearch:
    """이름 또는 차트번호로 찾는다. 빈 질의는 최근 처방 순 목록이다. 아무것도 확정하지 않는다."""
    with db.connect() as conn:
        found = patients.search(conn, q[:_MAX_FIELD])
    return PatientSearch(
        patients=[
            PatientListItem(
                patient=to_ref(row.patient),
                last_date=None if row.last_date is None else rules.format_pres_date(row.last_date),
            )
            for row in found.rows
        ],
        more=found.more,
    )


@router.get("/lookup")
def lookup(chart_no: str = "", name: str = "") -> PatientLookup:
    """차트번호로 찾는다. 사람이 친 글자를 다듬지 않고 받아 서버가 정규화한다(ADR-002 3-5)."""
    with db.connect() as conn:
        found = patients.lookup_by_chart_no(conn, chart_no[:_MAX_FIELD], name[:_MAX_FIELD])
    return PatientLookup(
        status=found.status,  # type: ignore[arg-type]
        patient=None if found.patient is None else to_ref(found.patient),
    )


class ChartNoConflicts(BaseModel):
    """앞 0 정리 뒤 같은 번호가 된 환자 묶음(ADR-003 §1-4). 비었으면 환자 화면에 알림 띠가 없다."""

    groups: list[list[PatientRef]]


# ⚠ `/{patient_id}`보다 **먼저** 선언한다 — 번호 경로가 먼저 잡으면 422가 난다.
@router.get("/chart-no-conflicts")
def chart_no_conflicts() -> ChartNoConflicts:
    """정리를 기다리는 환자 묶음. 합치지 않는다 — 사람이 「환자 고치기」로 한쪽 번호를 바꾼다."""
    with db.connect() as conn:
        groups = patients.chart_no_conflicts(conn)
    return ChartNoConflicts(groups=[[to_ref(p) for p in group] for group in groups])


@router.get("/{patient_id}", responses={404: {"model": PatientError}})
def get_patient(patient_id: PatientId) -> PatientRef:
    with db.connect() as conn:
        patient = patients.get(conn, patient_id)
    if patient is None:
        return JSONResponse(  # type: ignore[return-value]
            status_code=404, content={"message": "환자를 찾지 못했습니다."}
        )
    return to_ref(patient)


@router.post("", status_code=201, responses={422: {"model": PatientError}})
def register(body: PatientRegister) -> PatientRef:
    """새 환자를 등록한다. 차트번호 조회가 0건일 때 사람이 이름을 넣고 누르는 길이다."""
    with db.connect() as conn:
        try:
            patient = patients.register(conn, body.chart_no, body.name)
        except patients.PatientRejected as exc:
            return _rejected(exc)  # type: ignore[return-value]
    return to_ref(patient)


@router.put(
    "/{patient_id}", responses={404: {"model": PatientError}, 422: {"model": PatientError}}
)
def update(patient_id: PatientId, body: PatientRegister) -> PatientRef:
    """차트번호·이름을 고친다. 이미 저장된 처방의 이름·번호는 그대로다(발행한 종이가 사실)."""
    with db.connect() as conn:
        try:
            patient = patients.update(conn, patient_id, body.chart_no, body.name)
        except patients.PatientRejected as exc:
            return _rejected(exc)  # type: ignore[return-value]
    if patient is None:
        return JSONResponse(  # type: ignore[return-value]
            status_code=404, content={"message": "환자를 찾지 못했습니다."}
        )
    return to_ref(patient)
