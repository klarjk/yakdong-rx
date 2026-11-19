"""로그 설정 — 파일 하나, 크기 묶음, 환자 정보가 실릴 자리 닫기(ADR-002 6-4).

**예외는 종류와 호출 위치(파일·줄)만 남기고 메시지를 남기지 않는다.** 예외 메시지에는 값이
실린다(``ValueError: 홍길동 ...``). 이 앱의 모든 로그(uvicorn 오류 로거 포함)가 이 모듈의
서식기 하나를 지난다 — uvicorn에는 ``log_config=None``을 줘 루트 로거로 흘려보낸다.

경로·파일 이름을 로그 문구에 넣지 않는다. 발행 파일 이름에는 환자 이름이 들어간다.
"""
from __future__ import annotations

import logging
import sys
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FILE_NAME = "app.log"
_MAX_BYTES = 1_000_000
_BACKUP_COUNT = 3
_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


class SafeFormatter(logging.Formatter):
    """예외 메시지를 빼고 종류와 호출 위치만 쓰는 서식기."""

    def formatException(self, ei) -> str:  # noqa: N802 - logging.Formatter 이름을 덮는다
        exc_type, _exc, tb = ei
        name = exc_type.__name__ if exc_type is not None else "Exception"
        frames = [
            f"{Path(frame.filename).name}:{frame.lineno}" for frame in traceback.extract_tb(tb)
        ]
        where = " <- ".join(reversed(frames)) if frames else "?"
        return f"{name} at {where}"

    def formatStack(self, stack_info: str) -> str:  # noqa: N802
        return "(stack omitted)"


def configure(log_dir: Path | None, file_name: str = LOG_FILE_NAME) -> None:
    """루트 로거를 설정한다. ``log_dir``이 있으면 그 폴더의 회전 파일, 없으면 표준 오류.

    ``log_dir``은 앱이 정한 자리(``config.LOG_DIR``)라 없으면 만든다. 만들지 못하면 예외가
    그대로 올라간다 — 실행기의 기동 감싸기가 상자로 보인다(ADR-002 1-4).

    ``file_name``은 창 앱과 함께 도는 다른 프로세스(확장의 MCP 실행)가 자기 파일을 쓰게 한다 —
    회전 파일을 두 프로세스가 같이 쓰지 않는다(ADR-004 6-3).
    """
    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        handler: logging.Handler = RotatingFileHandler(
            log_dir / file_name,
            maxBytes=_MAX_BYTES,
            backupCount=_BACKUP_COUNT,
            encoding="utf-8",
        )
    else:
        # windowed 묶음에서는 sys.stderr가 None일 수 있다 — 그때는 파일 경로만 쓴다.
        handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(SafeFormatter(_FORMAT))
    root = logging.getLogger()
    for existing in list(root.handlers):
        root.removeHandler(existing)
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    # 접속 로그는 쿼리 문자열에 이름·차트번호를 싣는다. 실행기도 끄지만 여기서도 막는다.
    logging.getLogger("uvicorn.access").disabled = True
