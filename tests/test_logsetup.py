"""로그 설정 — 예외 메시지 차단, 회전 파일, 접속 로그 끄기."""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

import pytest

from yakdong_rx import logsetup


@pytest.fixture(autouse=True)
def restore_root_logger():
    """`configure`가 루트 로거를 갈아 끼우므로 테스트 뒤에 원상 복구한다."""
    root = logging.getLogger()
    handlers = list(root.handlers)
    level = root.level
    access = logging.getLogger("uvicorn.access")
    access_disabled = access.disabled
    yield
    for handler in list(root.handlers):
        root.removeHandler(handler)
        if handler not in handlers:
            handler.close()
    for handler in handlers:
        root.addHandler(handler)
    root.setLevel(level)
    access.disabled = access_disabled


def _raise_with_message() -> None:
    raise ValueError("홍길동 0001")


def test_safe_formatter_keeps_exception_type_and_location_but_drops_message():
    """예외 메시지에는 값이 실린다 — 종류와 `파일명:줄`만 남아야 한다."""
    # Arrange
    formatter = logsetup.SafeFormatter("%(message)s")
    try:
        _raise_with_message()
    except ValueError:
        import sys

        record = logging.LogRecord(
            "t", logging.ERROR, __file__, 1, "실패", None, sys.exc_info()
        )

    # Act
    output = formatter.format(record)

    # Assert
    assert "ValueError" in output
    assert "test_logsetup.py:" in output
    assert "홍길동" not in output
    assert "0001" not in output


def test_safe_formatter_omits_stack_info():
    # Arrange
    formatter = logsetup.SafeFormatter("%(message)s")
    record = logging.LogRecord("t", logging.ERROR, __file__, 1, "msg", None, None)
    record.stack_info = "Stack (most recent call last): 홍길동"

    # Act
    output = formatter.format(record)

    # Assert
    assert "홍길동" not in output
    assert "(stack omitted)" in output


def test_configure_creates_folder_and_writes_to_rotating_app_log(tmp_path: Path):
    # Arrange
    log_dir = tmp_path / "logs"

    # Act
    logsetup.configure(log_dir)
    logging.getLogger("yakdong_rx.test").info("기동 확인")
    for handler in logging.getLogger().handlers:
        handler.flush()

    # Assert
    assert log_dir.is_dir()
    assert "기동 확인" in (log_dir / "app.log").read_text(encoding="utf-8")
    handlers = logging.getLogger().handlers
    assert len(handlers) == 1
    handler = handlers[0]
    assert isinstance(handler, RotatingFileHandler)
    assert handler.maxBytes == 1_000_000
    assert handler.backupCount == 3
    assert isinstance(handler.formatter, logsetup.SafeFormatter)


def test_configure_disables_uvicorn_access_logger(tmp_path: Path):
    """접속 로그는 쿼리 문자열에 이름·차트번호를 싣는다."""
    # Arrange
    logging.getLogger("uvicorn.access").disabled = False

    # Act
    logsetup.configure(tmp_path / "logs")

    # Assert
    assert logging.getLogger("uvicorn.access").disabled is True


def test_configure_replaces_existing_handlers_instead_of_stacking(tmp_path: Path):
    """두 번 불러도 같은 줄이 두 번 찍히지 않는다."""
    # Act
    logsetup.configure(tmp_path / "logs")
    logsetup.configure(tmp_path / "logs")

    # Assert
    assert len(logging.getLogger().handlers) == 1
