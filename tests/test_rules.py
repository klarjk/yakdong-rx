"""처방전 계산·검증·약종 프리셋 — 계산 정본(`rules`).

핵심 계약은 셋이다.

1. 기본값 스냅샷으로 돌린 계산이 원본 식과 **정확히 같다**(원본 동일성).
2. 계수·상수·환산은 설정 스냅샷에서 오고, 환산 1돈 `0`은 기본값으로 바뀌지 않는다.
3. 약종을 다시 골라도 자동 추가 약재가 쌓이지 않는다(hidden 3필드 왕복).

계산 함수는 설정을 스스로 읽지 않으므로 스냅샷을 직접 만들어 넘긴다. 환자 정보는 전부
가짜 값이다.
"""
from __future__ import annotations

import itertools
import unicodedata
from datetime import date

import pytest

from yakdong_rx import rules, settings
from yakdong_rx.sheetmap import ITEM_ROW_COUNT


# ── 공통 도우미 ──────────────────────────────────────────────────────────────


def _settings(**overrides) -> settings.Settings:
    """기본값 스냅샷(스키마 DEFAULT와 같은 값)에 필요한 칸만 덮어쓴다."""
    values = dict(
        don_to_gram=4.0,
        liquid1_coef=1.35,
        liquid1_const=800,
        liquid2_coef=2,
        liquid2_const=300,
        liquid2_enabled=True,
        auto_calc_default=True,
        payment_print=True,
        mono_print=False,
        export_dir=None,
        template_path=None,
    )
    values.update(overrides)
    return settings.Settings(**values)


def _kinds() -> list[settings.MedicineKind]:
    return [
        settings.MedicineKind(1, "한재", 20, 120, 42, "", 0),
        settings.MedicineKind(2, "중대", 20, 120, 42, "녹용중대", 1),
        settings.MedicineKind(3, "분골", 20, 120, 42, "녹용분골", 1.5),
        settings.MedicineKind(4, "반재", 8.75, 112.5, 21, "", 0),
        settings.MedicineKind(5, "", 0, 0, 0, "", 0),  # 이름이 빈 슬롯 = 없는 약종
    ]


def _base_form(**overrides):
    data = {"chub_count": "20", "dose_cc": "120", "po_count": "42", "don_to_gram": "4.0"}
    data.update(overrides)
    return data


def _blank_row() -> dict:
    return {"herb_name": "", "processing": "", "don": "", "gram": ""}


def _blank_items(count: int = 6) -> list[dict]:
    return [_blank_row() for _ in range(count)]


def _herb_items(count: int = 6) -> list[dict]:
    """첫 행에 사람이 넣은 약재 하나("황기")가 있는 목록."""
    items = _blank_items(count)
    items[0] = {"herb_name": "황기", "processing": "", "don": "4", "gram": ""}
    return items


def _next_prev(applied: rules.KindApplied) -> dict:
    """반환된 추적 상태를 다음 라운드의 prev로 돌려보낸다(화면 hidden 칸의 왕복)."""
    return {name: getattr(applied, name) for name in rules.KIND_STATE_FIELDS}


def _count_name(items: list[dict], name: str) -> int:
    return sum(1 for item in items if item["herb_name"] == name)


# ── compute: 원본 동일성 ─────────────────────────────────────────────────────


def test_compute_matches_hand_calculation_for_three_herb_prescription():
    """4돈·3돈·2돈, 첩수 20, 용량 120, 포수 42, 환산 4.0.

    손계산 — 그램=320/240/160, 약재총량=720, 총물량①=720*1.35+120*42+800=6812,
    총물량②=720*2+300+120*42=6780.
    """
    # Arrange
    form = _base_form(don_1="4", don_2="3", don_3="2")

    # Act
    computed = rules.compute(form, _settings())

    # Assert
    assert computed.grams[:3] == ["320", "240", "160"]
    assert computed.total_herb_g == "720"
    assert computed.total_liquid_cc_1 == "6812"
    assert computed.total_liquid_cc_2 == "6780"
    assert computed.warnings == []


def test_compute_empty_form_matches_answer_sheet_fixed_points():
    """입력이 전부 비면 약재총량 0 / 총물량 800·300 — 서식 재현의 고정점이다."""
    # Act
    computed = rules.compute({}, _settings())

    # Assert
    assert computed.total_herb_g == "0"
    assert computed.total_liquid_cc_1 == "800"
    assert computed.total_liquid_cc_2 == "300"
    assert all(gram is None for gram in computed.grams)
    assert len(computed.grams) == ITEM_ROW_COUNT == 30
    assert computed.raw_total_liquid_cc_1 == 800.0
    assert computed.raw_total_liquid_cc_2 == 300.0


def test_compute_decimal_don_and_chub_count_without_float_drift():
    """0.5돈 × 22.5첩 × 4.0 = 45g — 표시값이 "44.999..."가 되지 않는다."""
    # Arrange
    form = _base_form(chub_count="22.5", dose_cc="0", po_count="0", don_1="0.5")

    # Act
    computed = rules.compute(form, _settings())

    # Assert
    assert computed.grams[0] == "45"
    assert computed.total_herb_g == "45"


def test_compute_treats_non_numeric_don_as_zero_and_warns_instead_of_raising():
    # Arrange
    form = _base_form(don_1="abc")

    # Act
    computed = rules.compute(form, _settings())

    # Assert
    assert computed.grams[0] is None
    assert computed.raw_grams[0] == 0.0
    assert computed.warnings == ["1번째 약재의 돈 값을 숫자로 읽을 수 없습니다."]


def test_compute_treats_special_float_strings_as_zero_not_500():
    """`inf`·`nan`·`1e400`은 `float()`를 통과하지만 유한하지 않다 — 0 취급 + 경고."""
    for special in ("inf", "-inf", "nan", "1e400", "Infinity"):
        # Arrange
        form = _base_form(don_1=special)

        # Act
        computed = rules.compute(form, _settings())

        # Assert
        assert computed.grams[0] is None, special
        assert computed.total_herb_g == "0", special
        assert any("숫자로 읽을 수 없습니다" in w for w in computed.warnings), special


