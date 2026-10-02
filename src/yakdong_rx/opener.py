"""발행물 열기 — **운영체제 명령을 부르는 곳은 이 모듈 하나뿐이다**(ADR-002 7-1).

여는 경로는 서버가 만든 경로만이다. 화면이 보낸 경로 문자열을 여는 API를 만들지 않는다 —
그것은 같은 PC의 무엇이든 실행하는 문이다. 다른 모듈에 ``subprocess``·``os.system``·
``os.startfile``을 들이지 않는다.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def open_path(path: Path) -> None:
    """``path``를 연결 프로그램(엑셀·탐색기·Finder)으로 연다.

    윈도우 ``os.startfile``은 비동기이고 실제로 열렸는지 알려 주지 않는다 — 성공은 "요청을
    넘겼다"까지만 뜻한다. 실패하면 ``OSError``(윈도우) 또는 ``CalledProcessError``(맥)가
    올라가고, 호출자가 "발행 성공·열기 실패"로 따로 알린다.
    """
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606 - 연결 프로그램으로 여는 표준 함수
    elif sys.platform == "darwin":
        # 인자 목록, 셸 없음. `--` 뒤라 경로가 `-`로 시작해도 옵션으로 읽히지 않는다.
        subprocess.run(["open", "--", str(path)], check=True)  # noqa: S603,S607
    else:
        raise NotImplementedError("윈도우·맥 밖에서는 열기를 지원하지 않습니다")
