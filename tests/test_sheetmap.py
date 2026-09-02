"""시트 대응 정본(`sheetmap.py`)의 정상 경로와 경계를 단언한다."""

from yakdong_rx import sheetmap


def test_tag_labels_are_twelve_unique_keys():
    # Arrange
    caution_count = len(sheetmap.CAUTION_ITEMS)
    reference_count = len(sheetmap.REFERENCE_ITEMS)
    keys = [key for key, _ in sheetmap.CAUTION_ITEMS] + [
        key for key, _ in sheetmap.REFERENCE_ITEMS
    ]

    # Act & Assert
    assert caution_count == 9
    assert reference_count == 3
    assert len(keys) == 12
    assert len(set(keys)) == 12
    assert len(sheetmap.TAG_LABEL_BY_KEY) == 12
    assert set(sheetmap.TAG_LABEL_BY_KEY) == set(keys)


def test_item_row_count_is_derived_from_start_and_end():
    # Arrange & Act
    derived = sheetmap.ITEM_ROW_END - sheetmap.ITEM_ROW_START + 1

    # Assert
    assert sheetmap.ITEM_ROW_START == 5
    assert sheetmap.ITEM_ROW_END == 34
    assert sheetmap.ITEM_ROW_COUNT == derived
    assert sheetmap.ITEM_ROW_COUNT == 30


def test_calc_area_rows_has_eight_entries_including_hidden_multiplier():
    # Act & Assert
    assert len(sheetmap.CALC_AREA_ROWS) == 8
    assert tuple(sheetmap.CALC_AREA_ROWS) == (24, 25, 26, 27, 28, 30, 31, 34)
    assert 27 in sheetmap.CALC_AREA_ROWS


def test_payment_date_blank_text_has_exactly_eight_spaces():
    # Arrange
    expected = "월" + (" " * 8) + "일"

    # Act & Assert
    assert sheetmap.PAYMENT_DATE_BLANK_GAP == 8
    assert sheetmap.PAYMENT_DATE_BLANK_TEXT == expected


def test_payment_date_value_assembles_to_expected_spacing():
    # Arrange — sheetmap이 조립 함수를 두지 않으므로 테스트가 직접 조립한다.
    month, day = 9, 2

    # Act
    assembled = (
        f"{month}"
        f"{' ' * sheetmap.PAYMENT_DATE_MONTH_LEAD_GAP}월"
        f"{' ' * sheetmap.PAYMENT_DATE_MONTH_TRAIL_GAP}{day}"
        f"{' ' * sheetmap.PAYMENT_DATE_DAY_TRAIL_GAP}일"
    )

    # Assert
    assert sheetmap.PAYMENT_DATE_MONTH_LEAD_GAP == 1
    assert sheetmap.PAYMENT_DATE_MONTH_TRAIL_GAP == 3
    assert sheetmap.PAYMENT_DATE_DAY_TRAIL_GAP == 1
    assert assembled == "9 월   2 일"


def test_payment_method_has_three_states():
    # Act & Assert
    assert sheetmap.PAYMENT_METHOD_UNSET_TEXT == "현금 / 카드"
    assert sheetmap.PAYMENT_METHOD_CASH_TEXT == "현금"
    assert sheetmap.PAYMENT_METHOD_CARD_TEXT == "카드"
    assert (
        len(
            {
                sheetmap.PAYMENT_METHOD_UNSET_TEXT,
                sheetmap.PAYMENT_METHOD_CASH_TEXT,
                sheetmap.PAYMENT_METHOD_CARD_TEXT,
            }
        )
        == 3
    )