def test_compute_warns_on_non_numeric_header_fields_and_uses_zero():
    """첩수·용량·포수가 숫자가 아니면 0으로 보고 라벨 붙은 경고를 남긴다."""
    # Arrange
    form = {"chub_count": "열", "dose_cc": "x", "po_count": "y", "don_1": "4"}

    # Act
    computed = rules.compute(form, _settings())

    # Assert
    assert computed.warnings == [
        "첩수 값을 숫자로 읽을 수 없습니다.",
        "용량 값을 숫자로 읽을 수 없습니다.",
        "포수 값을 숫자로 읽을 수 없습니다.",
    ]
    assert computed.raw_total_herb_g == 0.0
    assert computed.raw_total_liquid_cc_1 == 800.0


def test_compute_blank_fields_do_not_warn():
    # Act
    computed = rules.compute({"chub_count": "  ", "dose_cc": "", "don_1": ""}, _settings())

    # Assert
    assert computed.warnings == []


_DONS = [0.25 * k for k in range(0, 33)]            # 0 ~ 8돈, 0.25 간격
_CHUBS = [8.75, 12.5, 20, 22.5, 30]
_CONVS = [3.75, 4.0]
_DOSES = [0, 112.5, 120]
_POS = [0, 21, 42]


def test_compute_raw_totals_equal_the_original_formula_exactly():
    """원본 식을 테스트 안에 그대로 적고 raw 값을 `==`로 비교한다(허용 오차 없음).

    그램 = 돈 × 첩수 × 환산, 약재총량 = Σ그램,
    총물량1 = 약재총량*1.35 + 용량*포수 + 800,
    총물량2 = 약재총량*2 + 300 + 용량*포수.
    """
    # Arrange
    snapshot = _settings()
    checked = 0
    for index, (chub, conv, dose, po) in enumerate(
        itertools.product(_CHUBS, _CONVS, _DOSES, _POS)
    ):
        # 돈 값은 조합마다 0.25 간격 값 세 개를 돌려 가며 쓴다
        dons = [_DONS[(index * 3 + k * 7) % len(_DONS)] for k in range(3)]
        form = {
            "chub_count": str(chub), "dose_cc": str(dose), "po_count": str(po),
            "don_to_gram": str(conv),
            "don_1": str(dons[0]), "don_2": str(dons[1]), "don_3": str(dons[2]),
        }

        # Act
        computed = rules.compute(form, snapshot)

        # Assert — 원본 식
        grams = [d * chub * conv for d in dons] + [0.0] * (ITEM_ROW_COUNT - 3)
        total_herb = sum(grams)
        expected_1 = total_herb * 1.35 + dose * po + 800
        expected_2 = total_herb * 2 + 300 + dose * po
        assert computed.raw_grams == grams
        assert computed.raw_total_herb_g == total_herb
        assert computed.raw_total_liquid_cc_1 == expected_1, form
        assert computed.raw_total_liquid_cc_2 == expected_2, form
        checked += 1
    assert checked == len(_CHUBS) * len(_CONVS) * len(_DOSES) * len(_POS)


@pytest.mark.parametrize("don", _DONS)
def test_compute_single_row_gram_equals_original_formula_for_every_quarter_don(don):
    """돈 0.25 간격 전 구간에서 한 행의 그램이 원본 식과 정확히 같다."""
    # Arrange
    form = _base_form(chub_count="8.75", don_1=str(don), don_to_gram="3.75")

    # Act
    computed = rules.compute(form, _settings())

    # Assert
    assert computed.raw_grams[0] == don * 8.75 * 3.75
    assert computed.raw_total_liquid_cc_1 == (don * 8.75 * 3.75) * 1.35 + 120 * 42 + 800


# ── compute: 설정 스냅샷 ─────────────────────────────────────────────────────


def test_compute_uses_snapshot_coefficients_and_constants():
    """스냅샷의 계수·상수를 바꾸면 총물량이 그 값으로 계산된다 — 1.35/800/2/300이 코드에 없다."""
    # Arrange — 약재총량 = 4 × 20 × 4.0 = 320
    snapshot = _settings(
        liquid1_coef=1.5, liquid1_const=500, liquid2_coef=3, liquid2_const=100
    )
    form = _base_form(don_1="4")

    # Act
    computed = rules.compute(form, snapshot)

    # Assert
    assert computed.raw_total_herb_g == 320.0
    assert computed.raw_total_liquid_cc_1 == 320 * 1.5 + 120 * 42 + 500
    assert computed.raw_total_liquid_cc_2 == 320 * 3 + 120 * 42 + 100
    assert computed.total_liquid_cc_1 == "6020"
    assert computed.total_liquid_cc_2 == "6100"


def test_compute_second_line_is_zero_when_disabled():
    """둘째 식을 끄면 raw는 `0.0`, 표시는 "0" — 용량·포수가 있어도 마찬가지다."""
    # Arrange
    form = _base_form(don_1="4")

    # Act
    computed = rules.compute(form, _settings(liquid2_enabled=False))

    # Assert
    assert computed.raw_total_liquid_cc_2 == 0.0
    assert computed.total_liquid_cc_2 == "0"
    # 첫째 줄은 영향이 없다
    assert computed.raw_total_liquid_cc_1 == 320 * 1.35 + 120 * 42 + 800


def test_compute_form_don_to_gram_zero_is_not_replaced_by_default():
    """환산 1돈 `0`은 유효하게 읽힌 값이다 — 4.0으로 조용히 대체되면 안 된다."""
    # Arrange
    form = _base_form(don_to_gram="0", don_1="4", don_2="3")

    # Act
    computed = rules.compute(form, _settings(don_to_gram=4.0))

    # Assert
    assert computed.raw_grams == [0.0] * ITEM_ROW_COUNT
    assert all(gram is None for gram in computed.grams)
    assert computed.raw_total_herb_g == 0.0
    assert computed.warnings == []


def test_compute_blank_form_don_to_gram_falls_back_to_snapshot():
    """폼 칸이 비었을 때만 스냅샷 값을 쓴다 — 3.75로 확인한다(기본 4.0이 아니다)."""
    # Arrange
    form = {"chub_count": "20", "don_to_gram": "", "don_1": "4"}

    # Act
    computed = rules.compute(form, _settings(don_to_gram=3.75))
    missing_key = rules.compute({"chub_count": "20", "don_1": "4"}, _settings(don_to_gram=3.75))

    # Assert — 4 × 20 × 3.75 = 300
    assert computed.raw_grams[0] == 300.0
    assert missing_key.raw_grams[0] == 300.0


