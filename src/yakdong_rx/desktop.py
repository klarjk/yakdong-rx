"""설치본 실행기 — 서버 스레드와 pywebview 창을 한 프로세스에 띄운다(ADR-002 1-4).

설치본의 ``yakdong-rx.exe``와 제작자 맥 앱(비공개 확장 저장소가 묶는다, ADR-004 8-1)이 이 모듈을
부른다. 맥 분기도 실사용 코드다. 묶지 않고 띄우는 개발 실행은 아래와 같다.

    uv run python -m yakdong_rx.desktop

묶지 않은 실행은 ``-dev``가 붙은 자료 폴더를 쓴다(ADR-004 8-6) — 실사용 자료 폴더를 열지 않는다.
다른 자리를 쓰려면 ``YAKDONG_RX_HOME=<폴더>``를 준다.

기동 순서:

1. 단일 실행 판정(윈도우 뮤텍스·맥 잠금 파일, 결정 7-3·ADR-004 8-5). 둘째 실행이면 첫 창을 앞으로
   올리고 끝낸다.
2. 로그 설정 — uvicorn보다 먼저.
3. 실행별 토큰, 포트 결정과 소켓 묶기.
4. 서버 스레드 → ``started``를 최대 30초 기다린다.
5. 창 생성 → ``webview.start()``(블록).
6. 창이 닫히면 종료 순서(결정 7-4). 맥의 앱 종료 요청(Cmd+Q·로그아웃)과 종료 신호(SIGTERM)도 같은 순서를 지난다.

**모듈 최상단은 표준 라이브러리와 ``ctypes``만 불러온다.** ``yakdong_rx.config``는 불러오는
순간 자료 폴더를 정하므로(``LOCALAPPDATA`` 부재·깨진 부트 설정) 그 예외도 기동 감싸기 안에서
나야 상자로 보인다. 감싸기는 2단계부터 창이 처음 뜨기까지다 — 둘째 실행의 정상 종료(1단계)와
창 닫은 뒤(6단계)는 감싸지 않는다. 맥은 잠금 파일이 자료 폴더에 있어 1단계에서 ``config``를
불러온다 — 1단계의 예외는 따로 잡아 같은 상자로 보인다.

**토큰은 창 다리(``js_api``)로만 건넨다.** 디스크·명령행·환경 변수에 쓰지 않는다. 다리 객체는
공개 메서드 넷(``get_token``·``set_dirty``·``choose_folder``·``choose_import``)만 갖는다 —
pywebview는 다리의 공개 속성에 달린 객체의
메서드까지 노출하므로, 창·서버 참조는 밑줄 속성의 닫힌 함수 안에만 둔다.
"""
from __future__ import annotations

import ctypes
import json
import logging
import os
import secrets
import signal
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Sequence
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

#: 창 제목. 둘째 실행이 이 제목으로 첫 창을 찾는다 — 환자 정보를 싣지 않는 고정 문자열이다.
APP_TITLE = "약동"

#: 단일 실행 뮤텍스 이름. **판이 바뀌어도 바꾸지 않는다** — Inno ``AppMutex``가 같은 이름을 본다.
MUTEX_NAME = "yakdong-rx-single-instance"

#: 업데이트 적용 중 표시(ADR-006 3-1·3-6). 넘김 뮤텍스는 앱이, 설치기 뮤텍스는 Inno ``SetupMutex``가 만든다.
#: **두 이름도 판이 바뀌어도 바꾸지 않는다** — 옛 판과 새 판이 같은 이름을 봐야 서로 막는다.
HANDOFF_MUTEX_NAME = "yakdong-rx-update-handoff"
SETUP_MUTEX_NAME = "yakdong-rx-setup-running"

#: 설치기가 끝에 띄운 실행의 표지(ADR-006 3-6·12-3). ``.iss``가 같은 글자를 붙인다 — **판이 바뀌어도 바꾸지 않는다.**
FROM_SETUP_ARG = "--from-setup"
#: 표지 실행이 업데이트 진행 중 판정이 풀리기를 기다리는 상한과 간격(ADR-006 3-6 셋째 항).
#: 사람이 누른 실행은 진행 중이면 기다리지 않고 곧바로 끝난다.
FROM_SETUP_WAIT_SECONDS = 30.0
UPDATE_BUSY_POLL_SECONDS = 0.5
#: 설치기를 띄운 뒤 설치기 뮤텍스가 나타나기를 기다리는 상한(ADR-006 3-1의 7단계) — 설치기의 앱 뮤텍스 대기
#: 30초(12-2)에 시작 지연 여유 5초를 더했다. 설치기 대기보다 먼저 끝나면 안 된다(3-7).
INSTALLER_APPEAR_TIMEOUT_SECONDS = 35.0
INSTALLER_APPEAR_POLL_SECONDS = 0.2

#: 둘째 실행이 첫 창·뮤텍스를 기다리는 상한(종료 순서의 서버 합류 상한 30초 + 여유)과 간격.
SECOND_INSTANCE_WAIT_SECONDS = 40.0
SECOND_INSTANCE_POLL_SECONDS = 0.5

SERVER_START_TIMEOUT_SECONDS = 30.0
SERVER_JOIN_TIMEOUT_SECONDS = 30.0

#: 저장하지 않은 편집이 있을 때 창을 닫으면 묻는 문구(디자인 사양서 2-12).
CLOSE_CONFIRM_MESSAGE = "저장하지 않은 처방이 있습니다. 닫으면 넣은 내용이 사라집니다. 닫을까요?"

#: WebView2 런타임(정식판)의 EdgeUpdate 클라이언트 키.
WEBVIEW2_CLIENT_ID = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"

_ERROR_ALREADY_EXISTS = 183
_SYNCHRONIZE = 0x00100000
_MB_OK_ICONERROR = 0x10
_SW_RESTORE = 9


class StartupError(Exception):
    """이 앱이 문구를 정한 기동 실패. 메시지는 그대로 상자에 보인다 — 경로·값을 싣지 않는다."""


# ── 기동 실패 표시 ───────────────────────────────────────────────────────────


def _show_startup_error(message: str, log_dir: Path | None) -> None:
    """기동 실패를 사람에게 보인다. 윈도우는 메시지 상자, 맥은 경고 창이다(ADR-004 8-4).

    묶은 맥 앱·로그인 자동 기동으로 뜨면 표준 오류는 아무도 못 본다. 둘 다 사람이 닫을 때까지
    돌아오지 않는다. 창 의존성(pyobjc)이 없는 맥 개발 실행과 그 밖의 운영체제는 표준 오류로 낸다.
    """
    text = message if log_dir is None else f"{message}\n\n로그: {log_dir}"
    if sys.platform == "win32":
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32")
        user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
        user32.MessageBoxW(None, text, APP_TITLE, _MB_OK_ICONERROR)
        return
    if sys.platform == "darwin":
        try:
            from AppKit import (
                NSAlert,
                NSAlertStyleCritical,
                NSApplication,
                NSApplicationActivationPolicyRegular,
            )
        except ImportError:
            pass  # 창 의존성 없이 띄운 개발 실행 — 아래 표준 오류로 낸다
        else:
            # 창이 뜨기 전의 실패라 앱 객체가 아직 없을 수 있다. 보통 앱으로 올려야 경고 창이 앞에 선다.
            application = NSApplication.sharedApplication()
            application.setActivationPolicy_(NSApplicationActivationPolicyRegular)
            application.activateIgnoringOtherApps_(True)
            alert = NSAlert.alloc().init()
            alert.setAlertStyle_(NSAlertStyleCritical)
            alert.setMessageText_(APP_TITLE)
            alert.setInformativeText_(text)
            alert.addButtonWithTitle_("확인")
            alert.runModal()
            return
    if sys.stderr is not None:
        print(f"{APP_TITLE}: {text}", file=sys.stderr)


