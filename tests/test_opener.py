"""발행물 열기 — 플랫폼별 분기. 실제로 파일을 열지 않고 호출 대상만 확인한다."""
from __future__ import annotations

import os
import subprocess
import sys
import webbrowser
from pathlib import Path

import pytest

from yakdong_rx import opener


def test_windows_opens_with_startfile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # Arrange
    target = tmp_path / "0001.xlsx"
    opened: list[Path] = []
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(os, "startfile", opened.append, raising=False)
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: pytest.fail("윈도우에서 subprocess가 불렸다")
    )

    # Act
    opener.open_path(target)

    # Assert
    assert opened == [target]


def test_mac_runs_open_command_with_double_dash_and_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """`--` 뒤라 경로가 `-`로 시작해도 옵션으로 읽히지 않는다."""
    # Arrange
    target = tmp_path / "-홍길동.xlsx"
    calls: list[tuple[list[str], dict]] = []
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: calls.append((args, kw)))

    # Act
    opener.open_path(target)

    # Assert
    assert calls == [(["open", "--", str(target)], {"check": True})]


def test_mac_propagates_open_command_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """호출자가 "발행 성공·열기 실패"로 따로 알릴 수 있어야 한다."""
    # Arrange
    def fail(args, **kw):
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", fail)

    # Act & Assert
    with pytest.raises(subprocess.CalledProcessError):
        opener.open_path(tmp_path / "a.xlsx")


def test_other_platforms_raise_not_implemented(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # Arrange
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: pytest.fail("리눅스에서 subprocess가 불렸다")
    )

    # Act & Assert
    with pytest.raises(NotImplementedError):
        opener.open_path(tmp_path / "a.xlsx")


def test_open_url_hands_the_address_to_webbrowser_and_returns_its_result(monkeypatch: pytest.MonkeyPatch):
    # Arrange
    calls: list[str] = []
    monkeypatch.setattr(webbrowser, "open", lambda url: calls.append(url) or True)

    # Act
    result = opener.open_url("https://example.invalid/new")

    # Assert
    assert calls == ["https://example.invalid/new"]
    assert result is True


def test_open_url_returns_false_when_webbrowser_could_not_open(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(webbrowser, "open", lambda url: False)

    assert opener.open_url("https://example.invalid/new") is False
