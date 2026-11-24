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
    assert [(r["chart_no"], r["name"]) for r in rows] == [("1", "홍길동")]


@pytest.mark.parametrize(
    ("chart_no", "name"),
    [
        ("", "홍길동"),
        ("0001", ""),
        (None, "홍길동"),
        ("0001", None),
        ("1" * (patients.MAX_CHART_NO + 1), "홍길동"),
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


def test_chart_no_drops_leading_zero_and_stays_text(conn):
    """숫자로만 된 차트번호는 앞의 0을 뺀 값이 정본이다(ADR-003 §1). 문자열 동등 비교로 단언한다."""
    patient = patients.register(conn, "0123", "홍길동")

    assert patient.chart_no == "123"
    stored = conn.execute("SELECT chart_no, typeof(chart_no) AS t FROM patient").fetchone()
    assert stored["chart_no"] == "123"
    assert stored["t"] == "text"


@pytest.mark.parametrize("typed", ["123", "0123", "00123", " 0123 "])
def test_chart_no_with_or_without_leading_zero_finds_the_same_patient(conn, typed):
    patient = patients.register(conn, "0123", "홍길동")

    found = patients.lookup_by_chart_no(conn, typed)

    assert found.status == patients.FOUND
    assert found.patient == patient


def test_register_rejects_a_number_that_differs_only_by_leading_zero(conn):
    patients.register(conn, "0123", "홍길동")

    with pytest.raises(patients.PatientRejected) as caught:
        patients.register(conn, "123", "김철수")

    assert str(caught.value) == "이미 등록된 차트번호입니다."


def test_get_returns_none_for_unknown_id(conn):
    assert patients.get(conn, 999) is None


# --- 001-N8: 검색·목록·고치기 -------------------------------------------------------------


def _add_rx(conn, patient: patients.Patient, date: str, deleted_at: str | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO prescription (patient_id, patient_no, patient_name, date, deleted_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (patient.id, patient.chart_no, patient.name, date, deleted_at),
    )
    conn.commit()
    return int(cur.lastrowid)


def _ids(found) -> list[int]:
    return [row.patient.id for row in found.rows]


def test_search_with_blank_query_orders_by_latest_prescription_then_no_prescription_by_id_desc(conn):
    # Arrange
    old = patients.register(conn, "0001", "가나")
    new = patients.register(conn, "0002", "다라")
    none_a = patients.register(conn, "0003", "마바")
    none_b = patients.register(conn, "0004", "사아")
    _add_rx(conn, old, "2026-01-05")
    _add_rx(conn, new, "2026-03-10")

    # Act
    found = patients.search(conn, "")

    # Assert
    assert _ids(found) == [new.id, old.id, none_b.id, none_a.id]
    assert found.more is False
    assert [row.last_date for row in found.rows] == ["2026-03-10", "2026-01-05", None, None]


def test_search_matches_partial_name(conn):
    target = patients.register(conn, "0001", "홍길동")
    patients.register(conn, "0002", "김철수")

    found = patients.search(conn, "길동")

    assert _ids(found) == [target.id]


def test_search_matches_partial_chart_no(conn):
    target = patients.register(conn, "A-1234", "홍길동")
    patients.register(conn, "B-9999", "김철수")

    found = patients.search(conn, "123")

    assert _ids(found) == [target.id]


def test_search_puts_exact_chart_no_match_first(conn):
    # Arrange — 부분 일치 환자가 더 최근 처방·더 큰 id를 가져도 정확 일치가 맨 위다
    exact = patients.register(conn, "123", "가나")
    partial = patients.register(conn, "1123", "다라")
    _add_rx(conn, partial, "2026-05-05")

    found = patients.search(conn, "123")

    assert _ids(found) == [exact.id, partial.id]


def test_search_returns_both_patients_when_two_share_a_name(conn):
    first = patients.register(conn, "0001", "홍길동")
    second = patients.register(conn, "0002", "홍길동")

    found = patients.search(conn, "홍길동")

    assert sorted(_ids(found)) == sorted([first.id, second.id])


@pytest.mark.parametrize("wild", ["%", "_", "\\"])
def test_search_treats_like_wildcards_as_literal_characters(conn, wild):
    # Arrange
    literal = patients.register(conn, f"X{wild}1", f"이름{wild}")
    patients.register(conn, "X91", "이름가")
    patients.register(conn, "Y22", "다른이")

    # Act
    found = patients.search(conn, wild)

    # Assert
    assert _ids(found) == [literal.id]


def test_search_caps_rows_at_limit_and_flags_more(conn):
    for i in range(5):
        patients.register(conn, f"{i:04d}", "홍길동")

    capped = patients.search(conn, "", limit=3)
    exact = patients.search(conn, "", limit=5)

    assert len(capped.rows) == 3 and capped.more is True
    assert len(exact.rows) == 5 and exact.more is False


def test_search_default_limit_is_search_limit(conn):
    for i in range(patients.SEARCH_LIMIT + 1):
        patients.register(conn, f"{i:04d}", "홍길동")

    found = patients.search(conn, "")

    assert len(found.rows) == patients.SEARCH_LIMIT
    assert found.more is True


def test_search_last_date_ignores_deleted_prescriptions(conn):
    patient = patients.register(conn, "0001", "홍길동")
    _add_rx(conn, patient, "2026-01-05")
    _add_rx(conn, patient, "2026-06-01", deleted_at="2026-06-02T09:00:00")
    only_deleted = patients.register(conn, "0002", "김철수")
    _add_rx(conn, only_deleted, "2026-07-01", deleted_at="2026-07-02T09:00:00")

    found = patients.search(conn, "")

    by_id = {row.patient.id: row.last_date for row in found.rows}
    assert by_id[patient.id] == "2026-01-05"
    assert by_id[only_deleted.id] is None


def test_search_normalizes_query_whitespace_and_nfd_hangul(conn):
    import unicodedata

    target = patients.register(conn, "0001", "홍길동")  # NFC로 저장된다
    nfd_query = unicodedata.normalize("NFD", "  홍길동 ")

    found = patients.search(conn, nfd_query)

    assert nfd_query != "홍길동"
    assert _ids(found) == [target.id]


def test_update_changes_name_and_chart_no(conn):
    patient = patients.register(conn, "0001", "홍길동")

    result = patients.update(conn, patient.id, "0002", "김철수", now="2026-02-01T00:00:00")

    assert result == patients.Patient(id=patient.id, chart_no="2", name="김철수")
    assert patients.get(conn, patient.id) == result
    assert patients.lookup_by_chart_no(conn, "0001").status == patients.NOT_FOUND


def test_update_rejects_another_patients_chart_no_and_leaves_both_rows(conn):
    first = patients.register(conn, "0001", "홍길동")
    second = patients.register(conn, "0002", "김철수")

    with pytest.raises(patients.PatientRejected) as raised:
        patients.update(conn, first.id, "0002", "바뀐이름")

    assert raised.value.field == "chart_no"
    assert patients.get(conn, first.id) == first
    assert patients.get(conn, second.id) == second


def test_update_allows_renaming_while_keeping_own_chart_no(conn):
    patient = patients.register(conn, "0001", "홍길동")

    result = patients.update(conn, patient.id, "0001", "홍길순")

    assert result == patients.Patient(id=patient.id, chart_no="1", name="홍길순")


def test_update_returns_none_for_unknown_id_and_changes_nothing(conn):
    patient = patients.register(conn, "0001", "홍길동")

    result = patients.update(conn, 999, "0009", "아무개")

    assert result is None
    assert patients.get(conn, patient.id) == patient
    assert _count(conn) == 1


@pytest.mark.parametrize(
    ("chart_no", "name", "field"),
    [("", "홍길동", "chart_no"), ("0001", "  ", "name"),
     ("1" * (patients.MAX_CHART_NO + 1), "홍길동", "chart_no"),
     ("0001", "가" * (patients.MAX_NAME + 1), "name")],
)
def test_update_rejects_blank_or_overlong_fields_with_field_and_keeps_row(
    conn, chart_no, name, field
):
    patient = patients.register(conn, "0001", "홍길동")

    with pytest.raises(patients.PatientRejected) as raised:
        patients.update(conn, patient.id, chart_no, name)

    assert raised.value.field == field
    assert patients.get(conn, patient.id) == patient


def test_update_keeps_chart_no_and_name_already_stored_on_prescriptions(conn):
    patient = patients.register(conn, "0001", "홍길동")
    rx_id = _add_rx(conn, patient, "2026-01-05")

    patients.update(conn, patient.id, "0002", "김철수")

    row = conn.execute(
        "SELECT patient_no, patient_name FROM prescription WHERE id = ?", (rx_id,)
    ).fetchone()
    assert (row["patient_no"], row["patient_name"]) == ("1", "홍길동")


def test_register_rejects_duplicate_chart_no_with_chart_no_field(conn):
    patients.register(conn, "0001", "홍길동")

    with pytest.raises(patients.PatientRejected) as raised:
        patients.register(conn, "0001", "김철수")

    assert raised.value.field == "chart_no"


def test_search_last_date_ignores_unparsed_raw_dates(conn):
    # Arrange — 읽지 못한 처방일 원문은 문자열로 ISO 날짜보다 "크다"
    patient = patients.register(conn, "0001", "홍길동")
    _add_rx(conn, patient, "2026-01-05")
    _add_rx(conn, patient, "어제")

    # Act
    found = patients.search(conn, "0001")

    # Assert
    assert found.rows[0].last_date == "2026-01-05"


# --- 002-N4: add·정리 대기 -----------------------------------------------------------------


def _raw_patient(conn, chart_no: str, name: str = "홍길동") -> int:
    """앞 0 정리가 합치지 않고 남긴 행을 흉내 내는 원시 INSERT — `add`를 지나지 않는다."""
    cur = conn.execute("INSERT INTO patient (chart_no, name) VALUES (?, ?)", (chart_no, name))
    conn.commit()
    return int(cur.lastrowid)


def test_add_does_not_commit_so_a_rollback_on_the_same_connection_removes_the_row(conn):
    # Arrange
    patient = patients.add(conn, "0123", "홍길동")
    assert patients.get(conn, patient.id) == patient

    # Act
    conn.rollback()

    # Assert
    assert patients.get(conn, patient.id) is None
    assert _count(conn) == 0


def test_add_rejects_duplicate_but_keeps_earlier_insert_in_the_same_transaction(conn):
    # Arrange
    patients.register(conn, "7", "기존")
    first = patients.add(conn, "8", "김철수")

    # Act
    with pytest.raises(patients.PatientRejected) as raised:
        patients.add(conn, "007", "박영희")

    # Assert — 실패한 문장만 되돌아가고 앞의 INSERT는 살아 있다.
    assert raised.value.field == "chart_no"
    assert patients.get(conn, first.id) == first
    assert _count(conn) == 2


def test_chart_no_conflicts_is_empty_when_every_row_is_normal(conn):
    patients.register(conn, "0123", "홍길동")

    assert patients.chart_no_conflicts(conn) == []


def test_chart_no_conflicts_groups_pending_rows_with_the_normal_row_first(conn):
    # Arrange — 정상 행 123, 정리 대기 행 0123·00123, 그리고 따로 선 대기 행 0045 한 쌍
    normal_id = _raw_patient(conn, "123", "김철수")
    long_id = _raw_patient(conn, "00123", "박영희")
    short_id = _raw_patient(conn, "0123", "홍길동")
    lone_id = _raw_patient(conn, "0045", "이몽룡")

    # Act
    groups = patients.chart_no_conflicts(conn)

    # Assert — 묶음은 정규화 번호 순(45 < 123), 묶음 안은 정상 행 먼저, 나머지는 저장값 순.
    assert [[p.id for p in group] for group in groups] == [[lone_id], [normal_id, short_id, long_id]]
    assert [p.chart_no for p in groups[1]] == ["123", "0123", "00123"]


def test_chart_no_conflicts_drops_a_pending_row_once_update_gives_it_another_number(conn):
    # Arrange
    _raw_patient(conn, "123", "김철수")
    pending_id = _raw_patient(conn, "0123", "홍길동")
    assert len(patients.chart_no_conflicts(conn)) == 1

    # Act
    patients.update(conn, pending_id, "456", "홍길동")

    # Assert
    assert patients.chart_no_conflicts(conn) == []
    assert patients.has_pending_conflict(conn, "123") is False


def test_update_rejects_moving_another_patient_onto_a_number_with_a_pending_row(conn):
    # Arrange — 정리 대기 행 0123만 있고 정상 행 123은 없다. 다른 환자 456을 123으로 고치려 한다.
    pending_id = _raw_patient(conn, "0123", "홍길동")
    other_id = _raw_patient(conn, "456", "김철수")

    # Act
    with pytest.raises(patients.PatientRejected) as raised:
        patients.update(conn, other_id, "123", "김철수")

    # Assert — 같은 번호 셋째 사람이 생기지 않는다. 두 행 모두 그대로다.
    assert str(raised.value) == patients.PENDING_CONFLICT_MESSAGE
    assert raised.value.field == "chart_no"
    assert patients.get(conn, other_id).chart_no == "456"
    assert patients.get(conn, pending_id).chart_no == "0123"


def test_update_lets_a_patient_already_in_the_pending_group_keep_or_settle_its_number(conn):
    # Arrange — 정상 행 123과 정리 대기 행 0123·00123
    normal_id = _raw_patient(conn, "123", "김철수")
    _raw_patient(conn, "0123", "홍길동")
    long_id = _raw_patient(conn, "00123", "박영희")
    lone_id = _raw_patient(conn, "0045", "이몽룡")

    # Act — 정상 행은 번호를 둔 채 이름만 고치고, 따로 선 대기 행은 정규화 번호로 정리한다.
    renamed = patients.update(conn, normal_id, "123", "김영수")
    settled = patients.update(conn, lone_id, "45", "이몽룡")

    # Assert
    assert renamed.name == "김영수"
    assert settled.chart_no == "45"
    assert patients.get(conn, long_id).chart_no == "00123"


def test_register_rejects_a_number_whose_group_has_a_pending_row(conn):
    # Arrange
    _raw_patient(conn, "0123", "홍길동")

    # Act
    with pytest.raises(patients.PatientRejected) as raised:
        patients.register(conn, "123", "김철수")

    # Assert
    assert str(raised.value) == patients.PENDING_CONFLICT_MESSAGE
    assert raised.value.field == "chart_no"
    assert _count(conn) == 1