def shown_failure_exit_code() -> int:
    """기동 실패를 사람에게 보인 **뒤**의 종료 코드. 윈도우는 1, 맥은 0이다(ADR-004 8-4 (b)).

    맥의 상시 구동은 "성공 종료가 아니면 다시 띄운다"로 건다. 기동 실패(DB 게이트·설정·포트)는 다시
    띄워도 낫지 않으므로, 사람이 경고 창을 닫은 뒤 0으로 끝내 다시 뜨지 않게 한다. 다시 뜨는 것은
    충돌(신호로 죽음·잡지 못한 예외)과 창이 뜬 뒤의 창 실행 실패뿐이다. "충돌했을 때만 다시 띄운다"로
    거는 쪽은 쓰지 않는다 — 강제 종료(SIGKILL)를 다시 띄우지 않는 것이 실측됐다.
    """
    return 0 if sys.platform == "darwin" else 1


def startup_error_message(exc: BaseException) -> str:
    """기동 예외를 상자 문구로 바꾼다. **예외 메시지를 싣지 않는다** — 값이 실릴 수 있다.

    이 앱이 정한 안내문과 예외 종류 이름만 쓴다. ``StartupError``만은 이 모듈이 문구를 정했으므로
    그대로 보인다.
    """
    if isinstance(exc, StartupError):
        return str(exc)
    names = {cls.__name__ for cls in type(exc).__mro__}
    if "BootSettingsError" in names:
        return "부트 설정 파일(settings.json)을 읽을 수 없습니다. 파일을 고치거나 지운 뒤 다시 실행하세요."
    if "SchemaTooNewError" in names:
        return "이 자료는 더 새 판에서 만들어졌습니다. 새 판을 다시 설치하세요."
    if "MigrationBackupError" in names:
        return (
            "자료를 새 판에 맞게 고치기 전에 백업하지 못해 시작하지 않았습니다. "
            "백업 폴더의 여유 공간과 권한을 확인하세요."
        )
    if "NotADatabaseError" in names:
        return "자료 파일이 처방 DB가 아닙니다."
    if "SchemaError" in names:
        return "자료 파일의 구조가 이 판과 맞지 않습니다."
    if isinstance(exc, KeyError):
        return "사용자 자료 폴더 위치를 찾을 수 없습니다."
    return f"시작하지 못했습니다 ({type(exc).__name__})."


# ── 단일 실행(윈도우 뮤텍스·맥 잠금 파일) ────────────────────────────────────


def _win_try_claim_mutex() -> int | None:
    """뮤텍스를 만든다. 이미 있으면(다른 실행이 쥐고 있음) ``None``, 아니면 핸들.

    핸들은 프로세스가 끝날 때까지 닫지 않는다 — 프로세스가 죽으면 운영체제가 푼다. 업데이트를 넘길 때만
    ``_release_single_instance``가 먼저 닫는다(ADR-006 3-1).
    """
    return _win_create_mutex(MUTEX_NAME)


def _win_create_mutex(name: str) -> int | None:
    """이름 붙은 뮤텍스를 만든다. 이미 있으면 ``None``, 아니면 핸들."""
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel32.CreateMutexW(None, False, name)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    if ctypes.get_last_error() == _ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return None
    return handle


def _win_close_handle(handle: int) -> None:
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle(handle)


def _win_mutex_exists(name: str) -> bool:
    """누군가 그 이름의 뮤텍스를 쥐고 있는가. 잡지 않고 열어 보기만 한다."""
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenMutexW.restype = wintypes.HANDLE
    kernel32.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    handle = kernel32.OpenMutexW(_SYNCHRONIZE, False, name)
    if not handle:
        return False
    _win_close_handle(handle)
    return True


def _update_in_progress() -> bool:
    """업데이트 적용이 진행 중인가 — 넘김 뮤텍스나 설치기 뮤텍스가 있다(ADR-006 3-6).

    맥은 업데이트를 적용하지 않으므로 언제나 거짓이다.
    """
    if sys.platform != "win32":
        return False
    try:
        return _win_mutex_exists(HANDOFF_MUTEX_NAME) or _win_mutex_exists(SETUP_MUTEX_NAME)
    except Exception as exc:
        # 업데이트 판정 실패가 기동을 막지 않는다(ADR-006 3-8) — 진행 중이 아닌 것으로 본다.
        logger.warning("업데이트 진행 중 판정 실패 (reason=%s)", type(exc).__name__)
        return False


class _UpdateBusy(Exception):
    """단일 실행 판정 도중 업데이트 진행 중을 보았다 — 곧바로 끝낸다(ADR-006 3-6)."""


#: 설치기 창을 찾는 조건(ADR-006 3-6 넷째 항). 제목 조건은 ``.iss``의 ``AppName``이다 — 다른 판매자의 Inno 설치기를 거른다.
#: 「약동」이 든 남의 Inno 창도 잡힐 수 있으나 하는 일이 앞으로 올리기뿐이라 둔다. 옛 판 이름 「약동 처방전」 창도 잡힌다.
INSTALLER_WINDOW_CLASS = "TWizardForm"
INSTALLER_WINDOW_TITLE_PART = "약동"


def _win_find_installer_window() -> int | None:
    """보이는 설치기 창(진행 창·손 설치 마법사)의 핸들. 없으면 ``None``."""
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    found: list[int] = []
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [enum_proc, wintypes.LPARAM]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]

    def each(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        if cls.value != INSTALLER_WINDOW_CLASS:
            return True
        title = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, title, 256)
        if INSTALLER_WINDOW_TITLE_PART in title.value:
            found.append(hwnd)
            return False
        return True

    user32.EnumWindows(enum_proc(each), 0)
    return found[0] if found else None


def _win_bring_forward(hwnd: int) -> None:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.ShowWindow(hwnd, _SW_RESTORE)
    user32.SetForegroundWindow(hwnd)


def _raise_installer_window() -> None:
    """진행 중으로 끝나는 실행이 설치기 창을 한 번 앞으로 올린다(ADR-006 3-6 넷째 항).

    기다리거나 다시 찾지 않는다. 창이 없거나 올리기가 거절되면 조용히 넘긴다 — 로그 설정 앞이라 남길 자리도 없다.
    """
    if sys.platform != "win32":
        return
    try:
        hwnd = _win_find_installer_window()
        if hwnd:
            _win_bring_forward(hwnd)
    except Exception:  # noqa: BLE001 — 창 올리기 실패가 끝내기를 막지 않는다
        pass


def _release_single_instance(handle: object) -> None:
    """단일 실행 표시를 놓는다 — 업데이트 설치기에 넘길 때만 쓴다(ADR-006 3-1의 5단계)."""
    if sys.platform == "win32":
        _win_close_handle(handle)  # type: ignore[arg-type]
        return
    import fcntl

    fcntl.flock(handle, fcntl.LOCK_UN)  # type: ignore[arg-type]
    handle.close()  # type: ignore[union-attr]


