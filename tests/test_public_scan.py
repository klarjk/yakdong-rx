"""공개 일반 패턴 검사(ADR-004 7-3) — 모양이 잡히는지와 저장소가 깨끗한지."""
from __future__ import annotations

import importlib.util
import io
import sys
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parent.parent / "tools" / "public_scan.py"
_spec = importlib.util.spec_from_file_location("public_scan", _PATH)
public_scan = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(public_scan)


# 걸릴 모양은 조각을 이어 만든다 — 이 파일 자체가 추적 파일 검사에 걸리지 않게.
_DOT = "."
_DASH = "-"


@pytest.mark.parametrize(
    "text",
    [
        "host = " + _DOT.join(["192", "168", "0", "12"]),
        _DOT.join(["10", "1", "2", "3"]) + ":5432",
        _DOT.join(["172", "20", "0", "5"]),
        "wss" + "://example.test/live",
        "ws" + "://host.local:8080",
        "900101" + _DASH + "1" + "234567",
    ],
)
def test_catches_shapes(text):
    assert public_scan.scan_text(text)


@pytest.mark.parametrize(
    "text",
    [
        "127.0.0.1:8600",
        "ws://127.0.0.1:9000/x",
        "ws://localhost/",
        "172.32.0.1",  # 172.16/12 밖
        "version 10.2.0",  # 세 마디 판 번호
        "1.10.1.2.3",  # 더 긴 점 묶음의 가운데
        "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
        "991301" + _DASH + "1" + "234567",  # 13월
    ],
)
def test_ignores_normal_text(text):
    assert public_scan.scan_text(text) == []


def test_allow_pair_is_file_and_match(tmp_path):
    allow = tmp_path / "allow.txt"
    address = _DOT.join(["192", "168", "0", "1"])
    allow.write_text(f"# 사유\ndocs/a.md\t{address}\n", encoding="utf-8")
    assert public_scan.load_allow(allow) == {("docs/a.md", address)}


def test_tracked_files_are_clean():
    assert public_scan.scan() == []


def test_main_prints_korean_on_non_utf8_console(monkeypatch):
    # 윈도우 빌드 기계의 표준 출력은 cp1252이고, -I 실행은 PYTHONIOENCODING을 읽지 않는다.
    raw = io.BytesIO()
    console = io.TextIOWrapper(raw, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", console)
    assert public_scan.main() == 0
    console.flush()
    assert "통과" in raw.getvalue().decode("utf-8")
