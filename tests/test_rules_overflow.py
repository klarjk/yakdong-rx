"""계산 중 넘침 — 하나하나는 유한한 입력이 곱해져 inf/nan이 되어도 500을 내지 않는다.

`parse_number`는 입력 하나가 유한한지만 본다. 유한한 두 값의 곱은 inf가 될 수 있고, inf에
0을 곱하면 nan이다. 표시 직전 반올림(`int(...)`)이 그 값을 만나면 예외가 난다(보안 리뷰 H1).
"""
from __future__ import annotations

import math

import pytest

from yakdong_rx import rules
from yakdong_rx.settings import Settings


def _settings(**overrides) -> Settings:
    values = dict(
        don_to_gram=4.0, liquid1_coef=1.35, liquid1_const=800, liquid2_coef=2,
        liquid2_const=300, liquid2_enabled=True, auto_calc_default=True,
        payment_print=True, mono_print=False, export_dir=None, template_path=None,
        name_format="{날짜}_{차트번호}_{이름}",
    )
    values.update(overrides)
    return Settings(**values)


@pytest.mark.parametrize(
    "form",
    [
        {"chub_count": "1e300", "don_1": "1e300"},                       # 그램이 inf
        {"chub_count": "1e300", "don_1": "1e300", "don_to_gram": "0"},  # inf × 0 = nan
        {"dose_cc": "1e300", "po_count": "1e300"},                       # 총물량이 inf
        # 행마다 1e308(유한)이고 합계만 inf
        {"chub_count": "1e200", "don_to_gram": "1", "don_1": "1e108", "don_2": "1e108"},
    ],
)
def test_compute_does_not_raise_when_finite_inputs_overflow(form):
    # Act
    computed = rules.compute(form, _settings())

    # Assert — 예외 없이 끝나고, 저장될 원값에 inf·nan이 없으며, 경고가 남는다.
    raw = [*computed.raw_grams, computed.raw_total_herb_g,
           computed.raw_total_liquid_cc_1, computed.raw_total_liquid_cc_2]
    assert all(math.isfinite(value) for value in raw)
    assert computed.warnings


def test_compute_does_not_raise_when_a_setting_coefficient_overflows():
    # Arrange — 설정의 계수는 이 모듈 밖에서 검증된다. 그래도 화면이 죽으면 안 된다.
    form = {"chub_count": "20", "don_1": "1e10"}

    # Act
    computed = rules.compute(form, _settings(liquid1_coef=1e300))

    # Assert
    assert math.isfinite(computed.raw_total_liquid_cc_1)
    assert computed.warnings
