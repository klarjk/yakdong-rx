"""테스트 공통 픽스처.

**어느 픽스처도 사용자 홈(`config.APP_DIR`)을 건드리지 않는다.** 경로는 전부
``tmp_path`` 아래이고, 부트 설정 파일을 읽는 테스트는 :func:`boot_settings` 픽스처로
그 자리를 임시 폴더로 옮긴다.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from yakdong_rx import config, db


@pytest.fixture
def schema_sql() -> str:
    return config.SCHEMA_PATH.read_text(encoding="utf-8")


@pytest.fixture
def db_file(tmp_path: Path) -> Path:
    """아직 만들어지지 않은 DB 파일 자리."""
    return tmp_path / "rx.db"


@pytest.fixture
def conn(db_file: Path, schema_sql: str):
    """스키마가 적용된 임시 DB 커넥션."""
    with db.connect(db_file) as connection:
        connection.executescript(schema_sql)
        connection.commit()
        yield connection


@pytest.fixture
def boot_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """부트 설정 파일 자리를 임시 폴더로 옮기고, 내용을 써 넣는 함수를 준다.

    함수를 부르지 않으면 "파일이 없는 상태"다(전 항목 기본값).
    """
    path = tmp_path / "boot" / "settings.json"
    path.parent.mkdir()
    monkeypatch.setattr(config, "boot_settings_path", lambda: path)

    def write(payload: object) -> Path:
        text = payload if isinstance(payload, str) else json.dumps(payload)
        path.write_text(text, encoding="utf-8")
        return path

    return write
