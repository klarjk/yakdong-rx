"""`patients.py` — 차트번호로 찾기·등록(ADR-001 §2). 가짜 값만 쓴다."""
from __future__ import annotations

import pytest

from yakdong_rx import patients


def _count(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM patient").fetchone()[0]


def test_lookup_returns_not_found_and_creates_no_row_when_chart_no_is_unknown(conn):
    # Arrange — 빈 마스터

    # Act
    result = patients.lookup_by_chart_no(conn, "0001", "홍길동")

    # Assert
    assert result.status == patients.NOT_FOUND
    assert result.patient is None
    assert _count(conn) == 0


def test_lookup_returns_not_found_for_blank_chart_no(conn):
    patients.register(conn, "0001", "홍길동")

    assert patients.lookup_by_chart_no(conn, "   ").status == patients.NOT_FOUND
    assert patients.lookup_by_chart_no(conn, None).status == patients.NOT_FOUND


def test_lookup_returns_found_when_name_is_omitted_or_equal(conn):
    registered = patients.register(conn, "0001", "홍길동")

    without_name = patients.lookup_by_chart_no(conn, "0001")
    same_name = patients.lookup_by_chart_no(conn, " 0001 ", " 홍길동 ")

    assert without_name.status == patients.FOUND
    assert without_name.patient == registered
    assert same_name.status == patients.FOUND
    assert same_name.patient == registered


def test_lookup_returns_name_mismatch_with_master_row_when_typed_name_differs(conn):
    registered = patients.register(conn, "0001", "홍길동")

    result = patients.lookup_by_chart_no(conn, "0001", "김철수")

    assert result.status == patients.NAME_MISMATCH
    assert result.patient == registered  # 사람이 등록된 이름을 보고 고르게 한다


def test_register_rejects_same_chart_no_and_keeps_original_row(conn):
    patients.register(conn, "0001", "홍길동")

    with pytest.raises(patients.PatientRejected):
        patients.register(conn, "0001", "김철수")

    rows = conn.execute("SELECT chart_no, name FROM patient").fetchall()
    assert [(r["chart_no"], r["name"]) for r in rows] == [("0001", "홍길동")]


@pytest.mark.parametrize(
    ("chart_no", "name"),
    [
        ("", "홍길동"),
        ("0001", ""),
        (None, "홍길동"),
        ("0001", None),
        ("0" * (patients.MAX_CHART_NO + 1), "홍길동"),
        ("0001", "가" * (patients.MAX_NAME + 1)),
    ],
)
def test_register_rejects_empty_or_overlong_fields_without_inserting(conn, chart_no, name):
    with pytest.raises(patients.PatientRejected):
        patients.register(conn, chart_no, name)

    assert _count(conn) == 0


def test_register_accepts_fields_exactly_at_the_length_limit(conn):
    patient = patients.register(conn, "9" * patients.MAX_CHART_NO, "가" * patients.MAX_NAME)

    assert patients.get(conn, patient.id) == patient


def test_chart_no_keeps_leading_zero_as_text(conn):
    patient = patients.register(conn, "0123", "홍길동")

    found = patients.lookup_by_chart_no(conn, "0123")

    assert found.patient is not None
    assert found.patient.chart_no == "0123"
    assert patient.chart_no == "0123"
    stored = conn.execute("SELECT chart_no, typeof(chart_no) AS t FROM patient").fetchone()
    assert stored["chart_no"] == "0123"
    assert stored["t"] == "text"


def test_chart_no_with_and_without_leading_zero_are_different_patients(conn):
    zero = patients.register(conn, "0123", "홍길동")

    assert patients.lookup_by_chart_no(conn, "123").status == patients.NOT_FOUND
    plain = patients.register(conn, "123", "김철수")

    assert plain.id != zero.id
    assert patients.lookup_by_chart_no(conn, "123").patient == plain
    assert patients.lookup_by_chart_no(conn, "0123").patient == zero


def test_get_returns_none_for_unknown_id(conn):
    assert patients.get(conn, 999) is None