def test_compute_form_don_to_gram_wins_over_snapshot_when_present():
    """저장된 처방은 자기 환산 1돈이 정본이다 — 설정은 소급하지 않는다."""
    # Act
    computed = rules.compute(_base_form(don_to_gram="3.75", don_1="4"), _settings(don_to_gram=4.0))

    # Assert
    assert computed.raw_grams[0] == 300.0
    assert computed.total_herb_g == "300"


def test_compute_non_numeric_don_to_gram_warns_and_uses_snapshot():
    # Act
    computed = rules.compute(
        {"chub_count": "20", "don_to_gram": "사", "don_1": "4"}, _settings(don_to_gram=3.75)
    )

    # Assert
    assert computed.warnings == ["환산 1돈 = 값을 숫자로 읽을 수 없습니다."]
    assert computed.raw_grams[0] == 300.0


# ── validate_for_save ────────────────────────────────────────────────────────

_TODAY = date(2026, 8, 7)


def _save_form(**overrides):
    """저장 검증을 통과하는 최소 폼 한 벌. 차트번호·환자 이름은 폼에 없다."""
    data = _base_form(pres_date="2026-08-07", herb_name_1="황기", don_1="4")
    data.update(overrides)
    return data


def _validate(form, kinds=None):
    return rules.validate_for_save(
        form, rules.compute(form, _settings()), _kinds() if kinds is None else kinds, _TODAY
    )


def test_validate_passes_a_complete_prescription_without_blocking_or_warning():
    # Act
    blocking, warnings = _validate(_save_form())

    # Assert
    assert blocking == []
    assert warnings == []


def test_validate_does_not_require_chart_no_or_patient_name_in_form():
    """저장 요청은 환자 번호만 보낸다 — 차트번호·이름이 폼에 없어도 막히지 않는다."""
    # Arrange
    form = _save_form()
    assert "chart_no" not in form and "patient_name" not in form

    # Act
    blocking, _ = _validate(form)

    # Assert
    assert blocking == []


def test_validate_blocks_empty_date_and_herbs_future_and_unreadable_dates():
    """약재 0건 · 빈 처방일 · 미래 날짜 · 읽을 수 없는 날짜는 저장을 막는다."""
    # Act & Assert
    assert _validate(_save_form(herb_name_1=""))[0] == ["약재가 한 줄도 없습니다."]
    assert _validate(_save_form(pres_date=""))[0] == ["처방일이 비어 있습니다."]
    assert _validate(_save_form(pres_date="2055-07-09"))[0] == ["처방일이 미래입니다."]
    # 화면 표기가 `2026.7.24`로 바뀐 뒤에도 미래 날짜 차단이 살아 있다
    assert _validate(_save_form(pres_date="2055.7.9"))[0] == ["처방일이 미래입니다."]
    assert _validate(_save_form(pres_date="2026/08/07"))[0] == [
        "처방일을 2026.7.24 형식으로 읽을 수 없습니다."
    ]
    # 오늘은 미래가 아니다 — 점 표기·ISO·축약 모두
    assert _validate(_save_form(pres_date="2026-08-07"))[0] == []
    assert _validate(_save_form(pres_date="2026.8.7"))[0] == []
    assert _validate(_save_form(pres_date="260807"))[0] == []
    # 내일은 미래다
    assert _validate(_save_form(pres_date="2026.8.8"))[0] == ["처방일이 미래입니다."]


def test_validate_warns_on_duplicate_herb_rows_and_marks_identical_processing():
    """같은 약재가 두 줄이면 경고(차단 아님). NFD 이름도 같은 약재로 본다."""
    # Arrange — 1·3번은 수치까지 같고, 2·4번은 수치가 다르다
    nfd = unicodedata.normalize("NFD", "황기")
    form = _save_form(
        herb_name_1="황기", processing_1="밀자", don_1="4",
        herb_name_2="인삼", processing_2="", don_2="3",
        herb_name_3=nfd, processing_3="밀자", don_3="2",
        herb_name_4="인삼", processing_4="주초", don_4="1",
    )

    # Act
    blocking, warnings = _validate(form)

    # Assert
    assert blocking == []
    assert warnings == [
        "1번과 3번이 같은 약재입니다 — 수치도 같습니다: 황기",
        "2번과 4번에 같은 약재가 있습니다: 인삼",
    ]


def test_validate_carries_over_calculation_warnings_and_never_flags_total_amount():
    """`compute` 경고는 승계하고, 총량이 커도 경고하지 않는다."""
    # Act
    _, warnings = _validate(_save_form(don_2="abc", herb_name_2="인삼"))

    # Assert
    assert warnings == ["2번째 약재의 돈 값을 숫자로 읽을 수 없습니다."]
    for total_g in (1299, 1300, 1499, 1500):
        _, total_warnings = _validate(_save_form(chub_count="1", don_1=str(total_g / 4)))
        assert total_warnings == [], f"총량 {total_g}g에 경고가 붙었다"


def test_validate_blocks_text_over_the_limit_and_passes_the_limit_exactly():
    """상한을 1자 넘기면 막고(자르지 않는다), 상한 정확히는 통과한다."""
    # Act & Assert — 짧은 칸(처방명)
    assert _validate(_save_form(formula_name="가" * (rules.MAX_SHORT_TEXT + 1)))[0] == [
        f"처방명 칸이 너무 깁니다 — {rules.MAX_SHORT_TEXT}자 이내로 줄여 주세요."
    ]
    assert _validate(_save_form(formula_name="가" * rules.MAX_SHORT_TEXT))[0] == []
    # 긴 칸(메모) — 두 상한이 실제로 갈라져 있다
    assert _validate(_save_form(memo="나" * (rules.MAX_LONG_TEXT + 1)))[0] == [
        f"메모 칸이 너무 깁니다 — {rules.MAX_LONG_TEXT}자 이내로 줄여 주세요."
    ]
    assert _validate(_save_form(memo="나" * rules.MAX_LONG_TEXT))[0] == []
    assert _validate(_save_form(memo="나" * (rules.MAX_SHORT_TEXT + 1)))[0] == []
    # 약재 줄은 몇 번째 줄인지 알려준다
    assert _validate(_save_form(herb_name_1="다" * (rules.MAX_SHORT_TEXT + 1)))[0] == [
        f"1번 줄의 약재명 칸이 너무 깁니다 — {rules.MAX_SHORT_TEXT}자 이내로 줄여 주세요."
    ]
    assert _validate(_save_form(processing_1="라" * (rules.MAX_SHORT_TEXT + 1)))[0] == [
        f"1번 줄의 수치 칸이 너무 깁니다 — {rules.MAX_SHORT_TEXT}자 이내로 줄여 주세요."
    ]


