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
    """등록할 수 없다. 메시지는 화면 표시 전용이며 값(이름·번호)을 담지 않는다.

    ``field``는 사유가 걸린 칸(``chart_no``·``name``)이다 — 화면이 그 칸 아래에 문장을 단다(사양서 2-1).
    """

    def __init__(self, message: str, field: str) -> None:
        super().__init__(message)
        self.field = field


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


def _checked(chart_no: str | None, name: str | None) -> tuple[str, str]:
    """등록·고치기가 함께 지나는 검사. 정규화한 (차트번호, 이름)을 돌려준다."""
    key = textnorm.clean(chart_no)
    clean_name = textnorm.clean(name)
    if not key:
        raise PatientRejected("차트번호를 넣어 주세요.", "chart_no")
    if not clean_name:
        raise PatientRejected("이름을 넣어 주세요.", "name")
    if len(key) > MAX_CHART_NO:
        raise PatientRejected(
            f"차트번호가 너무 깁니다 — {MAX_CHART_NO}자 이내로 줄여 주세요.", "chart_no"
        )
    if len(clean_name) > MAX_NAME:
        raise PatientRejected(f"이름이 너무 깁니다 — {MAX_NAME}자 이내로 줄여 주세요.", "name")
    return key, clean_name


def register(
    conn: sqlite3.Connection, chart_no: str | None, name: str | None, now: str | None = None
) -> Patient:
    """새 환자를 등록하고 커밋한다. 같은 차트번호가 이미 있으면 거절한다(덮지 않는다)."""
    key, clean_name = _checked(chart_no, name)
    stamp = now or datetime.now().isoformat(timespec="seconds")
    try:
        cur = conn.execute(
            "INSERT INTO patient (chart_no, name, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (key, clean_name, stamp, stamp),
        )
    except sqlite3.IntegrityError:
        conn.rollback()
        raise PatientRejected("이미 등록된 차트번호입니다.", "chart_no") from None
    conn.commit()
    return Patient(id=int(cur.lastrowid), chart_no=key, name=clean_name)


# --- 001-N8: 검색·목록·고치기 -------------------------------------------------------------

#: 검색·목록 한 번에 돌려주는 최대 줄 수. 넘치면 ``Found.more``가 참이다.
SEARCH_LIMIT = 50


@dataclass(frozen=True)
class Listed:
    """검색·목록의 한 줄. ``last_date``는 지우지 않은 처방 중 가장 늦은 처방일(저장값 그대로)."""

    patient: Patient
    last_date: str | None


@dataclass(frozen=True)
class Found:
    rows: list[Listed]
    more: bool


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search(conn: sqlite3.Connection, query: str | None, limit: int = SEARCH_LIMIT) -> Found:
    """이름 또는 차트번호로 찾는다. 빈 질의는 최근 처방 순 목록이다.

    **아무것도 확정하지 않는다** — 같은 이름이 여럿이면 모두 돌려주고 사람이 고른다(사양서 3-3).
    질의어는 저장과 같은 :func:`textnorm.clean`을 지난다. 차트번호가 질의와 똑같은 환자가 맨 위다.
    """
    key = textnorm.clean(query)
    # 처방일은 ISO 날짜로 저장되지만, 읽지 못한 입력은 원문 그대로 남는 길이 있다(`prescriptions._record`).
    # 원문이 문자열 최댓값을 차지하지 않게 ISO 꼴만 센다.
    last_date = (
        "(SELECT MAX(date) FROM prescription r WHERE r.patient_id = p.id AND r.deleted_at IS NULL "
        "AND r.date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]')"
    )
    sql = f"SELECT p.id, p.chart_no, p.name, {last_date} AS last_date FROM patient p "
    params: list = []
    if key:
        pattern = f"%{_like_escape(key)}%"
        sql += (
            "WHERE p.chart_no LIKE ? ESCAPE '\\' OR p.name LIKE ? ESCAPE '\\' "
            "ORDER BY p.chart_no = ? DESC, p.name = ? DESC, last_date DESC NULLS LAST, p.chart_no "
        )
        params += [pattern, pattern, key, key]
    else:
        sql += "ORDER BY last_date DESC NULLS LAST, p.id DESC "
    sql += "LIMIT ?"
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    listed = [Listed(patient=_row_to_patient(row), last_date=row["last_date"]) for row in rows]
    return Found(rows=listed[:limit], more=len(listed) > limit)


def update(
    conn: sqlite3.Connection,
    patient_id: int,
    chart_no: str | None,
    name: str | None,
    now: str | None = None,
) -> Patient | None:
    """차트번호·이름을 고치고 커밋한다. 없는 환자면 ``None``.

    잘못 만든 환자를 바로잡는 길이다(ADR-001 §2-3 — 환자 삭제는 없다). **처방 행의 이름·번호는
    건드리지 않는다** — 발행한 종이에 찍힌 값이 그 처방의 사실이다. 다른 환자의 차트번호로는
    바꾸지 않는다(덮지 않는다).
    """
    key, clean_name = _checked(chart_no, name)
    stamp = now or datetime.now().isoformat(timespec="seconds")
    try:
        cur = conn.execute(
            "UPDATE patient SET chart_no = ?, name = ?, updated_at = ? WHERE id = ?",
            (key, clean_name, stamp, patient_id),
        )
    except sqlite3.IntegrityError:
        conn.rollback()
        raise PatientRejected("이미 등록된 차트번호입니다.", "chart_no") from None
    if cur.rowcount == 0:
        conn.rollback()
        return None
    conn.commit()
    return Patient(id=patient_id, chart_no=key, name=clean_name)
