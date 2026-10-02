"""OpenAPI 문서 덤프 — 화면 타입 생성의 입력."""
from __future__ import annotations

import json
from pathlib import Path

from yakdong_rx import openapi_dump


def test_main_writes_openapi_json_containing_boot_path(tmp_path: Path):
    # Arrange
    out = tmp_path / "nested" / "openapi.json"

    # Act
    code = openapi_dump.main([str(out)])

    # Assert
    assert code == 0
    schema = json.loads(out.read_text(encoding="utf-8"))
    assert "/api/common/boot" in schema["paths"]


def test_main_returns_usage_error_when_argument_count_is_wrong(
    tmp_path: Path, capsys
):
    # Act
    no_args = openapi_dump.main([])
    two_args = openapi_dump.main([str(tmp_path / "a.json"), str(tmp_path / "b.json")])

    # Assert
    assert no_args == 2
    assert two_args == 2
    assert not (tmp_path / "a.json").exists()
    assert "사용법" in capsys.readouterr().err