def test_validate_length_limit_message_never_contains_the_input_value():
    """문구에 입력값이 섞이지 않는다(로그·화면에 개인정보가 새지 않게)."""
    # Act
    message = _validate(_save_form(memo="홍길동" * 100))[0][0]

    # Assert
    assert "홍길동" not in message


def test_validate_counts_length_in_composed_form():
    """눈에 40자인 분해형(NFD) 처방명은 저장되는 형태(NFC)로 세므로 막히지 않는다."""
    # Arrange
    nfd = unicodedata.normalize("NFD", "가" * rules.MAX_SHORT_TEXT)
    assert len(nfd) > rules.MAX_SHORT_TEXT

    # Act & Assert
    assert _validate(_save_form(formula_name=nfd))[0] == []


def test_validate_blocks_a_medicine_kind_slot_with_blank_name():
    """이름이 빈 슬롯·없는 슬롯·숫자가 아닌 값은 알 수 없는 약종이다."""
    # Act & Assert
    for bad in ("5", "9", "abc", "1.5"):
        assert _validate(_save_form(medicine_kind_slot=bad))[0] == ["약종을 알 수 없습니다."], bad


def test_validate_passes_known_kind_and_unset_kind():
    # Act & Assert
    assert _validate(_save_form(medicine_kind_slot="2"))[0] == []
    assert _validate(_save_form(medicine_kind_slot=""))[0] == []
    assert _validate(_save_form(medicine_kind_slot="  "))[0] == []
    assert _validate(_save_form())[0] == []


# ── remove_item ──────────────────────────────────────────────────────────────


def test_remove_item_shifts_following_rows_up_and_appends_blank_row():
    # Arrange
    items = [
        {"herb_name": f"herb{i}", "processing": "", "don": str(i), "gram": ""}
        for i in range(1, 5)
    ]

    # Act
    result = rules.remove_item(items, 2)

    # Assert
    assert len(result) == 4
    assert [item["herb_name"] for item in result] == ["herb1", "herb3", "herb4", ""]


def test_remove_item_handles_last_row_and_single_item_list():
    # Arrange
    four = [
        {"herb_name": f"herb{i}", "processing": "", "don": str(i), "gram": ""}
        for i in range(1, 5)
    ]
    single = [{"herb_name": "herb1", "processing": "", "don": "1", "gram": ""}]

    # Act
    last = rules.remove_item(four, 4)
    only = rules.remove_item(single, 1)

    # Assert
    assert [item["herb_name"] for item in last] == ["herb1", "herb2", "herb3", ""]
    assert only == [{"herb_name": "", "processing": "", "don": "", "gram": ""}]


def test_remove_item_ignores_out_of_range_index():
    # Arrange
    items = [{"herb_name": "herb1", "processing": "", "don": "1", "gram": ""}]

    # Act & Assert
    assert rules.remove_item(items, 0) == items
    assert rules.remove_item(items, 2) == items


# ── 날짜 ─────────────────────────────────────────────────────────────────────


def test_parse_pres_date_accepts_dotted_padded_and_iso():
    # Act & Assert
    assert rules.parse_pres_date("2026.7.24") == date(2026, 7, 24)
    assert rules.parse_pres_date("2026.07.24") == date(2026, 7, 24)
    assert rules.parse_pres_date("2026-07-24") == date(2026, 7, 24)
    assert rules.parse_pres_date("  2026.7.24  ") == date(2026, 7, 24)


def test_parse_pres_date_rejects_two_digit_years_impossible_dates_and_junk():
    """두 자리 연도를 받아 세기를 추정하면 1926년과 2026년이 조용히 갈린다."""
    # Arrange
    rejected = [
        "26.7.24", "2026.13.1", "2026.2.30", "2026.07-24", "2026/07/24",
        "", "   ", "어제", None,
    ]

    # Act & Assert
    for raw in rejected:
        assert rules.parse_pres_date(raw) is None, f"거절해야 하는 입력을 통과시켰다: {raw!r}"


def test_format_pres_date_does_not_zero_pad_month_and_day():
    # Act & Assert
    assert rules.format_pres_date(date(2026, 7, 24)) == "2026.7.24"
    assert rules.format_pres_date("2026-07-24") == "2026.7.24"
    assert rules.format_pres_date(date(2026, 12, 31)) == "2026.12.31"
    assert rules.format_pres_date("2026-01-05") == "2026.1.5"


def test_format_pres_date_returns_unreadable_input_verbatim():
    # Act & Assert
    assert rules.format_pres_date("2026/07/24") == "2026/07/24"
    assert rules.format_pres_date("어제") == "어제"
    assert rules.format_pres_date(None) == ""


def test_parse_pres_date_input_accepts_four_shorthand_forms():
    # Act & Assert
    assert rules.parse_pres_date_input("26.8.20") == date(2026, 8, 20)
    assert rules.parse_pres_date_input("26-08-20") == date(2026, 8, 20)
    assert rules.parse_pres_date_input("260820") == date(2026, 8, 20)
    assert rules.parse_pres_date_input("20260820") == date(2026, 8, 20)


def test_parse_pres_date_input_reads_two_digit_year_as_2000s():
    # Act & Assert
    assert rules.parse_pres_date_input("99.1.2") == date(2099, 1, 2)
    assert rules.parse_pres_date_input("990102") == date(2099, 1, 2)


def test_parse_pres_date_input_rejects_impossible_calendar_dates():
    # Act & Assert
    for raw in ["26.2.30", "260230", "26.13.1"]:
        assert rules.parse_pres_date_input(raw) is None, raw