def _win_focus_first_window() -> bool:
    """첫 창을 찾아 앞으로 올린다. 최소화돼 있을 때만 복원한다(최대화 창을 줄이지 않는다)."""
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.FindWindowW.restype = wintypes.HWND
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    hwnd = user32.FindWindowW(None, APP_TITLE)
    if not hwnd:
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, _SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
    return True


def wait_for_first_instance(
    try_claim: Callable[[], object | None],
    focus_first: Callable[[], bool],
    *,
    timeout: float = SECOND_INSTANCE_WAIT_SECONDS,
    poll: float = SECOND_INSTANCE_POLL_SECONDS,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[str, object | None]:
    """둘째 실행의 대기(결정 7-3). 갈래 셋 중 하나를 ``(결과, 핸들)``로 돌려준다.

    - ``("focused", None)`` — 첫 창을 앞으로 올렸다. 끝낸다.
    - ``("claimed", 핸들)`` — 첫 실행이 종료 중이었다(닫은 직후 다시 누름). 첫 실행으로 기동한다.
    - ``("timeout", None)`` — 둘 다 아니다. "응답하지 않습니다" 상자를 보이고 끝낸다.
    """
    deadline = clock() + timeout
    while True:
        if focus_first():
            return "focused", None
        handle = try_claim()
        if handle is not None:
            return "claimed", handle
        if clock() >= deadline:
            return "timeout", None
        sleep(poll)


def _posix_try_claim_lock():
    """자료 폴더의 잠금 파일에 배타 잠금을 건다(ADR-004 8-5). 이미 잡혀 있으면 ``None``, 아니면 파일 핸들.

    핸들은 프로세스가 끝날 때까지 닫지 않는다 — 프로세스가 죽으면 운영체제가 잠금을 푼다. 잡으면
    자기 프로세스 번호를 적는다. 그 번호는 "첫 창이 살아 있다"는 표시이고 창이 닫히면 지운다
    (``_mark_window_closed``).
    """
    import fcntl

    from yakdong_rx import config

    config.APP_DIR.mkdir(parents=True, exist_ok=True)
    handle = open(config.INSTANCE_LOCK_PATH, "a+", encoding="ascii")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    handle.truncate(0)
    handle.write(str(os.getpid()))
    handle.flush()
    return handle


def _posix_focus_first_window() -> bool:
    """첫 실행의 창이 살아 있으면 앞으로 올려 보고 ``True``. 닫히는 중이면(번호가 지워짐) ``False``.

    잠금 파일에 적힌 프로세스 번호로 첫 실행을 찾는다. 앞으로 올리기는 해 보는 데까지다 — 맥이
    거절해도(다른 앱이 앞을 쥐고 있을 때) 첫 창은 살아 있으므로 둘째 실행은 끝낸다.
    """
    from yakdong_rx import config

    try:
        pid = int(config.INSTANCE_LOCK_PATH.read_text(encoding="ascii"))
    except (OSError, ValueError):
        return False
    if sys.platform == "darwin":
        try:
            from AppKit import NSApplicationActivateAllWindows, NSRunningApplication
        except ImportError:
            return True  # 창 의존성 없는 개발 실행 — 올리지 못할 뿐 첫 실행은 살아 있다
        first = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        if first is not None:
            first.activateWithOptions_(NSApplicationActivateAllWindows)
    return True


def _mark_window_closed(handle: object | None) -> None:
    """창이 닫혔음을 둘째 실행이 알 수 있게 한다 — 닫자마자 다시 누른 실행이 이어받는다(결정 7-3).

    윈도우는 창이 사라지면 둘째 실행의 창 찾기가 실패하므로 할 일이 없다. 맥은 잠금 파일의 프로세스
    번호를 지운다. 잠금은 그대로 쥔다 — 서버가 멎고 종료 백업이 끝날 때까지 둘째 실행은 기다린다.
    """
    if sys.platform == "win32":
        return
    handle.truncate(0)  # type: ignore[union-attr]
    handle.flush()  # type: ignore[union-attr]


def _claim_single_instance(after_update: bool = False) -> tuple[bool, object | None]:
    """1단계. ``(이어서 기동할지, 뮤텍스 핸들 또는 잠금 파일 핸들)``.

    윈도우는 이름 붙은 뮤텍스, 맥은 자료 폴더의 잠금 파일이다. 둘째 실행의 갈래는 같다
    (``wait_for_first_instance``).

    윈도우는 업데이트 진행 중(ADR-006 3-6)이면 기다리지 않고 끝낸다 — 기다리는 실행이 설치 폴더의 실행 파일을
    쥐어 설치를 실패시킨다. 판정 자리는 (가) 잡기 전, (나) 40초 고리의 매 반복 첫머리, (다) 잡은 직후(잡았으면
    놓는다) 셋이고, 끝날 때 설치기 창을 한 번 올린다. ``after_update``(설치기가 띄운 ``--from-setup`` 실행)는
    진행 중이 풀리기를 30초까지 기다린 뒤 끝내기 없이 평소 판정으로 간다. 맥은 이 판정을 보지 않는다.
    """
    if sys.platform == "win32":
        try_claim, focus_first = _win_try_claim_mutex, _win_focus_first_window
        timeout_message = "이미 실행 중인 앱이 응답하지 않습니다."
    else:
        try_claim, focus_first = _posix_try_claim_lock, _posix_focus_first_window
        timeout_message = "앱이 이미 실행 중입니다."
    guard = sys.platform == "win32" and not after_update
    if sys.platform == "win32" and after_update:
        _wait_until(lambda: not _update_in_progress(), FROM_SETUP_WAIT_SECONDS, UPDATE_BUSY_POLL_SECONDS)

    def claim() -> object | None:
        if guard and _update_in_progress():  # (가)
            raise _UpdateBusy
        handle = try_claim()
        if handle is not None and guard and _update_in_progress():  # (다) 확인과 잡기 사이 틈
            _release_single_instance(handle)
            raise _UpdateBusy
        return handle

    def focus() -> bool:
        if guard and _update_in_progress():  # (나) 첫 창 찾기·다시 잡기 전
            raise _UpdateBusy
        return focus_first()

    try:
        handle = claim()
        if handle is not None:
            return True, handle
        outcome, handle = wait_for_first_instance(claim, focus)
    except _UpdateBusy:
        _raise_installer_window()
        return False, None
    if outcome == "claimed":
        return True, handle
    if outcome == "timeout":
        _show_startup_error(timeout_message, None)
    return False, None


# ── 업데이트 적용(켤 때 깔기, ADR-006 결정 3) ────────────────────────────────


def _wait_until(
    condition: Callable[[], bool],
    timeout: float,
    poll: float,
    *,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    deadline = clock() + timeout
    while True:
        if condition():
            return True
        if clock() >= deadline:
            return False
        sleep(poll)


def _apply_pending_update(instance_handle: object) -> tuple[str, object | None]:
    """받아 둔 새 판이 있으면 설치기에 넘긴다. 서버·DB를 열기 전에 한 번 부른다(ADR-006 3-1).

    ``("continue", 핸들)`` — 평소대로 기동한다(핸들이 바뀌었을 수 있다). ``("handed_off", None)`` — 설치기가
    떴다, 0으로 끝낸다. ``("exit", None)`` — 넘기기에 실패했는데 그 사이 다른 실행이 앱을 잡았다, 상자 없이
    0으로 끝낸다. **어떤 실패도 기동 실패 상자를 띄우지 않는다**(3-8).
    """
    from yakdong_rx import opener, update

    if _update_in_progress():
        # 옛 설치기가 아직 살아 있다 — 성공·적용 판정을 모두 다음 기동에 미룬다(ADR-006 3-6 다섯째 항).
        logger.info("업데이트 진행 중 — 이번 기동은 적용 판정을 건너뜀 (step=apply)")
        return "continue", instance_handle
    try:
        update.settle_previous()
        plan = update.pending_apply()
        if plan is None or not update.mark_applying(plan.version):
            return "continue", instance_handle
    except Exception as exc:
        logger.warning("업데이트 판정 실패 (step=apply reason=%s)", type(exc).__name__)
        return "continue", instance_handle

    try:
        handoff = _win_create_mutex(HANDOFF_MUTEX_NAME)
    except Exception as exc:
        logger.warning("업데이트 넘김 준비 실패 (step=apply reason=%s)", type(exc).__name__)
        handoff = None
    if handoff is None:
        # 설치기를 띄우기 전이다 — 실패로 세지 않고 이번 기동은 평소대로 간다.
        try:
            update.cancel_applying()
        except Exception as exc:
            logger.warning("업데이트 적용 기록 지우기 실패 (step=apply reason=%s)", type(exc).__name__)
        return "continue", instance_handle

    handle: object | None = instance_handle
    reason = "setup_mutex_timeout"
    try:
        _release_single_instance(handle)
        handle = None
        opener.start_installer(plan.path, update.installer_args(sys.executable))
        if _wait_until(
            lambda: _win_mutex_exists(SETUP_MUTEX_NAME),
            INSTALLER_APPEAR_TIMEOUT_SECONDS,
            INSTALLER_APPEAR_POLL_SECONDS,
        ):
            logger.info("업데이트 설치기에 넘김 (step=apply target=%s)", plan.version)
            return "handed_off", None
    except Exception as exc:
        reason = type(exc).__name__
    try:
        update.record_spawn_failure(plan.version, reason)
    except Exception as exc:
        logger.warning("업데이트 실패 기록 실패 (step=apply reason=%s)", type(exc).__name__)
    try:
        if handle is None:
            handle = _win_try_claim_mutex()  # 기다리지 않고 한 번만 — 둘째 실행의 대기·상자를 거치지 않는다
    except Exception as exc:
        logger.warning("단일 실행 다시 잡기 실패 (reason=%s)", type(exc).__name__)
        handle = None
    try:
        _win_close_handle(handoff)
    except Exception as exc:
        logger.warning("넘김 뮤텍스 닫기 실패 (reason=%s)", type(exc).__name__)
    if handle is None:
        return "exit", None
    return "continue", handle


def _start_update_checker() -> None:
    """창이 뜬 뒤 업데이트 확인 스레드를 띄운다(ADR-006 1-1). 실패해도 창은 그대로다."""
    try:
        from yakdong_rx import update

        update.start_checker()
    except Exception as exc:
        logger.warning("업데이트 확인 시작 실패 (step=check reason=%s)", type(exc).__name__)


def _check_update_after_failure() -> None:
    """기동 실패 상자를 닫은 뒤 확인 한 번 — 고친 판을 받아 다음 켬에 깐다(ADR-006 3-9)."""
    try:
        from yakdong_rx import update

        update.check_on_failure()
    except Exception as exc:
        logger.warning("업데이트 확인 실패 (step=check reason=%s)", type(exc).__name__)


# ── WebView2(윈도우) ─────────────────────────────────────────────────────────


def _win_webview2_installed() -> bool:
    """WebView2 런타임이 깔려 있는가 — EdgeUpdate 클라이언트 키의 ``pv`` 값으로 본다.

    값이 없거나 비었거나 ``0.0.0.0``이면 없음이다. 설치기 ``[Code]``와 같은 판정이다.
    """
    import winreg

    subkey = rf"Microsoft\EdgeUpdate\Clients\{WEBVIEW2_CLIENT_ID}"
    places = (
        (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\{subkey}"),
        (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\{subkey}"),
        (winreg.HKEY_CURRENT_USER, rf"SOFTWARE\{subkey}"),
    )
    for root, path in places:
        try:
            with winreg.OpenKey(root, path) as key:
                version, _kind = winreg.QueryValueEx(key, "pv")
        except OSError:
            continue
        if isinstance(version, str) and version.strip() and version != "0.0.0.0":
            return True
    return False


_WEBVIEW2_MISSING = "화면 부품(WebView2)이 없습니다. 설치 프로그램을 다시 실행하세요."


def _window_failure_message() -> str:
    """창을 못 만들었을 때의 안내. WebView2를 다시 확인해 갈래를 나눈다(결정 1-2 ③).

    재설치로 고쳐지지 않는 원인(.NET 적재 실패 등)을 재설치로 안내하지 않는다.
    """
    if sys.platform == "win32" and not _win_webview2_installed():
        return _WEBVIEW2_MISSING
    return "창을 만들지 못했습니다."


# ── 창 크기(디자인 사양서 5절) ───────────────────────────────────────────────

WINDOW_SIZE = (1440, 960)
WINDOW_MIN_SIZE = (1280, 800)


def initial_window_size(screen: tuple[int, int] | None) -> tuple[int, int]:
    """첫 창 크기. 화면이 작으면 화면의 90%에 맞추되 최소 크기 아래로 내리지 않는다."""
    if screen is None:
        return WINDOW_SIZE
    return tuple(  # type: ignore[return-value]
        max(minimum, min(size, int(available * 0.9)))
        for size, minimum, available in zip(WINDOW_SIZE, WINDOW_MIN_SIZE, screen)
    )


# ── 창 위치·크기 기억 ────────────────────────────────────────────────────────

Geometry = tuple[int, int, int, int]  # x, y, 너비, 높이
_GEOMETRY_KEYS = ("x", "y", "width", "height")

#: 저장된 자리를 다시 쓰려면 제목줄(창 위쪽 이 높이)이 어느 화면과 가로·세로로 이만큼은 겹쳐야
#: 한다 — 끌어 옮길 손잡이가 화면 안에 남아야 한다는 뜻이다.
_TITLE_BAR_HEIGHT = 40
_MIN_VISIBLE = 20


def read_window_state(path: Path) -> Geometry | None:
    """닫을 때 적어 둔 위치·크기. 없거나 깨졌으면 ``None`` — 기본 자리로 연다."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        values = tuple(data[key] for key in _GEOMETRY_KEYS)
    except (OSError, ValueError, TypeError, KeyError):
        return None
    if not all(type(value) is int for value in values):
        return None
    return values  # type: ignore[return-value]


def read_window_maximized(path: Path) -> bool:
    """닫을 때 최대화돼 있었는지. 칸이 없는 예전 파일·깨진 파일은 ``False``."""
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("maximized") is True
    except (OSError, ValueError, AttributeError):
        return False


def write_window_state(path: Path, geometry: Geometry, maximized: bool = False) -> None:
    """위치·크기(최대화 전 보통 창의 자리)와 최대화 여부를 적는다. 임시 파일에 다 쓴 뒤 바꿔친다 —
    쓰다 끊겨도 반쪽 파일이 남지 않는다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps({**dict(zip(_GEOMETRY_KEYS, geometry)), "maximized": maximized}), encoding="utf-8")
    os.replace(temp, path)


#: 윈도우가 최소화된 창의 위치로 알리는 값((-32000, -32000)). 이보다 작은 좌표는 기록하지 않는다.
_MINIMIZED_POSITION = -30000


def track_move(geometry: dict[str, int | None], x: int, y: int) -> None:
    """창이 옮겨졌다는 알림을 기록한다. 최소화될 때의 알림은 버린다 — 직전의 자리를 지운다."""
    if x <= _MINIMIZED_POSITION or y <= _MINIMIZED_POSITION:
        return
    geometry.update(x=int(x), y=int(y))


def track_resize(geometry: dict[str, int | None], width: int, height: int) -> None:
    """크기 알림을 기록한다. 최소 크기 아래(최소화될 때의 작은 막대)는 버린다."""
    if width < WINDOW_MIN_SIZE[0] or height < WINDOW_MIN_SIZE[1]:
        return
    geometry.update(width=int(width), height=int(height))


def to_logical(bounds: Geometry, dpi: int) -> Geometry:
    """창의 물리 픽셀 자리를 pywebview 알림과 같은 논리 픽셀로. pywebview는 창이 붙은 화면의 DPI로
    나눠 알린다(winforms ``on_move``·``on_resize``). DPI를 못 읽으면(0) 나누지 않는다."""
    scale = dpi / 96 if dpi else 1.0
    return tuple(int(value / scale) for value in bounds)  # type: ignore[return-value]


def track_close(geometry: dict[str, int | None], restore_bounds: Geometry, maximized: bool) -> None:
    """닫는 순간 창에게 물은 값으로 덮는다. 최대화하는 순간의 이동·크기 알림과 최대화·복원 알림은
    알림마다 다른 스레드로 와 순서를 믿을 수 없어, 기록 대신 창이 아는 값을 쓴다."""
    geometry.update(zip(_GEOMETRY_KEYS, restore_bounds))
    geometry["maximized"] = maximized


#: ``WINDOWPLACEMENT.flags`` — 최소화된 창이 되돌아갈 때 최대화로 돌아간다.
_WPF_RESTORETOMAXIMIZED = 0x0002


#: ``NSWindowStyleMaskFullScreen`` — 맥 창이 전체 화면이거나 그리로 드나드는 중이다.
_NS_FULL_SCREEN_MASK = 1 << 14


def _is_full_screen(window) -> bool:
    """맥 창이 전체 화면인가. 윈도우는 닫을 때 창에게 되돌아갈 자리를 물으므로 언제나 ``False``다."""
    if sys.platform != "darwin":
        return False
    return bool(window.native.styleMask() & _NS_FULL_SCREEN_MASK)


def track_window_move(window, geometry: dict[str, int | None], x: int, y: int) -> None:
    """이동 알림을 기록한다. 맥 전체 화면 동안의 알림은 버린다 — 보통 창 자리가 화면 크기로 덮이지 않게."""
    if not _is_full_screen(window):
        track_move(geometry, x, y)


def track_window_resize(window, geometry: dict[str, int | None], width: int, height: int) -> None:
    """크기 알림을 기록한다. 맥 전체 화면 동안의 알림은 버린다(:func:`track_window_move`와 같은 까닭)."""
    if not _is_full_screen(window):
        track_resize(geometry, width, height)


def _close_snapshot(window) -> tuple[Geometry, bool] | None:
    """닫는 순간의 보통 창 자리(논리 픽셀)와 최대화 여부.

    윈도우는 창에게 직접 묻는다. 맥은 묻지 않고 알림 기록을 그대로 쓴다(``None``) — 전체 화면 동안의
    알림은 기록하지 않으므로(:func:`track_window_move`), 전체 화면인 채 닫아도 들어가기 전 자리가 남는다.
    """
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class WINDOWPLACEMENT(ctypes.Structure):
        _fields_ = [
            ("length", wintypes.UINT),
            ("flags", wintypes.UINT),
            ("showCmd", wintypes.UINT),
            ("ptMinPosition", wintypes.POINT),
            ("ptMaxPosition", wintypes.POINT),
            ("rcNormalPosition", wintypes.RECT),
        ]

    form = window.native
    hwnd = form.Handle.ToInt32()
    user32 = ctypes.windll.user32
    iconic, zoomed = bool(user32.IsIconic(hwnd)), bool(user32.IsZoomed(hwnd))
    # 최대화·최소화면 되돌아갈 자리, 보통 상태면 지금 자리. WinForms는 최대화에서 복귀한 뒤에도
    # RestoreBounds에 복귀 자리를 남겨 두어, 그 뒤 손으로 옮긴 자리를 반영하지 않는다.
    bounds = form.RestoreBounds if iconic or zoomed else form.Bounds
    restore = to_logical((bounds.X, bounds.Y, bounds.Width, bounds.Height), user32.GetDpiForWindow(hwnd))
    if iconic:
        # 최소화된 창은 IsZoomed로 알 수 없다 — 되돌아갈 상태를 배치 정보에서 읽는다.
        placement = WINDOWPLACEMENT(length=ctypes.sizeof(WINDOWPLACEMENT))
        user32.GetWindowPlacement(hwnd, ctypes.byref(placement))
        maximized = bool(placement.flags & _WPF_RESTORETOMAXIMIZED)
    else:
        maximized = zoomed
    return restore, maximized


def _save_window_state(geometry: dict[str, int | None]) -> None:
    """창이 닫힌 뒤 자리를 적는다. 한 번도 자리를 알리지 않았으면 적지 않는다. 실패해도 종료는 막지 않는다."""
    from yakdong_rx import config

    values = tuple(geometry[key] for key in _GEOMETRY_KEYS)
    if any(value is None for value in values):
        return
    try:
        write_window_state(config.WINDOW_STATE_PATH, values, bool(geometry["maximized"]))  # type: ignore[arg-type]
    except OSError as exc:
        logger.warning("창 위치 저장 실패 (%s)", type(exc).__name__)


def _overlap(start: int, length: int, other_start: int, other_length: int) -> int:
    return min(start + length, other_start + other_length) - max(start, other_start)


def window_geometry(saved: Geometry | None, screens: list[Geometry]) -> tuple[int | None, int | None, int, int]:
    """이번에 열 창의 자리. ``x``·``y``가 ``None``이면 기본 자리(화면 가운데)다.

    저장된 자리의 제목줄이 지금 붙은 어느 화면에도 걸치지 않으면(모니터를 뗐다, 최소화된 채
    닫혔다) 버리고 기본 자리·기본 크기로 연다. 화면 목록을 못 읽었을 때도 같다.
    """
    default = initial_window_size((screens[0][2], screens[0][3]) if screens else None)
    if saved is None:
        return None, None, *default
    x, y, width, height = saved
    width, height = max(width, WINDOW_MIN_SIZE[0]), max(height, WINDOW_MIN_SIZE[1])
    visible = any(
        _overlap(x, width, sx, sw) >= _MIN_VISIBLE
        and _overlap(y, _TITLE_BAR_HEIGHT, sy, sh) >= _MIN_VISIBLE
        for sx, sy, sw, sh in screens
    )
    if not visible:
        return None, None, *default
    return x, y, width, height


# ── 창 다리 ──────────────────────────────────────────────────────────────────


def is_own_origin(url: str | None, origin: str) -> bool:
    """창의 현재 주소가 자기 서버 출처(``http://127.0.0.1:<포트>``)인가.

    ``scheme://netloc``을 글자 그대로 비교한다 — ``http://127.0.0.1:8600@evil.example/``처럼
    출처를 흉내 낸 주소는 netloc이 달라 떨어진다.
    """
    if not url:
        return False
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}" == origin


class Bridge:
    """창 안 스크립트에 노출되는 다리. **공개 메서드는 넷뿐이다.**

    창·서버 참조를 공개 속성으로 두지 않는다 — 밑줄 속성은 pywebview가 노출하지 않는다.
    """

    def __init__(self, get_token: Callable[[], str], set_dirty: Callable[[bool], None],
                 choose_folder: Callable[[], str], choose_import: Callable[[str], dict]) -> None:
        self._get_token = get_token
        self._set_dirty = set_dirty
        self._choose_folder = choose_folder
        self._choose_import = choose_import

    def get_token(self) -> str:
        return self._get_token()

    def set_dirty(self, dirty: bool) -> None:
        self._set_dirty(bool(dirty))

    def choose_folder(self) -> str:
        return self._choose_folder()

    def choose_import(self, kind: str) -> dict:
        return self._choose_import(kind)


#: 다리 ``choose_import``가 받는 값(ADR-003 3-2, 서식 둘은 ADR-007 2-1). 이 밖의 값이면 아무 창도 열지 않는다.
IMPORT_KINDS = ("sample", "files", "folder", "formula_files", "formula_folder")


def _add_import_paths(kind: str, paths: list[Path]) -> int:
    """고른 경로를 서버의 가져오기 목록에 넣고 넣은 개수를 돌려준다. 샘플은 첫 경로 하나다."""
    from yakdong_rx import importing

    if kind == "sample":
        importing.SESSION.set_sample_path(paths[0])
        return 1
    return importing.SESSION.add_paths(importing.expand_paths(paths), formula=kind.startswith("formula_"))


def make_bridge(token: str, origin: str, current_url: Callable[[], str | None],
                set_confirm_close: Callable[[bool], None],
                pick_folder: Callable[[], str | None] = lambda: None,
                pick_import: Callable[[str], list[str] | None] = lambda kind: None) -> Bridge:
    """다리를 만든다. 토큰과 폴더 고르기는 창이 자기 서버 출처에 있을 때만 내준다(아니면 빈 문자열).

    폴더 고르기는 인자를 받지 않는다 — 화면이 보낸 경로로 창을 열지 않는다. 고른 경로는 칸에
    채워질 뿐이고 저장 때 서버 검증을 지난다.

    가져오기 고르기는 열거값 하나만 받고, 고른 경로를 화면에 돌려주지 않고 가져오기 목록에 넣은 뒤
    개수만 돌려준다(``{"added": n, "error": ""}``). 목록 상한을 넘으면 ``error``에 안내 문장이 실린다.
    """
    from yakdong_rx import importing

    def get_token() -> str:
        return token if is_own_origin(current_url(), origin) else ""

    def choose_folder() -> str:
        if not is_own_origin(current_url(), origin):
            return ""
        return pick_folder() or ""

    def choose_import(kind: str) -> dict:
        try:
            if not is_own_origin(current_url(), origin):
                return {"added": 0, "error": "origin"}
            if kind not in IMPORT_KINDS:
                return {"added": 0, "error": "unknown"}
            chosen = pick_import(kind)
            if not chosen:
                return {"added": 0, "error": ""}
            return {"added": _add_import_paths(kind, [Path(p) for p in chosen]), "error": ""}
        except importing.SourceLimit as exc:
            return {"added": 0, "error": str(exc)}
        except Exception as exc:
            logger.warning("가져오기 다리 실패 (reason=%s)", type(exc).__name__)
            return {"added": 0, "error": "failed"}

    return Bridge(get_token, set_confirm_close, choose_folder, choose_import)


#: 드롭 뒤 화면에 내는 사건. **고정 문자열이다** — 경로·파일 이름을 싣지 않는다(ADR-003 3-2).
IMPORT_SOURCES_EVENT_JS = "window.dispatchEvent(new Event('yakdong:import-sources'))"


def dropped_paths(event: dict) -> list[Path]:
    """pywebview ``drop`` 사건에서 놓은 파일·폴더의 실제 경로(``pywebviewFullPath``)를 꺼낸다."""
    files = (event.get("dataTransfer") or {}).get("files") or []
    return [Path(f["pywebviewFullPath"]) for f in files if isinstance(f, dict) and f.get("pywebviewFullPath")]


def make_drop_handler(origin: str, current_url: Callable[[], str | None],
                      notify: Callable[[], None]) -> Callable[[dict], None]:
    """드롭 처리기. 창이 자기 출처일 때만 놓은 경로를 가져오기 목록에 넣고 화면에 알린다.

    pywebview는 처리기 예외를 traceback째 남기므로 본문 전체를 감싸 종류만 남긴다. 목록 상한을
    넘은 드롭은 아무것도 넣지 않고 알리지도 않는다.
    """

    def on_drop(event: dict) -> None:
        try:
            if not is_own_origin(current_url(), origin):
                return
            paths = dropped_paths(event)
            if not paths:
                return
            _add_import_paths("files", paths)
            notify()
        except Exception as exc:
            logger.warning("가져오기 드롭 실패 (reason=%s)", type(exc).__name__)

    return on_drop


# ── 서버 ─────────────────────────────────────────────────────────────────────


def bind_socket(host: str, port: int | None) -> socket.socket:
    """서버 소켓을 묶는다. 포트가 없으면 운영체제가 고른다(결정 4-2).

    설정한 포트가 이미 쓰이고 있으면 기동 실패다 — 다른 포트로 조용히 옮기지 않는다.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if sys.platform == "win32":
        # 다른 프로세스가 SO_REUSEADDR로 같은 주소에 끼어들지 못하게 한다.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    # 맥·그 밖: 기본값(SO_REUSEADDR 없음)이 이미 듣고 있는 포트를 거절한다.
    try:
        sock.bind((host, port or 0))
    except OSError as exc:
        sock.close()
        raise StartupError("설정한 포트를 쓸 수 없습니다. 다른 프로그램이 쓰고 있는지 확인하세요.") from exc
    return sock


def _start_server(app, sock: socket.socket):
    """4단계 앞. 서버 스레드를 띄우고 ``(server, thread)``를 곧바로 돌려준다.

    기다리기(``_wait_started``)와 나눈 것은, 기다리다 실패해도 호출자가 서버를 멈출 수 있게
    하려는 것이다 — 기동 게이트(마이그레이션 등)가 도는 중에 프로세스를 끝내지 않는다.
    """
    import uvicorn

    server = uvicorn.Server(
        uvicorn.Config(
            app,
            log_config=None,
            access_log=False,
            lifespan="on",
            proxy_headers=False,  # 프록시가 없다 — 같은 PC 프로그램의 X-Forwarded-* 를 믿지 않는다
        )
    )
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [sock]}, name="yakdong-rx-server", daemon=True
    )
    thread.start()
    return server, thread


def _wait_started(app, server, thread: threading.Thread) -> None:
    """4단계. ``started``를 최대 30초 기다린다.

    lifespan의 기동 게이트가 실패하면 스레드가 끝나고 ``started``가 오지 않는다 — 그 사유는
    ``app.state.startup_error``에 있다.
    """
    deadline = time.monotonic() + SERVER_START_TIMEOUT_SECONDS
    while not server.started:
        if not thread.is_alive():
            error = getattr(app.state, "startup_error", None)
            if error is not None:
                raise error
            raise StartupError("서버를 시작하지 못했습니다.")
        if time.monotonic() >= deadline:
            raise StartupError("서버가 제시간에 시작되지 않았습니다.")
        time.sleep(0.05)


def _stop_server(server, thread: threading.Thread) -> None:
    """종료 순서 3~5. 진행 중 요청을 마치고 lifespan 종료(종료 백업)를 지난다."""
    server.should_exit = True
    thread.join(SERVER_JOIN_TIMEOUT_SECONDS)
    if thread.is_alive():
        logger.warning("서버 스레드가 제시간에 끝나지 않음 — 프로세스를 끝낸다")


def _mac_print_webview(webview) -> None:
    """맥 ``window.print()`` — pywebview 6.2.1 cocoa ``BrowserView.print_webview``에서 여백만 0으로 바꾼 것이다.

    pywebview는 여백을 프린터의 인쇄 가능 영역(시험 프린터 위 18·아래 41pt)으로 둔다. WebKit 인쇄 작업은 CSS
    ``@page { margin: 0 }`` 대신 이 여백을 써 쪽 높이가 783pt(276mm)로 줄고, 296mm 지면이 둘째 쪽으로 넘어갔다.
    윈도우(크로미엄)는 ``@page`` 여백 0을 따르므로 같은 0이면 두 운영체제의 종이 자리가 같아진다.
    지면은 가장자리 13mm 안에 아무것도 두지 않으므로 프린터가 못 찍는 테두리에 걸리지 않는다.
    """
    from AppKit import NSFitPagination, NSPrintInfo

    info = NSPrintInfo.sharedPrintInfo().copy()
    info.setHorizontalPagination_(NSFitPagination)
    info.setHorizontallyCentered_(False)
    info.setVerticallyCentered_(False)
    info.setTopMargin_(0.0)
    info.setBottomMargin_(0.0)
    info.setLeftMargin_(0.0)
    info.setRightMargin_(0.0)
    operation = webview._printOperationWithPrintInfo_(info)
    operation.runOperationModalForWindow_delegate_didRunSelector_contextInfo_(webview.window(), None, None, None)


def _use_mac_print_margins() -> None:
    """맥에서 pywebview의 인쇄 함수를 여백 0인 것으로 바꿔 끼운다. 윈도우 인쇄 경로는 건드리지 않는다."""
    if sys.platform != "darwin":
        return
    from webview.platforms.cocoa import BrowserView

    BrowserView.print_webview = staticmethod(_mac_print_webview)


def _on_app_quit(callback: Callable[[], None]) -> object | None:
    """앱 종료 요청으로 프로세스가 끝나기 직전에 ``callback``을 부르게 건다. 돌려준 값은 쥐고 있어야 한다.

    맥의 종료 요청(Cmd+Q·Dock의 종료·로그아웃과 시스템 종료)은 창 닫기와 달리 ``webview.start()``로
    돌아오지 않고 창 라이브러리 안에서 프로세스를 끝낸다 — 걸어 두지 않으면 종료 순서(서버 멈춤·종료
    백업·창 자리 저장)가 통째로 빠진다. 상시 구동에서는 이것이 주된 종료 길이다. 윈도우는 창이 닫히면
    ``webview.start()``가 돌아오므로 걸지 않는다.
    """
    if sys.platform != "darwin":
        return None
    from AppKit import NSApplicationWillTerminateNotification
    from Foundation import NSNotificationCenter

    return NSNotificationCenter.defaultCenter().addObserverForName_object_queue_usingBlock_(
        NSApplicationWillTerminateNotification, None, None, lambda _notification: callback()
    )


def _on_terminate_signal(callback: Callable[[], None]) -> object | None:
    """종료 신호(SIGTERM)가 오면 감시 스레드에서 ``callback``을 한 번 부르게 건다. 돌려준 값은 쥐고 있어야 한다.

    맥의 에이전트 내리기(``launchctl bootout``)와 로그아웃은 앱에 SIGTERM을 보낸다. 기본 처리는
    프로세스를 곧바로 끝내 종료 백업이 빠진다. 파이썬 신호 처리기는 주 스레드에서만 도는데 주 스레드는
    창 실행 루프에 묶여 있어 제때 돌지 않는다 — 그래서 빈 처리기를 걸어 기본 종료를 막고, C 수준에서
    쓰이는 깨우기 소켓을 감시 스레드가 읽는다. 주 스레드에서 불러야 한다. 윈도우는 걸지 않는다.
    """
    if sys.platform != "darwin":
        return None
    reader, writer = socket.socketpair()
    writer.setblocking(False)
    signal.set_wakeup_fd(writer.fileno(), warn_on_full_buffer=False)
    signal.signal(signal.SIGTERM, lambda _signum, _frame: None)

    def watch() -> None:
        while True:
            received = reader.recv(64)
            if not received:
                return
            if signal.SIGTERM in received:
                logger.info("종료 신호 받음")
                callback()
                return

    threading.Thread(target=watch, name="yakdong-rx-sigterm", daemon=True).start()
    return reader, writer


# ── 진입점 ───────────────────────────────────────────────────────────────────


def main(extensions: Sequence[object] = ()) -> int:
    """창 앱을 띄운다. ``extensions``는 비공개 진입점이 건네는 확장 목록이다(ADR-004 1-1).

    윈도우 설치본은 인자 없이 부른다 — 공개 설치본에는 확장을 찾는 자리가 아예 없다.
    """
    try:
        # 설치기가 끝에 띄운 실행만 표지를 단다(ADR-006 3-6). 맥은 명령행을 보지 않는다.
        from_setup = sys.platform == "win32" and FROM_SETUP_ARG in sys.argv[1:]
        proceed, instance_handle = _claim_single_instance(after_update=from_setup)  # 핸들은 프로세스가 끝날 때까지 쥔다
    except Exception as exc:
        # 둘째 실행의 정상 종료와 달리 뮤텍스 API·잠금 파일 자체의 실패다 — 조용히 끝내지 않는다.
        # 맥 분기는 여기서 자료 폴더를 정하므로(``config``) 그 예외도 이 자리에서 보인다.
        _show_startup_error(startup_error_message(exc), None)
        return shown_failure_exit_code()
    if not proceed:
        return 0

    log_dir: Path | None = None
    server = thread = None
    try:
        from yakdong_rx import __version__, config, logsetup

        file_log_dir = config.LOG_DIR if config.FROZEN else None
        logsetup.configure(file_log_dir)
        log_dir = file_log_dir
        logger.info("기동 (version=%s)", __version__)

        # 받아 둔 새 판은 서버·DB를 열기 전에 깐다(ADR-006 3-1). 넘겼으면 이 실행은 여기서 끝난다.
        outcome, instance_handle = _apply_pending_update(instance_handle)
        if outcome != "continue":
            return 0

        import webview

        from yakdong_rx.app import create_app

        _use_mac_print_margins()

        app = create_app(extensions=extensions)

        if sys.platform == "win32" and not _win_webview2_installed():
            raise StartupError(_WEBVIEW2_MISSING)

        token = secrets.token_urlsafe(32)
        app.state.api_token = token
        sock = bind_socket(config.HOST, config.port())
        port = sock.getsockname()[1]
        origin = f"http://{config.HOST}:{port}"

        server, thread = _start_server(app, sock)
        _wait_started(app, server, thread)

        window = None

        def set_confirm_close(dirty: bool) -> None:
            # 닫는 순간 pywebview가 이 속성을 읽어 확인 상자를 띄운다. closing 처리기에서 상자를
            # 직접 띄우면 맥에서 교착된다(주 스레드에서 주 스레드 작업을 기다림).
            window.confirm_close = dirty

        def pick_folder() -> str | None:
            # 취소하면 None, 고르면 경로 하나가 든 목록(윈도우)이나 튜플(맥)이 온다.
            chosen = window.create_file_dialog(webview.FileDialog.FOLDER)
            return chosen[0] if chosen else None

        def pick_import(kind: str) -> list[str] | None:
            if kind in ("folder", "formula_folder"):
                chosen = window.create_file_dialog(webview.FileDialog.FOLDER)
            else:
                chosen = window.create_file_dialog(
                    webview.FileDialog.OPEN,
                    allow_multiple=kind in ("files", "formula_files"),
                    file_types=("엑셀 파일 (*.xlsx)",),
                )
            return list(chosen) if chosen else None

        def current_url() -> str | None:
            return window.get_current_url()

        bridge = make_bridge(token, origin, current_url, set_confirm_close, pick_folder, pick_import)
        on_drop = make_drop_handler(origin, current_url, lambda: window.evaluate_js(IMPORT_SOURCES_EVENT_JS))
        try:
            screens = [(s.x, s.y, s.width, s.height) for s in webview.screens]
        except Exception:
            screens = []
        x, y, width, height = window_geometry(read_window_state(config.WINDOW_STATE_PATH), screens)
        maximized = read_window_maximized(config.WINDOW_STATE_PATH)
        # 닫을 때 적을 자리. 옮기거나 크기를 바꿀 때마다 pywebview가 알려 준다.
        geometry = {"x": x, "y": y, "width": width, "height": height, "maximized": maximized}
        window = webview.create_window(
            APP_TITLE,
            url=f"{origin}/",
            js_api=bridge,
            x=x,
            y=y,
            width=width,
            height=height,
            maximized=maximized,
            min_size=WINDOW_MIN_SIZE,
            localization={
                "global.quitConfirmation": CLOSE_CONFIRM_MESSAGE,
                "global.quit": "확인",
                "global.ok": "확인",
                "global.cancel": "취소",
            },
        )

        renderer_rejected = threading.Event()

        def on_initialized(renderer: str):
            # gui='edgechromium'을 줘도 pywebview 6.2.1은 WebView2를 못 찾으면 MSHTML(IE11)로
            # 떨어진다. 그 창은 만들지 않는다.
            if sys.platform == "win32" and renderer != "edgechromium":
                renderer_rejected.set()
                return False
            return True

        window.events.initialized += on_initialized

        def on_loaded() -> None:
            # 쪽을 새로 읽을 때마다 pywebview가 DOM 처리기를 비우므로 그때마다 다시 단다.
            from webview.dom import DOMEventHandler

            try:
                window.dom.document.events.drop += DOMEventHandler(on_drop, prevent_default=True, stop_propagation=True)
            except Exception as exc:
                logger.warning("가져오기 드롭 처리기 등록 실패 (reason=%s)", type(exc).__name__)

        window.events.loaded += on_loaded

        def on_moved(x: int, y: int) -> None:
            track_window_move(window, geometry, x, y)

        def on_resized(width: int, height: int) -> None:
            track_window_resize(window, geometry, width, height)

        def on_maximized() -> None:
            geometry["maximized"] = True

        def on_restored() -> None:
            geometry["maximized"] = False

        def on_closing() -> None:
            # closing은 pywebview가 창 스레드에서 바로 부른다 — 창이 아직 살아 있을 때 묻는다.
            # 확인 상자에서 취소하면 다음 닫기 때 다시 덮는다. 값을 돌려주면 닫기가 막히니 돌려주지 않는다.
            snapshot = _close_snapshot(window)
            if snapshot is not None:
                track_close(geometry, *snapshot)

        window.events.moved += on_moved
        window.events.resized += on_resized
        window.events.maximized += on_maximized
        window.events.restored += on_restored
        window.events.closing += on_closing
        window.events.shown += _start_update_checker
    except Exception as exc:
        logger.error("기동 실패", exc_info=True)
        if server is not None:
            _stop_server(server, thread)
        _show_startup_error(startup_error_message(exc), log_dir)
        _check_update_after_failure()
        return shown_failure_exit_code()

    finished = threading.Event()
    finish_lock = threading.Lock()

    def finish() -> None:
        # 종료 순서(결정 7-4). 한 번만 돈다 — 맥의 종료 요청 알림·종료 신호·창 닫기 뒤, 세 길에서 부른다.
        # 잠금은 늦게 온 길이 앞선 길의 종료 순서가 끝날 때까지 기다리게 한다 — 먼저 돌아와 프로세스를 끝내지 않게.
        with finish_lock:
            if finished.is_set():
                return
            finished.set()
            try:
                _mark_window_closed(instance_handle)
            except OSError as exc:
                # 표시가 실패해도 종료 순서는 끝까지 지난다 — 닫자마자 다시 누른 실행이 이어받지 못할 뿐이다.
                logger.warning("창 닫힘 표시 실패 (%s)", type(exc).__name__)
            _stop_server(server, thread)
            _save_window_state(geometry)
            logger.info("종료")

    _quit_observer = _on_app_quit(finish)  # 프로세스가 끝날 때까지 쥔다

    def finish_on_signal() -> None:
        try:
            finish()
        finally:
            window.destroy()  # 창 실행 루프를 끝내 webview.start()가 돌아오게 한다

    _term_watch = _on_terminate_signal(finish_on_signal)  # 프로세스가 끝날 때까지 쥔다
    exit_code = 0
    try:
        webview.start(
            gui="edgechromium" if sys.platform == "win32" else None,
            debug=False,
            private_mode=True,
            storage_path=str(config.APP_DIR / "webview"),
        )
    except Exception as exc:
        exit_code = 1
        logger.error("창 실행 실패", exc_info=True)
        if not window.events.shown.is_set():
            _show_startup_error(_window_failure_message(), log_dir)
            exit_code = shown_failure_exit_code()
    finally:
        finish()

    if renderer_rejected.is_set():
        _show_startup_error(_window_failure_message(), log_dir)
        exit_code = shown_failure_exit_code()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
