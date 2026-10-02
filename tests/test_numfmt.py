"""숫자 문자열 변환 — 표시용 반올림(`format_display`)과 폼 복귀 무반올림(`format_exact`)."""
from __future__ import annotations

import pytest

from yakdong_rx import numfmt


# ── format_exact: 입력칸으로 되돌아가는 값, 반올림 금지 ─────────────────────────


def test_exact_keeps_quarter_step_value_without_display_rounding():
    """3.75는 "3.8"이 되면 안 된다 — 저장되면 모든 그램이 1.33% 커진다."""
    # Act
    text = numfmt.format_exact(3.75)

    # Assert
    assert text == "3.75"
    assert text != "3.8"


def test_exact_strips_float_noise():
    # Act & Assert
    assert numfmt.format_exact(1234.5600000000002) == "1234.56"
    assert numfmt.format_exact(0.1 + 0.2) == "0.3"


def test_exact_drops_decimal_point_for_whole_numbers():
    # Act & Assert
    assert numfmt.format_exact(30.0) == "30"
    assert numfmt.format_exact(0.0) == "0"
    assert numfmt.format_exact(800) == "800"


def test_exact_never_uses_exponent_notation():
    """입력칸에 `1e-05`가 실리면 사람도 코드도 되읽기 곤란하다."""
    # Act
    text = numfmt.format_exact(1e-05)

    # Assert
    assert text == "0.00001"
    assert "e" not in text.lower()


@pytest.mark.parametrize("value", [8.75, 112.5, 3.75, 0.25, 22.5, 1.35])
def test_exact_round_trips_through_float(value):
    """문자열을 다시 읽어도 같은 값이어야 한다(저장 때 그대로 다시 읽히므로)."""
    # Act & Assert
    assert float(numfmt.format_exact(value)) == value


def test_exact_handles_negative_values():
    # Act & Assert
    assert numfmt.format_exact(-2.5) == "-2.5"
    assert numfmt.format_exact(-4.0) == "-4"


# ── format_display: 표시 직전 1회 반올림 ────────────────────────────────────────


def test_display_rounds_to_one_decimal():
    # Act & Assert
    assert numfmt.format_display(3.75) == "3.8"
    assert numfmt.format_display(45.5) == "45.5"


def test_display_drops_decimal_point_for_whole_numbers():
    # Act & Assert
    assert numfmt.format_display(45.0) == "45"
    assert numfmt.format_display(0.0) == "0"


def test_display_collapses_values_that_round_to_whole_number():
    """44.96은 소수 한 자리로 반올림하면 45.0이므로 "45"다."""
    # Act & Assert
    assert numfmt.format_display(44.96) == "45"
    assert numfmt.format_display(44.999999999) == "45"