def test_parse_pres_date_input_rejects_superscripts_instead_of_raising():
    """`"²".isdigit()`는 참인데 `int("²")`는 `ValueError`다."""
    # Act & Assert
    assert rules.parse_pres_date_input("²²²²²²") is None
    assert rules.parse_pres_date_input("²²²²²²²²") is None


def test_parse_pres_date_input_rejects_mixed_separators_slash_and_ambiguous_digit_counts():
    # Act & Assert
    for raw in ["26.8-20", "2026/8/20", "2026820", "2608", "", "   ", None]:
        assert rules.parse_pres_date_input(raw) is None, f"거절해야 하는 입력을 통과시켰다: {raw!r}"


def test_parse_pres_date_input_delegates_four_digit_forms_and_strict_parser_stays_strict():
    # Act & Assert
    assert rules.parse_pres_date_input("2026.7.24") == date(2026, 7, 24)
    assert rules.parse_pres_date_input("2026.07.24") == date(2026, 7, 24)
    assert rules.parse_pres_date_input("2026-07-24") == date(2026, 7, 24)
    assert rules.parse_pres_date("26.7.24") is None
    assert rules.parse_pres_date("260820") is None
    assert rules.format_pres_date(date(2026, 8, 20)) == "2026.8.20"


# ── 금액·결제 ────────────────────────────────────────────────────────────────


def test_parse_amount_strips_display_commas_and_inherits_infinity_guard():
    # Act & Assert
    assert rules.parse_amount("200,000") == 200000.0
    assert rules.parse_amount("200000") == 200000.0
    assert rules.parse_amount("  200,000  ") == 200000.0
    assert rules.parse_amount(200000) == 200000.0
    assert rules.parse_amount("") is None
    assert rules.parse_amount(None) is None
    assert rules.parse_amount("abc") is None
    assert rules.parse_amount("inf") is None
    assert rules.parse_amount("nan") is None
    assert rules.parse_amount("1e400") is None


def test_format_amount_uses_thousand_separator_and_rounds_half_up():
    """은행가 반올림이면 `1234.5`가 `1,234`가 된다 — 사사오입이어야 한다."""
    # Act & Assert
    assert rules.format_amount(200000.0) == "200,000"
    assert rules.format_amount(1234.6) == "1,235"
    assert rules.format_amount(1234.5) == "1,235"
    assert rules.format_amount(999) == "999"
    assert rules.format_amount(-5000) == "-5,000"
    assert rules.format_amount("200,000") == "200,000"


def test_format_amount_shows_zero_but_blanks_missing_values():
    # Act & Assert
    assert rules.format_amount(0) == "0"
    assert rules.format_amount(0.0) == "0"
    assert rules.format_amount(None) == ""
    assert rules.format_amount("") == ""
    assert rules.format_amount("abc") == ""


def test_split_payment_sends_a_value_to_exactly_one_of_the_two_columns():
    # Act & Assert — 숫자는 금액 칸으로만
    assert rules.split_payment("200,000") == (200000.0, None)
    assert rules.split_payment("0") == (0.0, None)
    assert rules.split_payment("-5000") == (-5000.0, None)
    # 글자는 글자 칸으로만(원문 그대로)
    assert rules.split_payment("건보") == (None, "건보")
    assert rules.split_payment("350000 (1/2)") == (None, "350000 (1/2)")
    assert rules.split_payment("  자보  ") == (None, "자보")
    # 빈 값은 어느 칸도 차지하지 않는다
    assert rules.split_payment("") == (None, None)
    assert rules.split_payment("   ") == (None, None)
    assert rules.split_payment(None) == (None, None)


def test_split_payment_refuses_a_form_value_that_is_not_a_string():
    """파일 파트 객체의 repr가 의무기록에 남으면 안 된다."""
    # Arrange
    class _NotAString:
        def __str__(self):
            return "UploadFile(filename='a.txt')"

    # Act & Assert
    assert rules.split_payment(_NotAString()) == (None, None)
    assert rules.split_payment(200000) == (200000.0, None)


def test_format_payment_shows_the_letters_when_there_are_any():
    # Act & Assert
    assert rules.format_payment(None, "건보") == "건보"
    assert rules.format_payment(200000.0, None) == "200,000"
    assert rules.format_payment(0.0, None) == "0"
    assert rules.format_payment(None, "") == ""
    assert rules.format_payment(None, None) == ""
    assert rules.format_payment(200000.0, "건보") == "건보"


def test_validate_neither_blocks_nor_nags_on_a_lettered_or_negative_amount():
    """금액은 차단하지 않는다. 글자는 경고도 없고, 음수만 알린다."""
    # Act
    lettered = _validate(_save_form(payment_amount="이십만원"))
    negative = _validate(_save_form(payment_amount="-5000"))
    fine = _validate(_save_form(payment_amount="200,000"))
    empty = _validate(_save_form(payment_amount=""))

    # Assert
    assert lettered == ([], [])
    assert negative == ([], ["결제 금액이 음수입니다."])
    assert fine == ([], [])
    assert empty == ([], [])


def test_parse_amount_rejects_values_at_or_beyond_the_cap():
    """1조 원 이상은 읽지 않는다 — `Decimal` 기본 정밀도를 넘겨 되읽기에서 터진다."""
    # Act & Assert
    assert rules.parse_amount("999,999,999,999") == 999999999999.0
    assert rules.parse_amount("1,000,000,000,000") is None
    assert rules.parse_amount("1" + "0" * 29) is None
    assert rules.parse_amount("1e29") is None
    assert rules.parse_amount("-" + "1" + "0" * 29) is None


def test_format_amount_never_raises_on_absurd_values_already_in_the_database():
    # Act & Assert
    for value in [1e29, 1e30, 1e300, float(10**29), -1e30, 1e12]:
        assert rules.format_amount(value) == "", f"{value!r}"
    assert rules.format_amount(999999999999.0) == "999,999,999,999"


def test_parse_amount_rounds_to_won_so_save_and_reload_do_not_drift():
    # Act & Assert
    assert rules.parse_amount("1234.5") == 1235.0
    assert rules.parse_amount("1234.4") == 1234.0
    assert rules.parse_amount("200,000.0") == 200000.0
    once = rules.parse_amount("1234.5")
    assert rules.parse_amount(rules.format_amount(once)) == once


