"""발행물 열기 — **운영체제 명령을 부르는 곳은 이 모듈 하나뿐이다**(ADR-002 7-1).

여는 경로는 서버가 만든 경로만이다. 화면이 보낸 경로 문자열을 여는 API를 만들지 않는다 —
그것은 같은 PC의 무엇이든 실행하는 문이다. 다른 모듈에 ``subprocess``·``os.system``·
``os.startfile``을 들이지 않는다.
"""
from __future__ import annotations

import os
import subprocess
import sys
import webbrowser
from collections.abc import Sequence
from pathlib import Path

#: 윈도우 프로세스 생성 깃발. ``subprocess``의 같은 이름 상수는 윈도우 파이썬에만 있어 값으로 둔다.
_DETACHED_PROCESS = 0x00000008
_CREATE_NEW_PROCESS_GROUP = 0x00000200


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


def open_url(url: str) -> bool:
    """서버가 쥔 고정 주소(신고 창구, ``report.CHANNELS``)를 기본 브라우저에 넘긴다(DEV_PLAN-011 011-N7).

    앱은 그 주소에 요청을 보내지 않는다 — 브라우저가 연다. 표준 ``webbrowser``를 쓴다(윈도우는 연결 프로그램,
    맥은 ``open``). 화면이 보낸 주소를 여기 넘기지 않는다. 넘겼으면 참.
    """
    return webbrowser.open(url)


def start_installer(path: Path, args: Sequence[str]) -> None:
    """받아 둔 업데이트 설치기를 띄우고 기다리지 않는다(ADR-006 결정 4).

    ``path``는 ``update``가 자료 폴더와 재검증한 판 정보로 만든 경로뿐이고, ``args``는
    ``update.installer_args``의 목록이다 — 화면·요청에서 오는 값은 여기 닿지 않는다.
    셸 실행(``os.startfile``)을 쓰지 않는다 — 출처 표시가 붙은 파일에서 확인 창을 띄우고 멈춘다.
    실패하면 ``OSError``가 올라가고, 부른 쪽이 실패 1로 센다.
    """
    if sys.platform == "win32":
        subprocess.Popen(  # noqa: S603 - 인자 목록, 셸 없음, 앱이 만든 경로만
            [str(path), *args],
            shell=False,
            close_fds=True,
            creationflags=_DETACHED_PROCESS | _CREATE_NEW_PROCESS_GROUP,
        )
    else:
        # 맥·그 밖에서는 업데이트를 적용하지 않는다(ADR-006 14-1). 부를 길이 없음을 코드로 밝힌다.
        raise NotImplementedError("윈도우 밖에서는 업데이트 설치기를 띄우지 않습니다")
