"""약재명 자동완성 — 후보의 출처는 과거 처방 이력뿐이다."""
from __future__ import annotations

import unicodedata

from yakdong_rx import herbs


def _seed(conn, prescriptions: list[list[str]]) -> None:
    """가짜 환자 한 명 아래에 처방을 만들고, 처방마다 주어진 약재명을 품목으로 넣는다."""
    conn.execute(
        "INSERT INTO patient (id, chart_no, name) VALUES (1, '0001', '홍길동')"
    )
    for pres_id, names in enumerate(prescriptions, start=1):
        conn.execute(
            "INSERT INTO prescription (id, patient_id, patient_no, patient_name, date) "
            "VALUES (?, 1, '0001', '홍길동', '2026-08-07')",
            (pres_id,),
        )
        for item_no, name in enumerate(names, start=1):
            conn.execute(
                "INSERT INTO prescription_item (prescription_id, item_no, herb_name, don) "
                "VALUES (?, ?, ?, 1)",
                (pres_id, item_no, name),
            )
    conn.commit()


def _names(results) -> list[str]:
    return [r.name for r in results]


def test_empty_history_returns_no_candidates(conn):
    """이력이 없는 새 사용자에게는 후보가 하나도 없다 — 그것이 정상이다."""
    # Act & Assert
    assert herbs.search_herbs(conn, "황") == []


def test_blank_or_none_query_returns_empty_list(conn):
    # Arrange
    _seed(conn, [["황기"]])

    # Act & Assert
    assert herbs.search_herbs(conn, "") == []
    assert herbs.search_herbs(conn, "   ") == []
    assert herbs.search_herbs(conn, None) == []


def test_prefix_matches_come_before_infix_matches(conn):
    """사용 횟수가 더 많아도 접두 일치가 먼저다."""
    # Arrange — "생강"은 3번 쓰였지만 질의 "강"의 접두 일치는 "강활"(1번)뿐이다
    _seed(conn, [["생강", "강활"], ["생강"], ["생강"]])

    # Act
    results = herbs.search_herbs(conn, "강")

    # Assert — "강활"(접두, 1회)이 "생강"(중간 일치, 3회)보다 앞
    assert _names(results) == ["강활", "생강"]


def test_results_are_ordered_by_use_count_within_same_match_kind(conn):
    # Arrange
    _seed(conn, [["황기", "황련"], ["황련"], ["황련", "황금"], ["황금"]])

    # Act
    results = herbs.search_herbs(conn, "황")

    # Assert — 황련 3회, 황금 2회, 황기 1회
    assert _names(results) == ["황련", "황금", "황기"]
    assert [r.use_count for r in results] == [3, 2, 1]


def test_limit_caps_the_number_of_results(conn):
    # Arrange
    _seed(conn, [[f"약{i}" for i in range(10)]])

    # Act
    results = herbs.search_herbs(conn, "약", limit=3)

    # Assert
    assert len(results) == 3
    assert len(herbs.search_herbs(conn, "약")) == 8  # 기본 한도


def test_decomposed_query_finds_composed_stored_name(conn):
    """맥 입력기가 흘린 NFD 질의어가 NFC로 저장된 약재를 찾는다."""
    # Arrange
    _seed(conn, [["황기"]])
    nfd_query = unicodedata.normalize("NFD", "황")
    assert nfd_query != "황"

    # Act
    results = herbs.search_herbs(conn, nfd_query)

    # Assert
    assert _names(results) == ["황기"]


def test_percent_in_query_is_literal_not_wildcard(conn):
    """`%`가 와일드카드로 먹히면 모든 약재가 쏟아진다."""
    # Arrange
    _seed(conn, [["황기", "100%약재"]])

    # Act
    results = herbs.search_herbs(conn, "%")

    # Assert
    assert _names(results) == ["100%약재"]


def test_underscore_in_query_is_literal_not_single_char_wildcard(conn):
    # Arrange
    _seed(conn, [["황기", "a_b약", "axb약"]])

    # Act
    results = herbs.search_herbs(conn, "a_b")

    # Assert — axb약이 `_` 와일드카드로 딸려 오면 안 된다
    assert _names(results) == ["a_b약"]


def test_backslash_in_query_is_literal(conn):
    # Arrange
    _seed(conn, [["황기", "가\\나"]])

    # Act & Assert
    assert _names(herbs.search_herbs(conn, "\\")) == ["가\\나"]


def test_result_names_are_only_names_stored_in_history(conn):
    """이명 자동 치환 경로가 없다 — 입력한 이름과 다른 약재가 후보로 나오지 않는다."""
    # Arrange — 이력에 "황기"만 있다. 흔한 이명으로 찾아도 이력에 없는 이름이 나오지 않는다.
    _seed(conn, [["황기"]])

    # Act
    stored = {"황기"}
    all_results = []
    for query in ("황", "기", "황기", "백출", "감초", "인삼"):
        all_results.extend(herbs.search_herbs(conn, query))

    # Assert
    assert {r.name for r in all_results} <= stored
    assert herbs.search_herbs(conn, "백출") == []


def test_deleted_prescription_herbs_still_appear(conn):
    """삭제 표시된 처방의 약재도 후보에 든다(약재명은 환자 정보가 아니다)."""
    # Arrange
    _seed(conn, [["천궁"]])
    conn.execute("UPDATE prescription SET deleted_at = '2026-08-08' WHERE id = 1")
    conn.commit()

    # Act & Assert
    assert _names(herbs.search_herbs(conn, "천궁")) == ["천궁"]


# ── unfamiliar — 이력에 없는 이름 (ADR-004 결정 17-4) ─────────────────────────


def test_unfamiliar_drops_names_found_in_history_and_keeps_given_order(conn):
    _seed(conn, [["황기", "감초"]])

    assert herbs.unfamiliar(conn, ["가짜약", "황기", "가짜약둘", "감초"]) == ["가짜약", "가짜약둘"]


def test_unfamiliar_matches_nfd_input_against_nfc_history_and_returns_nfc(conn):
    _seed(conn, [["황기"]])
    nfd_known = unicodedata.normalize("NFD", "황기")
    nfd_new = unicodedata.normalize("NFD", "가짜약")

    result = herbs.unfamiliar(conn, [nfd_known, nfd_new])

    assert result == [unicodedata.normalize("NFC", "가짜약")]
    assert unicodedata.is_normalized("NFC", result[0])


def test_unfamiliar_returns_duplicates_once_in_first_seen_order(conn):
    _seed(conn, [["황기"]])

    assert herbs.unfamiliar(conn, ["가짜둘", "가짜하나", "가짜둘", "가짜하나"]) == ["가짜둘", "가짜하나"]


def test_unfamiliar_counts_herbs_of_deleted_prescriptions_as_history(conn):
    _seed(conn, [["가짜약"]])
    conn.execute("UPDATE prescription SET deleted_at = '2026-08-08T09:00:00' WHERE id = 1")
    conn.commit()

    assert herbs.unfamiliar(conn, ["가짜약"]) == []


def test_unfamiliar_of_empty_list_or_blank_names_is_empty_and_everything_is_new_without_history(conn):
    assert herbs.unfamiliar(conn, []) == []
    assert herbs.unfamiliar(conn, ["", "   "]) == []
    assert herbs.unfamiliar(conn, ["가짜약", "", "가짜둘"]) == ["가짜약", "가짜둘"]