def test_validate_warns_only_when_a_numeric_amount_overruns_the_cap():
    # Act & Assert
    assert _validate(_save_form(payment_amount="이십만원")) == ([], [])
    assert _validate(_save_form(payment_amount="1" + "0" * 29)) == (
        [], ["결제 금액이 너무 큽니다 — 금액이 아니라 적은 그대로 저장됩니다."]
    )
    assert _validate(_save_form(payment_amount="999,999,999,999")) == ([], [])


def test_parse_amount_rejects_values_that_only_cross_the_cap_by_rounding():
    # Act & Assert
    assert rules.parse_amount("999999999999.6") is None
    assert rules.parse_amount("-999999999999.6") is None
    assert rules.parse_amount("999999999999.4") == 999999999999.0
    for raw in ("999999999999.4", "999999999999", "200,000", "0"):
        value = rules.parse_amount(raw)
        assert value is not None
        assert rules.format_amount(value) != "", raw


# ── apply_medicine_kind: 프리셋 ──────────────────────────────────────────────


def test_apply_kind_fills_chub_dose_po_from_preset_through_format_exact():
    """프리셋 값이 입력칸 문자열로 들어간다 — 반올림하면 8.75가 "8.8"로 굳는다."""
    # Act
    result = rules.apply_medicine_kind(_herb_items(), 4, _kinds(), {})

    # Assert
    assert result.chub_count == "8.75"
    assert result.chub_count != "8.8"
    assert result.dose_cc == "112.5"
    assert result.po_count == "21"
    assert result.warnings == []


def test_apply_kind_accepts_slot_given_as_form_string():
    # Act
    result = rules.apply_medicine_kind(_herb_items(), "4", _kinds(), {})

    # Assert
    assert result.chub_count == "8.75"


def test_apply_kind_signature_takes_no_current_chub_so_preset_always_wins():
    """사람이 넣은 기존 첩수를 받는 인자가 없다 — 어떤 prev를 넘겨도 프리셋이 반환된다."""
    # Act
    result = rules.apply_medicine_kind(
        _herb_items(), 4, _kinds(), {"chub_count": "13", "dose_cc": "99", "po_count": "7"}
    )

    # Assert
    assert (result.chub_count, result.dose_cc, result.po_count) == ("8.75", "112.5", "21")


@pytest.mark.parametrize("slot", [5, 9, 0, "abc", "", None, "2.5"])
def test_apply_kind_unknown_slot_changes_nothing_and_warns(slot):
    """이름 빈 슬롯·없는 슬롯·숫자 아닌 값 → 안내 한 줄, 입력칸은 None(바꾸지 않음), 목록 불변."""
    # Arrange
    items = _herb_items()

    # Act
    result = rules.apply_medicine_kind(items, slot, _kinds(), {})

    # Assert
    assert result.warnings == ["약종을 알 수 없습니다."]
    assert result.chub_count is None
    assert result.dose_cc is None
    assert result.po_count is None
    assert result.items == items


def test_apply_kind_unknown_slot_keeps_existing_tracking():
    """알 수 없는 약종이어도 직전 추적 상태를 지우지 않는다."""
    # Arrange
    first = rules.apply_medicine_kind(_herb_items(), 2, _kinds(), {})

    # Act
    result = rules.apply_medicine_kind(first.items, 5, _kinds(), _next_prev(first))

    # Assert
    assert _next_prev(result) == _next_prev(first)
    assert result.items == first.items


def test_apply_kind_does_not_mutate_the_input_items():
    # Arrange
    items = _herb_items()
    snapshot = [dict(item) for item in items]

    # Act
    rules.apply_medicine_kind(items, 2, _kinds(), {})

    # Assert
    assert items == snapshot


# ── apply_medicine_kind: 자동 추가 약재 ──────────────────────────────────────


def test_apply_kind_inserts_auto_herb_after_last_herb_when_none_tracked_or_present():
    """추적 없음 + 목록에 자동 약재 없음 → 마지막 약재 다음 행에 넣고 추적을 시작한다."""
    # Act
    result = rules.apply_medicine_kind(_herb_items(), 2, _kinds(), {})

    # Assert
    assert result.items[1] == {"herb_name": "녹용중대", "processing": "", "don": "1", "gram": ""}
    assert result.auto_herb_row == "2"
    assert result.auto_herb_name == "녹용중대"
    assert result.auto_herb_don == "1"


def test_apply_kind_inserts_after_the_last_herb_not_the_first_blank_row():
    """중간에 빈 행이 있어도 마지막 약재 뒤에 넣는다."""
    # Arrange
    items = _blank_items(6)
    items[0] = {"herb_name": "황기", "processing": "", "don": "4", "gram": ""}
    items[3] = {"herb_name": "인삼", "processing": "", "don": "3", "gram": ""}

    # Act
    result = rules.apply_medicine_kind(items, 2, _kinds(), {})

    # Assert
    assert result.items[4]["herb_name"] == "녹용중대"
    assert result.auto_herb_row == "5"
    assert result.items[1]["herb_name"] == ""


def test_apply_kind_writes_fractional_don_without_display_rounding():
    """자동 약재 돈수 1.5도 `format_exact`를 지난다."""
    # Act
    result = rules.apply_medicine_kind(_herb_items(), 3, _kinds(), {})

    # Assert
    assert result.items[1]["don"] == "1.5"
    assert result.auto_herb_don == "1.5"


def test_apply_kind_without_auto_herb_does_nothing_to_the_list():
    """자동 약재가 없는 약종은 추적 없을 때 목록을 건드리지 않는다."""
    # Act
    result = rules.apply_medicine_kind(_herb_items(), 1, _kinds(), {})

    # Assert
    assert result.items == _herb_items()
    assert result.auto_herb_row == ""
    assert result.auto_herb_name == ""
    assert result.auto_herb_don == ""
    assert result.warnings == []


