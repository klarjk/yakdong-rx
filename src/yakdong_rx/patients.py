"""환자 마스터 — 차트번호로 찾기·확정·신규 등록(001-N7 최소분).

키는 **차트번호 단독**이고 이름은 속성이다(ADR-001 §2-1). 001-N8이 이 위에 이름 검색·목록·
이름 고치기를 얹는다 — **이 모듈의 함수 시그니처와 반환형은 001-N7이 확정하고 001-N8은 바꾸지
않는다**(ADR-001 §4-3).

- 차트번호로 찾아 0건이면 **만들지 않는다.** 오타와 새 환자를 서버가 구분할 수 없다 — 등록은
  사람이 이름을 넣고 누르는 :func:`register` 한 길뿐이다(§2-1-1).
- 사람이 이름도 함께 쳤는데 마스터 이름과 다르면 **확정하지 않는다**(§2-1-2). 쌍 키를 버린
  대신 서는 유일한 대조 자리다.
- 글자는 저장과 조회가 같은 :func:`textnorm.clean`을 지난다. **앞의 0을 벗기지 않는다**
  (``0123``과 ``123``은 다른 환자다, §2-2).
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from yakdong_rx import textnorm

#: 차트번호·이름 칸의 길이 상한(문자 수). 자르지 않고 막는다.
MAX_CHART_NO = 20
MAX_NAME = 40

#: 조회 결과 갈래.
FOUND = "found"
NOT_FOUND = "not_found"
NAME_MISMATCH = "name_mismatch"


@dataclass(frozen=True)
class Patient:
    """환자 마스터 한 행. 화면에 나가는 모양(``PatientRef``)과 같은 세 칸이다."""

    id: int
    chart_no: str
    name: str


@dataclass(frozen=True)
class Lookup:
    """차트번호 조회 결과. ``patient``는 ``FOUND``·``NAME_MISMATCH``일 때만 있다.

    ``NAME_MISMATCH``에도 마스터 행을 싣는 것은 사람이 등록된 이름을 보고 고르게 하려는
    것이다 — 확정은 사람이 한다.
    """

    status: str
    patient: Patient | None


class PatientRejected(ValueError):
    """등록할 수 없다. 메시지는 화면 표시 전용이며 값(이름·번호)을 담지 않는다."""


def _row_to_patient(row: sqlite3.Row) -> Patient:
    return Patient(id=row["id"], chart_no=row["chart_no"], name=row["name"])


def get(conn: sqlite3.Connection, patient_id: int) -> Patient | None:
    """환자 번호(``patient.id``)로 한 명을 읽는다. 없으면 ``None``."""
    row = conn.execute(
        "SELECT id, chart_no, name FROM patient WHERE id = ?", (patient_id,)
    ).fetchone()
    return None if row is None else _row_to_patient(row)


def lookup_by_chart_no(
    conn: sqlite3.Connection, chart_no: str | None, name: str | None = None
) -> Lookup:
    """차트번호로 찾는다. 이름을 함께 쳤으면 마스터 이름과 대조한다.

    - 0건 → ``NOT_FOUND``. 만들지 않는다.
    - 1건이고 이름을 안 쳤거나 같음 → ``FOUND``(자동 확정).
    - 1건인데 친 이름이 다름 → ``NAME_MISMATCH``(확정하지 않는다).
    """
    key = textnorm.clean(chart_no)
    if not key:
        return Lookup(status=NOT_FOUND, patient=None)
    row = conn.execute(
        "SELECT id, chart_no, name FROM patient WHERE chart_no = ?", (key,)
    ).fetchone()
    if row is None:
        return Lookup(status=NOT_FOUND, patient=None)
    patient = _row_to_patient(row)
    typed_name = textnorm.clean(name)
    if typed_name and typed_name != textnorm.clean(patient.name):
        return Lookup(status=NAME_MISMATCH, patient=patient)
    return Lookup(status=FOUND, patient=patient)


def register(
    conn: sqlite3.Connection, chart_no: str | None, name: str | None, now: str | None = None
) -> Patient:
    """새 환자를 등록하고 커밋한다. 같은 차트번호가 이미 있으면 거절한다(덮지 않는다)."""
    key = textnorm.clean(chart_no)
    clean_name = textnorm.clean(name)
    if not key:
        raise PatientRejected("차트번호를 넣어 주세요.")
    if not clean_name:
        raise PatientRejected("이름을 넣어 주세요.")
    if len(key) > MAX_CHART_NO:
        raise PatientRejected(f"차트번호가 너무 깁니다 — {MAX_CHART_NO}자 이내로 줄여 주세요.")
    if len(clean_name) > MAX_NAME:
        raise PatientRejected(f"이름이 너무 깁니다 — {MAX_NAME}자 이내로 줄여 주세요.")
    stamp = now or datetime.now().isoformat(timespec="seconds")
    try:
        cur = conn.execute(
            "INSERT INTO patient (chart_no, name, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (key, clean_name, stamp, stamp),
        )
    except sqlite3.IntegrityError:
        conn.rollback()
        raise PatientRejected("이미 등록된 차트번호입니다.") from None
    conn.commit()
    return Patient(id=int(cur.lastrowid), chart_no=key, name=clean_name)
