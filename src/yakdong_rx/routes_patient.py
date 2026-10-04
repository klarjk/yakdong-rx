"""환자 API 라우터. 001-N7이 최소분(차트번호로 찾기·확정·신규 등록)을 두고 001-N8이 이어받는다.

``PatientRef``의 모양은 001-N7이 정하고 001-N8은 바꾸지 않는다(ADR-002 2-6 #14) — 필드를 더해야
하면 보고한다. 처방전 화면은 이 타입만 받는다.
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from yakdong_rx import db, patients

# 접두·태그 줄은 001-N18이 쓰고 이후 아무도 고치지 않는다(ADR-002 2-2).
router = APIRouter(prefix="/api/patients", tags=["patients"])

# 요청 글자 칸의 크기 상한. 길이 규칙은 `patients`가 문장으로 막고, 이 값은 터무니없이 큰
# 요청을 받지 않는 문턱일 뿐이다.
_MAX_FIELD = 200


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


def to_ref(patient: patients.Patient) -> PatientRef:
    return PatientRef(id=patient.id, chart_no=patient.chart_no, name=patient.name)


@router.get("/lookup")
def lookup(chart_no: str = "", name: str = "") -> PatientLookup:
    """차트번호로 찾는다. 사람이 친 글자를 다듬지 않고 받아 서버가 정규화한다(ADR-002 3-5)."""
    with db.connect() as conn:
        found = patients.lookup_by_chart_no(conn, chart_no[:_MAX_FIELD], name[:_MAX_FIELD])
    return PatientLookup(
        status=found.status,  # type: ignore[arg-type]
        patient=None if found.patient is None else to_ref(found.patient),
    )


@router.get("/{patient_id}", responses={404: {"model": PatientError}})
def get_patient(patient_id: int) -> PatientRef:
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
            return JSONResponse(  # type: ignore[return-value]
                status_code=422, content={"message": str(exc)}
            )
    return to_ref(patient)