def test_apply_kind_does_not_adopt_hand_added_auto_herb_already_in_the_list():
    """손으로 넣은 녹용은 입양하지 않는다 — 안내만 하고 추적도 시작하지 않는다."""
    # Arrange
    items = _blank_items(5)
    items[2] = {"herb_name": "녹용분골", "processing": "", "don": "1.5", "gram": ""}

    # Act
    result = rules.apply_medicine_kind(items, 3, _kinds(), {})

    # Assert
    assert result.items == items
    assert result.auto_herb_row == ""
    assert result.auto_herb_name == ""
    assert result.auto_herb_don == ""
    assert result.warnings == ["녹용분골이(가) 이미 있어 자동으로 넣지 않았습니다."]


def test_apply_kind_does_not_add_a_second_auto_herb_when_another_kinds_herb_is_present():
    """손으로 넣은 것이 다른 약종의 자동 약재여도 겹쳐 넣지 않는다."""
    # Arrange
    items = _blank_items(5)
    items[0] = {"herb_name": "녹용중대", "processing": "", "don": "1", "gram": ""}

    # Act
    result = rules.apply_medicine_kind(items, 3, _kinds(), {})

    # Assert
    assert result.items == items
    assert any("이미 있어" in w for w in result.warnings)


def test_apply_kind_warns_without_blocking_when_the_grid_is_full():
    """행이 가득 차면 넣지 못했다고 안내만 한다(예외·차단 없음)."""
    # Arrange
    items = [
        {"herb_name": f"herb{i}", "processing": "", "don": "1", "gram": ""} for i in range(3)
    ]

    # Act
    result = rules.apply_medicine_kind(items, 2, _kinds(), {})

    # Assert
    assert result.items == items
    assert result.auto_herb_row == ""
    assert any("가득 차" in w for w in result.warnings)
    assert result.chub_count == "20"  # 프리셋은 그대로 들어간다


def test_apply_kind_full_thirty_row_grid_warns():
    """실제 서식의 30행이 전부 찬 경우."""
    # Arrange
    items = [
        {"herb_name": f"약{i}", "processing": "", "don": "1", "gram": ""}
        for i in range(ITEM_ROW_COUNT)
    ]

    # Act
    result = rules.apply_medicine_kind(items, 2, _kinds(), {})

    # Assert
    assert result.items == items
    assert any("가득 차" in w for w in result.warnings)


# ── apply_medicine_kind: 누적 방지(핵심 함정) ────────────────────────────────


def test_reselecting_the_same_kind_three_times_keeps_exactly_one_auto_row():
    """반환된 추적 상태를 prev로 돌려보내면 같은 약종을 몇 번 골라도 행이 하나뿐이다."""
    # Arrange
    items = _herb_items()
    prev: dict = {}

    # Act
    for _ in range(3):
        applied = rules.apply_medicine_kind(items, 2, _kinds(), prev)
        items, prev = applied.items, _next_prev(applied)

    # Assert
    assert _count_name(items, "녹용중대") == 1
    assert sum(1 for item in items if item["herb_name"]) == 2
    assert items[1] == {"herb_name": "녹용중대", "processing": "", "don": "1", "gram": ""}
    assert prev["auto_herb_row"] == "2"


def test_switching_between_auto_herb_kinds_relabels_the_same_row_including_don():
    """돈수가 다른 약종 간 전환 — 녹용중대 1돈 → 녹용분골 1.5돈, 행은 그대로 하나."""
    # Arrange
    first = rules.apply_medicine_kind(_herb_items(), 2, _kinds(), {})

    # Act
    second = rules.apply_medicine_kind(first.items, 3, _kinds(), _next_prev(first))

    # Assert
    assert second.items[1] == {"herb_name": "녹용분골", "processing": "", "don": "1.5", "gram": ""}
    assert _count_name(second.items, "녹용중대") == 0
    assert sum(1 for item in second.items if item["herb_name"]) == 2
    assert second.auto_herb_row == "2"
    assert second.auto_herb_name == "녹용분골"
    assert second.auto_herb_don == "1.5"
    assert second.warnings == []


def test_switching_back_and_forth_does_not_accumulate_rows():
    """중대 → 분골 → 중대 → 분골을 오가도 약재 행은 계속 둘(황기 + 자동 약재)이다."""
    # Arrange
    items = _herb_items()
    prev: dict = {}

    # Act
    for slot in (2, 3, 2, 3, 3, 2):
        applied = rules.apply_medicine_kind(items, slot, _kinds(), prev)
        items, prev = applied.items, _next_prev(applied)
        # Assert — 매 라운드
        assert sum(1 for item in items if item["herb_name"]) == 2
        assert applied.warnings == []


def test_switching_to_kind_without_auto_herb_blanks_the_row_without_pulling_rows_up():
    """자동 약재 없는 약종으로 바꾸면 그 행이 비고 뒤 행이 당겨지지 않는다."""
    # Arrange — 2번 행에 자동 녹용, 3번 행에 사람이 넣은 약재
    first = rules.apply_medicine_kind(_herb_items(), 2, _kinds(), {})
    items = [dict(item) for item in first.items]
    items[2] = {"herb_name": "인삼", "processing": "", "don": "3", "gram": ""}

    # Act
    result = rules.apply_medicine_kind(items, 1, _kinds(), _next_prev(first))

    # Assert
    assert result.items[1] == _blank_row()
    assert result.items[2]["herb_name"] == "인삼"
    assert result.auto_herb_row == ""
    assert result.auto_herb_name == ""
    assert result.auto_herb_don == ""


def test_after_blanking_a_later_auto_herb_kind_inserts_again_without_leftovers():
    """한재로 비운 뒤 다시 중대를 고르면 행이 하나만 생긴다."""
    # Arrange
    first = rules.apply_medicine_kind(_herb_items(), 2, _kinds(), {})
    cleared = rules.apply_medicine_kind(first.items, 1, _kinds(), _next_prev(first))

    # Act
    again = rules.apply_medicine_kind(cleared.items, 2, _kinds(), _next_prev(cleared))

    # Assert
    assert _count_name(again.items, "녹용중대") == 1
    assert sum(1 for item in again.items if item["herb_name"]) == 2


