"""문자열 정규화 단일 출처 — `nfc`(표현형만)와 `clean`(NFC + strip)."""
from __future__ import annotations

import unicodedata

from yakdong_rx import textnorm


def test_nfc_converts_decomposed_hangul_to_composed():
    # Arrange
    nfd = unicodedata.normalize("NFD", "황기")
    assert nfd != "황기"

    # Act
    result = textnorm.nfc(nfd)

    # Assert
    assert result == "황기"
    assert unicodedata.is_normalized("NFC", result)


def test_nfc_preserves_surrounding_whitespace():
    """공백 제거는 `clean`의 몫이다 — `nfc`는 정규화만 한다."""
    # Act & Assert
    assert textnorm.nfc("  황기 ") == "  황기 "
    assert textnorm.nfc(unicodedata.normalize("NFD", " 인삼\t")) == " 인삼\t"


def test_nfc_accepts_non_string_values():
    """DB 행 값이 문자열이 아니어도 500으로 죽지 않는다."""
    # Act & Assert
    assert textnorm.nfc(123) == "123"


def test_clean_normalizes_and_strips():
    # Arrange
    raw = "  " + unicodedata.normalize("NFD", "감초") + "\n"

    # Act
    result = textnorm.clean(raw)

    # Assert
    assert result == "감초"


def test_clean_returns_empty_string_for_none_and_blank():
    # Act & Assert
    assert textnorm.clean(None) == ""
    assert textnorm.clean("") == ""
    assert textnorm.clean("   ") == ""


def test_clean_keeps_leading_zeros():
    """`0123`과 `123`은 다른 번호다 — 숫자로 파싱했다 되돌리지 않는다."""
    # Act
    result = textnorm.clean("0123")

    # Assert
    assert isinstance(result, str)
    assert result == "0123"
    assert result != "123"


def test_clean_keeps_inner_whitespace():
    # Act & Assert
    assert textnorm.clean(" 숙지황  구증 ") == "숙지황  구증"


def test_clean_is_idempotent():
    # Arrange
    once = textnorm.clean(unicodedata.normalize("NFD", " 당귀 "))

    # Act & Assert
    assert textnorm.clean(once) == once
