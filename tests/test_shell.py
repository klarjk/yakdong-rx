"""`shell.shell_context()` 계약 테스트 (롤백 판정 3의 N3 몫).

시그니처가 위치 인자를 받지 않고, 반환 키가 정확히 열 개이며, 대기실·송출·요약 키가
하나도 없는 것을 단언한다. 이 시그니처는 001-N8·N9·N10이 바꾸지 않는다.
"""
from __future__ import annotations

import inspect

import pytest

from yakdong_rx import shell

_EXPECTED_KEYS = frozenset(
    {
        "page",
        "page_level",
        "strip",
        "notices",
        "patient",
        "history",
        "save",
        "delete",
        "export",
        "userform",
    }
)

#: 원본 3열 껍데기(대기실·송출·요약)에 있던 키. 이 판에서는 만들지 않는다.
_FORBIDDEN_KEYS = frozenset(
    {"waiting", "conn", "acu", "acu_status", "cast", "clinical_summary", "sync"}
)


def test_shell_context_default_returns_exactly_ten_keys():
    # Arrange / Act
    context = shell.shell_context()

    # Assert
    assert set(context.keys()) == _EXPECTED_KEYS
    assert len(context) == 10


def test_shell_context_default_six_domain_keys_are_none():
    context = shell.shell_context()

    for key in ("patient", "history", "save", "delete", "export", "userform"):
        assert context[key] is None


def test_shell_context_never_creates_waiting_room_keys():
    context = shell.shell_context(page="patients", notices=({"code": "x"},))

    assert _FORBIDDEN_KEYS.isdisjoint(context.keys())


def test_shell_context_carries_page_and_notices_through():
    context = shell.shell_context(page="settings", notices=({"code": "db_created"},))

    assert context["page"] == "settings"
    assert context["notices"] == [{"code": "db_created"}]


def test_shell_context_signature_is_keyword_only():
    """위치 인자를 하나도 두지 않는다 — 대기실 스냅샷이 첫 인자였던 원본과 같은
    모양이 다시 생기는 것을 막는다."""
    signature = inspect.signature(shell.shell_context)

    for parameter in signature.parameters.values():
        assert parameter.kind in (
            inspect.Parameter.KEYWORD_ONLY,
            inspect.Parameter.VAR_KEYWORD,
        )

    with pytest.raises(TypeError):
        shell.shell_context("prescription")  # type: ignore[misc]