def test_hand_edited_don_on_the_auto_row_is_left_alone_with_notice():
    """사람이 돈수를 2로 고친 자동 행은 다시 골라도(이름이 같아도) 건드리지 않고 안내한다."""
    # Arrange
    first = rules.apply_medicine_kind(_herb_items(), 2, _kinds(), {})
    edited = [dict(item) for item in first.items]
    edited[1]["don"] = "2"

    # Act
    result = rules.apply_medicine_kind(edited, 3, _kinds(), _next_prev(first))

    # Assert
    assert result.items[1] == {"herb_name": "녹용중대", "processing": "", "don": "2", "gram": ""}
    assert _count_name(result.items, "녹용분골") == 0
    assert any("녹용분골" in w and "넣지 않았습니다" in w for w in result.warnings)
    # 추적값은 그대로 잇는다
    assert _next_prev(result) == _next_prev(first)


def test_hand_edited_don_is_left_alone_even_when_reselecting_the_same_kind():
    # Arrange
    first = rules.apply_medicine_kind(_herb_items(), 2, _kinds(), {})
    edited = [dict(item) for item in first.items]
    edited[1]["don"] = "2"

    # Act
    result = rules.apply_medicine_kind(edited, 2, _kinds(), _next_prev(first))

    # Assert
    assert result.items[1]["don"] == "2"
    assert _count_name(result.items, "녹용중대") == 1
    assert result.warnings != []


def test_hand_edited_name_on_the_auto_row_is_left_alone():
    """이름을 고친 행도 앱이 넣은 그대로가 아니다."""
    # Arrange
    first = rules.apply_medicine_kind(_herb_items(), 2, _kinds(), {})
    edited = [dict(item) for item in first.items]
    edited[1]["herb_name"] = "인삼"

    # Act
    result = rules.apply_medicine_kind(edited, 3, _kinds(), _next_prev(first))

    # Assert
    assert result.items[1]["herb_name"] == "인삼"
    assert result.items[1]["don"] == "1"


def test_hand_edited_row_is_left_untouched_silently_when_new_kind_needs_no_auto_herb():
    """손댄 행이 있어도 새 약종에 자동 약재가 없으면 아무 일도 하지 않고 안내도 없다."""
    # Arrange
    first = rules.apply_medicine_kind(_herb_items(), 2, _kinds(), {})
    edited = [dict(item) for item in first.items]
    edited[1]["don"] = "2"

    # Act
    result = rules.apply_medicine_kind(edited, 1, _kinds(), _next_prev(first))

    # Assert
    assert result.items[1] == {"herb_name": "녹용중대", "processing": "", "don": "2", "gram": ""}
    assert result.warnings == []


# ── hidden 3필드의 필요성 ────────────────────────────────────────────────────


@pytest.mark.parametrize("missing", rules.KIND_STATE_FIELDS)
def test_dropping_any_one_tracking_field_breaks_the_relabel(missing):
    """세 필드 중 하나라도 빠지면 앱이 넣은 행을 알아보지 못한다.

    같은 약종을 다시 골라도 행이 늘지는 않지만(이미 있다는 안내), 다른 약종으로 바꿀 때
    그 행을 갈아 끼우지 못해 옛 약재가 남는다. 세 필드가 모두 있어야 행이 갈린다.
    """
    # Arrange
    first = rules.apply_medicine_kind(_herb_items(), 2, _kinds(), {})
    full_prev = _next_prev(first)
    partial_prev = {k: v for k, v in full_prev.items() if k != missing}

    # Act
    with_all = rules.apply_medicine_kind(first.items, 3, _kinds(), full_prev)
    with_partial = rules.apply_medicine_kind(first.items, 3, _kinds(), partial_prev)

    # Assert — 세 필드 모두: 같은 행이 분골로 바뀐다
    assert with_all.items[1]["herb_name"] == "녹용분골"
    assert with_all.warnings == []
    # 하나 빠짐: 행이 갈리지 않고 안내가 나온다(새 행이 생기지도 않는다)
    assert with_partial.items[1]["herb_name"] == "녹용중대"
    assert with_partial.items[1]["don"] == "1"
    assert with_partial.warnings != []
    assert sum(1 for item in with_partial.items if item["herb_name"]) == 2


def test_all_three_tracking_fields_present_means_no_accumulation_across_rounds():
    """세 필드를 모두 왕복시키면 몇 번을 골라도 누적이 없다(반례 쪽은 위 테스트)."""
    # Arrange
    items, prev = _herb_items(), {}

    # Act
    for slot in (2, 2, 3, 3, 2):
        applied = rules.apply_medicine_kind(items, slot, _kinds(), prev)
        items, prev = applied.items, _next_prev(applied)

    # Assert
    assert set(prev) == set(rules.KIND_STATE_FIELDS)
    assert sum(1 for item in items if item["herb_name"]) == 2
    assert all(prev.values())


def test_tracking_row_out_of_range_is_ignored_without_raising():
    """위조·손상된 추적값(범위 밖·숫자 아님)이 와도 예외 없이 처리한다."""
    # Arrange
    for row in ("99", "0", "-1", "abc", "1.5"):
        prev = {"auto_herb_row": row, "auto_herb_name": "녹용중대", "auto_herb_don": "1"}

        # Act
        result = rules.apply_medicine_kind(_herb_items(), 2, _kinds(), prev)

        # Assert — 범위 밖 추적은 "추적 없음"과 같게 다룬다
        assert result.items[1]["herb_name"] == "녹용중대", row
        assert result.auto_herb_row == "2", row


def test_second_liquid_line_keeps_the_original_term_order_with_fractional_dose():
    """둘째 줄은 원본 순서(약재총량×2 + 300 + 용량×포수)로 더한다.

    부동소수 덧셈은 순서에 따라 마지막 자리가 갈린다. 용량이 소수일 때 순서를 바꾸면 raw
    값이 원본과 한 자리 어긋나고, 그 값이 이제 DB에 저장된다(코드 리뷰 m1).
    """
    # Arrange — 약재총량이 정확히 0.74가 되도록 첩수·환산을 1로 둔다
    form = {"chub_count": "1", "don_to_gram": "1", "don_1": "0.74",
            "dose_cc": "99.9", "po_count": "42"}
    herb = 0.74 * 1.0 * 1.0

    # Act
    computed = rules.compute(form, _settings())

    # Assert
    assert computed.raw_total_liquid_cc_2 == herb * 2 + 300 + 99.9 * 42.0
    assert computed.raw_total_liquid_cc_1 == herb * 1.35 + 99.9 * 42.0 + 800
