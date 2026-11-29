"""006-N14 러너 갱신 여정 — 시험 채널 설치본이 시험 게시 자리에서 새 판을 받아 다음 기동에 바뀌는지 본다(ADR-006 12-7).

    python -I tools/update_journey/journey.py --old <옛 판 설치기> --old-version <판> --low-version <판> \
        --target-version <판> --repo <소유자/시험 저장소> --out <폴더>
    python -I tools/update_journey/journey.py --channel stable --old <옛 판 설치기> --old-version <판> \
        --target-version <판> --repo <소유자/공개 저장소> --out <폴더>

본 채널(`--channel stable`, 011-N23)은 정방향 한 줄만 본다 — 옛 판 설치 → 새 판 받기 → 다음 기동 교체. 공개 저장소의
최신 표시를 바꾸는 장면(판 내림·변조·적용 중 더블클릭·⑨·공백 경로)은 건너뛰고, gh는 읽기만 하며 토큰을 받지 않는다.
옛 판 설치기 곁의 판 정보·서명(공개 릴리스 자산)을 `k1`·크기·SHA-256으로 먼저 대 본다.

GitHub 윈도우 빌드 기계에서만 돈다(설치본을 깔고 앱·설치기를 강제로 끝내고, 시험 저장소의 최신 릴리스 표시를 바꾼다).
환자 등록을 하지 않는다. 시험 저장소의 낮은 판·대상 판 릴리스는 원장님이 서명해 공개해 둔 것이다(006-N13).
시험 저장소 토큰은 환경 변수 `TEST_REPO_TOKEN`으로만 받는다(최신 표시 바꾸기에만 쓴다).

결과는 표준 출력의 RESULT 줄(아스키 JSON)과 <폴더>/results.json, 설치 기록(*.inno.log), 캡처로 남는다.
판정 칸(`pass`)이 거짓인 장면이 하나라도 있으면 종료 코드 1이다. ⑨와 그 추가 측정(08b·09e~09g·11)은 재기만 하고
판정하지 않는다. ③(더블클릭 없음)과 ⑧(적용 중 더블클릭)은 따로 돈다 — ⑧은 옛 판을 다시 깔고 대상 판을 다시 받아 둔 뒤 잰다.
"""
from __future__ import annotations

import argparse
import base64
import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import winreg
from ctypes import wintypes as wt
from pathlib import Path

# 러너 표준 출력은 cp1252다(python -I는 PYTHONIOENCODING을 무시한다).
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

APP_EXE = "yakdong-rx.exe"
SETUP_PREFIX = "yakdong-rx-setup-"
APP_MUTEX = "yakdong-rx-single-instance"
SETUP_MUTEX = "yakdong-rx-setup-running"
HANDOFF_MUTEX = "yakdong-rx-update-handoff"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{978E2E98-F4C4-4ADE-9529-726EE0AB9534}_is1"
INFO_NAME = "yakdong-rx-update.json"
SIG_NAME = INFO_NAME + ".sig"
#: 시험 채널 공개 열쇠 `t1`(src/yakdong_rx/update.py TRUSTED_KEYS["test"]와 같아야 한다 — 시험이 견준다).
#: 러너의 `python -I`에는 cryptography가 없어 아래 순수 파이썬 검증(RFC 8032)으로 대 본다.
TEST_KEY_T1 = "5LAnRnjKmR8INTOxEN2x+i7u2XgxuvJEUsr3gtTpHQY="
#: 본 채널 공개 열쇠 `k1`(src/yakdong_rx/update.py TRUSTED_KEYS["stable"]와 같아야 한다 — 시험이 견준다).
STABLE_KEY_K1 = "qLtrvRXMlMWxH/RKB1iHngmxq3pY/dCmnP5SPFUn4rA="
#: 이번 여정의 채널. main이 정한다. stable이면 gh 쓰기와 최신 표시 바꾸기를 막는다.
_CHANNEL = "test"
#: 본 채널에서 허용하는 gh 하위 명령 — 공개 릴리스를 읽기만 한다.
_READ_ONLY_GH = {("release", "view"), ("release", "download")}
SILENT_INSTALL = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"]
DETACHED = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP — 앱 opener와 같다
SPACED_APP_DIR = Path(r"C:\yrx journey\app dir")
SPACED_LOG = Path(r"C:\yrx journey\local data\install.log")

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)


# ── 보조 실행 꼴(자식으로 다시 불린다) ───────────────────────────────────────────────

def _hold_mutex(name: str, seconds: float) -> None:
    """이름 붙은 뮤텍스를 잡고 있는다 — 앱이 떠 있는 꼴."""
    kernel32.CreateMutexW.restype = wt.HANDLE
    handle = kernel32.CreateMutexW(None, True, name)
    print("held" if handle else f"failed {ctypes.get_last_error()}", flush=True)
    time.sleep(seconds)


def _hold_file(path: str, seconds: float) -> None:
    """파일을 공유 없이 열어 쥐고 있는다 — 다른 프로세스가 설치 폴더 파일을 쥔 꼴(종료 코드 5 갈래)."""
    kernel32.CreateFileW.restype = wt.HANDLE
    kernel32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
    handle = kernel32.CreateFileW(path, 0x80000000, 0, None, 3, 0, None)
    if not handle or handle == wt.HANDLE(-1).value:
        print(f"failed {ctypes.get_last_error()}", flush=True)
        return
    print("held", flush=True)
    time.sleep(seconds)


def helper(*args: str) -> subprocess.Popen:
    proc = subprocess.Popen([sys.executable, "-I", __file__, *args], stdout=subprocess.PIPE, text=True)
    line = proc.stdout.readline().strip() if proc.stdout else ""
    if line != "held":
        raise RuntimeError(f"helper {args[0]} did not hold: {line}")
    return proc


# ── 프로세스·창·뮤텍스 ──────────────────────────────────────────────────────────

class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", wt.LONG), ("dwFlags", wt.DWORD),
                ("szExeFile", wt.WCHAR * 260)]


kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
kernel32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
kernel32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.OpenMutexW.restype = wt.HANDLE
kernel32.OpenMutexW.argtypes = [wt.DWORD, wt.BOOL, wt.LPCWSTR]
WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
user32.EnumChildWindows.argtypes = [wt.HWND, WNDENUMPROC, wt.LPARAM]


def processes() -> list[tuple[int, str]]:
    snap = kernel32.CreateToolhelp32Snapshot(0x00000002, 0)
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
    out = []
    try:
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            out.append((entry.th32ProcessID, entry.szExeFile))
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    return out


def app_pids() -> list[int]:
    return [pid for pid, name in processes() if name.lower() == APP_EXE]


def setup_pids() -> list[int]:
    return [pid for pid, name in processes() if name.lower().startswith(SETUP_PREFIX)]


def mutex(name: str) -> bool:
    handle = kernel32.OpenMutexW(0x00100000, False, name)
    if handle:
        kernel32.CloseHandle(handle)
        return True
    return False


def _text(hwnd: int, getter) -> str:
    buf = ctypes.create_unicode_buffer(512)
    getter(hwnd, buf, 511)
    return buf.value


def visible_windows() -> list[dict]:
    found: list[dict] = []

    def each(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            found.append({"hwnd": hwnd, "pid": pid.value, "class": _text(hwnd, user32.GetClassNameW),
                          "title": _text(hwnd, user32.GetWindowTextW)})
        return True

    user32.EnumWindows(WNDENUMPROC(each), 0)
    return found


def child_texts(hwnd: int) -> list[str]:
    texts: list[str] = []

    def each(child, _):
        buf = ctypes.create_unicode_buffer(600)
        done = ctypes.c_size_t()
        user32.SendMessageTimeoutW(child, 0x000D, 599, buf, 0x0002, 300, ctypes.byref(done))
        if buf.value.strip():
            texts.append(f"{_text(child, user32.GetClassNameW)}: {buf.value.strip()[:200]}")
        return len(texts) < 12

    user32.EnumChildWindows(hwnd, WNDENUMPROC(each), 0)
    return texts


def child_buttons(hwnd: int) -> list[tuple[int, str]]:
    """창 안의 단추(클래스 이름에 Button이 든 것)와 그 글자."""
    found: list[tuple[int, str]] = []

    def each(child, _):
        if "button" in _text(child, user32.GetClassNameW).lower():
            buf = ctypes.create_unicode_buffer(200)
            done = ctypes.c_size_t()
            user32.SendMessageTimeoutW(child, 0x000D, 199, buf, 0x0002, 300, ctypes.byref(done))
            found.append((child, buf.value.strip()))
        return True

    user32.EnumChildWindows(hwnd, WNDENUMPROC(each), 0)
    return found


def click(hwnd: int) -> None:
    """단추를 누른다(BM_CLICK). 보내고 기다리지 않는다."""
    user32.PostMessageW(hwnd, 0x00F5, 0, 0)


def setup_windows() -> list[dict]:
    """설치기 프로세스(받은 .exe·임시 .tmp)의 보이는 최상위 창."""
    names = {pid: name for pid, name in processes()}
    return [w for w in visible_windows() if names.get(w["pid"], "").lower().startswith(SETUP_PREFIX)]


def foreground() -> dict:
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return {}
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    names = {p: name for p, name in processes()}
    return {"proc": names.get(pid.value, "?"), "class": _text(hwnd, user32.GetClassNameW),
            "title": _text(hwnd, user32.GetWindowTextW)}


def app_cmdlines() -> list[str]:
    """떠 있는 앱 프로세스의 명령행 — 설치기가 --from-setup을 붙였는지 본다(12-7 ⑨, 개정 회차 1)."""
    done = subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                           f"Get-CimInstance Win32_Process -Filter \"Name='{APP_EXE}'\" | "
                           "ForEach-Object { $_.CommandLine }"], capture_output=True, text=True, timeout=60)
    return [line.strip()[:300] for line in done.stdout.splitlines() if line.strip()]


#: 질문 창으로 보는 단추 글자. 진행 페이지("설치 중")의 "취소"는 질문이 아니다(006-N16 계획 변경 제안 2).
_QUESTION_BUTTONS = ("예(&Y)", "아니요(&N)", "&Yes", "&No", "확인", "OK", "취소")


def is_question(window: dict) -> bool:
    texts = [t.split(": ", 1)[-1] for t in window["texts"]]
    progress = window["class"] == "TWizardForm" and any("설치 중" in t for t in texts)
    words = [w for w in _QUESTION_BUTTONS if not (progress and w == "취소")]
    return any(t in words for t in texts)


class Run:
    """띄운 앱 실행 하나 — 종료 코드와 종료 시각을 끝까지 잰다(③·⑧을 따로 가른다)."""

    def __init__(self, t0: float, exe: Path | None = None) -> None:
        self.t0 = t0
        self.started = time.monotonic()
        self.error: str | None = None
        self.ended: float | None = None
        try:
            self.proc: subprocess.Popen | None = launch(exe)
        except OSError as exc:  # 설치기가 실행 파일을 바꾸는 순간이면 뜨지 못할 수 있다 — 그것도 잰다
            self.proc, self.error, self.ended = None, repr(exc)[:200], self.started
            return
        # 종료 시각은 따로 기다리는 실이 잰다 — 부르는 쪽 고리의 창 조사 시간이 섞이지 않게(1초 판정, 12-7 ⑧)
        threading.Thread(target=self._watch_exit, daemon=True).start()

    def _watch_exit(self) -> None:
        self.proc.wait()
        self.ended = time.monotonic()

    def wait(self, limit: float) -> None:
        deadline = time.monotonic() + limit
        while self.ended is None and time.monotonic() < deadline:
            time.sleep(0.05)

    def report(self) -> dict:
        return {"launched_at_s": round(self.started - self.t0, 2),
                "exit_code": self.proc.poll() if self.proc else None, "error": self.error,
                "ended_at_s": round(self.ended - self.t0, 2) if self.ended else None,
                "seconds": round(self.ended - self.started, 2) if self.ended else None}


class Watch:
    """시작 뒤 새로 보인 최상위 창과 설치기 프로세스 수를 모은다."""

    def __init__(self) -> None:
        self.t0 = time.monotonic()
        self.base = {w["hwnd"] for w in visible_windows()}
        self.seen: dict[int, dict] = {}
        self.max_setups = 0

    def poll(self) -> None:
        names = {pid: name for pid, name in processes()}
        # 설치기 하나는 받은 .exe(띄우는 쪽)와 임시 폴더의 .tmp(실제 설치) 두 프로세스다 — .exe 수로 센다.
        launchers = sum(n.lower().startswith(SETUP_PREFIX) and n.lower().endswith(".exe") for n in names.values())
        self.max_setups = max(self.max_setups, launchers)
        for w in visible_windows():
            if w["hwnd"] in self.base or w["hwnd"] in self.seen:
                continue
            self.seen[w["hwnd"]] = {"t": round(time.monotonic() - self.t0, 1), "proc": names.get(w["pid"], "?"),
                                    "class": w["class"], "title": w["title"], "texts": child_texts(w["hwnd"])}

    def report(self) -> dict:
        setup = [w for w in self.seen.values() if w["proc"].lower().startswith(SETUP_PREFIX)]
        other = sorted({f'{w["proc"]}|{w["class"]}|{w["title"]}' for w in self.seen.values()
                        if not w["proc"].lower().startswith(SETUP_PREFIX)})
        return {"setup_windows": setup, "other_new_windows": other[:15], "max_setup_processes": self.max_setups}


# ── 상태 읽기 ──────────────────────────────────────────────────────────────────

OUT = Path(".")
DATA = Path(os.environ.get("LOCALAPPDATA", ".")) / "yakdong-rx"
UPDATE = DATA / "update"
STATE = UPDATE / "state.json"
SETTINGS = DATA / "settings.json"
SCREEN_PS1 = Path(__file__).resolve().parents[2] / "frontend" / "installed" / "support" / "screen.ps1"
_shots = 0


def screenshot(label: str) -> None:
    global _shots
    if _shots >= 25:
        return
    _shots += 1
    subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCREEN_PS1),
                    "-OutFile", str(OUT / f"{_shots:02d}-{label}.png")], capture_output=True, timeout=60)


def reg() -> tuple[str | None, str | None]:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
            return winreg.QueryValueEx(key, "DisplayVersion")[0], winreg.QueryValueEx(key, "InstallLocation")[0]
    except OSError:
        return None, None


def installed_exe() -> Path:
    return Path(reg()[1] or ".") / APP_EXE


def app_log() -> str:
    try:
        return (DATA / "logs" / "app.log").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def logged_version() -> str | None:
    found = re.findall(r"version=([0-9][0-9A-Za-z.\-+]*)", app_log())
    return found[-1] if found else None


def read_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def state_summary() -> dict:
    data = read_state()
    return {"pending": (data.get("pending") or {}).get("version"), "applying": data.get("applying"),
            "failures": data.get("failures", {}), "last_check": "last_check" in data,
            "update_files": sorted(p.name for p in UPDATE.iterdir()) if UPDATE.is_dir() else []}


def clear_last_check() -> None:
    """다음 기동의 확인을 앞당긴다 — 앱의 시험 전용 길 없이 상태 파일 칸 하나만 지운다(12-7 ②)."""
    data = read_state()
    if data.pop("last_check", None) is not None:
        STATE.write_text(json.dumps(data, ensure_ascii=False, indent="  "), encoding="utf-8")


def set_auto_update(on: bool) -> None:
    data = json.loads(SETTINGS.read_text(encoding="utf-8")) if SETTINGS.exists() else {}
    if on:
        data.pop("auto_update", None)
    else:
        data["auto_update"] = False
    SETTINGS.write_text(json.dumps(data), encoding="utf-8")


#: 앱이 정상 동작에서도 바꾸는 자리 — 업데이트 상태·로그·화면 부품 프로필·종료 백업·창 위치.
_VOLATILE = ("update", "logs", "webview", "backups", "window.json")


def data_tree() -> dict[str, tuple[int, int]]:
    """자료 폴더 중 앱이 늘 바꾸는 자리 밖의 파일 목록(크기·수정 시각). DB 곁 파일(-wal·-shm)은 뺀다."""
    out: dict[str, tuple[int, int]] = {}
    for path in sorted(DATA.rglob("*")):
        rel = path.relative_to(DATA).as_posix()
        if not path.is_file() or rel.split("/")[0] in _VOLATILE or rel.endswith(("-wal", "-shm")):
            continue
        stat = path.stat()
        out[rel] = (stat.st_size, int(stat.st_mtime))
    return out


def inno_log(path: Path) -> dict:
    try:
        lines = path.read_bytes().decode("utf-8-sig", errors="replace").splitlines()
    except OSError:
        return {"log": "missing"}
    keep = [line[:240] for line in lines if re.search(r"(?i)YRX|mutex|exit code|abort|error|fail|silent|deinit", line)]
    first_dest = next((line[:23] for line in lines if "Dest filename:" in line), None)
    return {"log_lines": len(lines), "yrx": [line[:240] for line in lines if "YRX" in line],
            "key_lines": keep[:40], "first_dest_at": first_dest}


def check_lines(offset: int) -> list[str]:
    return [line[:220] for line in app_log()[offset:].splitlines() if "step=check" in line]


# ── 앱·설치기 다루기 ────────────────────────────────────────────────────────────

def launch(exe: Path | None = None, env: dict | None = None) -> subprocess.Popen:
    return subprocess.Popen([str(exe or installed_exe())], creationflags=DETACHED, close_fds=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            env=env)


def wait_ready(timeout: float = 150.0, watch: Watch | None = None) -> dict:
    """앱 창이 보이고 앱 뮤텍스가 잡힐 때까지."""
    watch = watch or Watch()
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        watch.poll()
        pids = set(app_pids())
        if mutex(APP_MUTEX) and any(w["pid"] in pids and w["title"] for w in visible_windows()):
            time.sleep(3)  # 기동 줄이 기록에 실릴 틈
            return {"ready": True, "seconds": round(time.monotonic() - t0, 1), "logged_version": logged_version()}
        time.sleep(0.25)
    screenshot("not-ready")
    return {"ready": False, "seconds": round(time.monotonic() - t0, 1), **watch.report()}


def close_app(limit: float = 60.0) -> dict:
    if not app_pids():
        return {"was_running": False}
    t0 = time.monotonic()
    subprocess.run(["taskkill", "/IM", APP_EXE], capture_output=True)
    while app_pids() and time.monotonic() - t0 < limit:
        time.sleep(0.1)
    forced = bool(app_pids())
    if forced:
        subprocess.run(["taskkill", "/F", "/T", "/IM", APP_EXE], capture_output=True)
        time.sleep(2)
    return {"was_running": True, "seconds": round(time.monotonic() - t0, 1), "forced": forced}


def kill_all() -> None:
    for pid in setup_pids():
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
    if app_pids():
        subprocess.run(["taskkill", "/F", "/T", "/IM", APP_EXE], capture_output=True)
    time.sleep(2)


def wait_check(offset: int, timeout: float) -> list[str]:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        lines = check_lines(offset)
        if lines:
            return lines
        time.sleep(1)
    return []


def apply_args(exe: Path, log: Path) -> list[str]:
    """앱이 넘기는 인자와 같은 꼴(update.installer_args, 결정 4-3). 목록으로 넘겨 Popen이 따옴표를 붙인다."""
    return ["/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/NOCLOSEAPPLICATIONS", "/NORESTARTAPPLICATIONS",
            f"/LOG={log}", "/YRXAPPLY=1", f"/YRXEXE={exe}"]


def run_apply_setup(label: str, setup: Path, exe: Path, log: Path, timeout: float = 150.0,
                    during=None, after_end=None) -> dict:
    """적용 모드 설치기를 앱처럼 띄우고 끝날 때까지 잰다. 설치기 뮤텍스가 언제 보이는지, 앱이 다시 뜨는지 본다.

    ``during(t0, setup_mutex_at)``은 설치기가 도는 동안 매 고리에서, ``after_end()``는 설치기가 끝난 직후
    (다시 뜬 앱을 기다리기 전) 한 번 불린다.
    """
    watch = Watch()
    apps_before = set(app_pids())
    t0 = time.monotonic()
    proc = subprocess.Popen([str(setup), *apply_args(exe, log)], creationflags=DETACHED, close_fds=True)
    setup_mutex_at = relaunched_at = None
    while proc.poll() is None and time.monotonic() - t0 < timeout:
        watch.poll()
        if setup_mutex_at is None and mutex(SETUP_MUTEX):
            setup_mutex_at = round(time.monotonic() - t0, 2)
        if during:
            during(t0, setup_mutex_at)
        time.sleep(0.05)
    timed_out = proc.poll() is None
    if timed_out:
        screenshot(label + "-timeout")
        kill_all()
    seconds = round(time.monotonic() - t0, 1)
    if after_end:
        after_end()
    t1 = time.monotonic()
    while time.monotonic() - t1 < 15 and relaunched_at is None:
        if set(app_pids()) - apps_before:
            relaunched_at = round(time.monotonic() - t0, 1)
        time.sleep(0.25)
    watch.poll()
    return {"scenario": label, "exit_code": proc.poll(), "seconds": seconds, "timed_out": timed_out,
            "setup_mutex_seen_at_s": setup_mutex_at, "app_relaunched_at_s": relaunched_at,
            "relaunched_cmdlines": app_cmdlines() if relaunched_at is not None else [],
            "reg_version": reg()[0], **watch.report(), **inno_log(log)}


# ── 시험 저장소 ────────────────────────────────────────────────────────────────

#: 시험 저장소 토큰. main이 환경에서 꺼내 지운다 — 앱·설치기·보조 프로세스가 물려받지 않게.
_TOKEN = ""


def refuse_write(channel: str, args: tuple) -> None:
    """본 채널이면 읽기(release view·download) 밖의 gh 호출을 거절한다 — 실사용자가 보는 릴리스를 건드리지 않는다."""
    if channel != "test" and tuple(args[:2]) not in _READ_ONLY_GH:
        raise RuntimeError(f"gh {' '.join(args[:2])} is not allowed on the {channel} channel (read only)")


def gh(*args: str) -> str:
    refuse_write(_CHANNEL, args)
    env = dict(os.environ, GH_TOKEN=_TOKEN)
    done = subprocess.run(["gh", *args], capture_output=True, text=True, env=env, timeout=120)
    if done.returncode != 0:
        raise RuntimeError(f"gh {args[0]} {args[1] if len(args) > 1 else ''} failed: {done.stderr.strip()[:300]}")
    return done.stdout


# ── Ed25519 검증(RFC 8032 6절 참조 구현, 검증만) ───────────────────────────────────

_ED_P = 2**255 - 19
_ED_Q = 2**252 + 27742317777372353535851937790883648493
_ED_D = -121665 * pow(121666, _ED_P - 2, _ED_P) % _ED_P
_ED_SQRT_M1 = pow(2, (_ED_P - 1) // 4, _ED_P)


def _ed_add(a: tuple, b: tuple) -> tuple:
    p = _ED_P
    x = (a[1] - a[0]) * (b[1] - b[0]) % p
    y = (a[1] + a[0]) * (b[1] + b[0]) % p
    c = 2 * a[3] * b[3] * _ED_D % p
    d = 2 * a[2] * b[2] % p
    e, f, g, h = y - x, d - c, d + c, y + x
    return e * f, g * h, f * g, e * h


def _ed_mul(s: int, point: tuple) -> tuple:
    acc = (0, 1, 1, 0)
    while s > 0:
        if s & 1:
            acc = _ed_add(acc, point)
        point = _ed_add(point, point)
        s >>= 1
    return acc


def _ed_equal(a: tuple, b: tuple) -> bool:
    p = _ED_P
    return (a[0] * b[2] - b[0] * a[2]) % p == 0 and (a[1] * b[2] - b[1] * a[2]) % p == 0


def _ed_recover_x(y: int, sign: int) -> int | None:
    p = _ED_P
    if y >= p:
        return None
    x2 = (y * y - 1) * pow(_ED_D * y * y + 1, p - 2, p) % p
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (p + 3) // 8, p)
    if (x * x - x2) % p != 0:
        x = x * _ED_SQRT_M1 % p
    if (x * x - x2) % p != 0:
        return None
    if (x & 1) != sign:
        x = p - x
    return x


def _ed_decompress(raw: bytes) -> tuple | None:
    if len(raw) != 32:
        return None
    y = int.from_bytes(raw, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _ed_recover_x(y, sign)
    return None if x is None else (x, y, 1, x * y % _ED_P)


def ed25519_ok(public: bytes, message: bytes, signature: bytes) -> bool:
    if len(public) != 32 or len(signature) != 64:
        return False
    a = _ed_decompress(public)
    r = _ed_decompress(signature[:32])
    s = int.from_bytes(signature[32:], "little")
    if a is None or r is None or s >= _ED_Q:
        return False
    gy = 4 * pow(5, _ED_P - 2, _ED_P) % _ED_P
    gx = _ed_recover_x(gy, 0)
    base = (gx, gy, 1, gx * gy % _ED_P)
    h = int.from_bytes(hashlib.sha512(signature[:32] + public + message).digest(), "little") % _ED_Q
    return _ed_equal(_ed_mul(s, base), _ed_add(r, _ed_mul(h, a)))


def channel_key() -> str:
    return STABLE_KEY_K1 if _CHANNEL == "stable" else TEST_KEY_T1


def pair_ok(info: bytes, sig: bytes) -> bool:
    """판 정보와 서명이 이번 채널 열쇠(`t1`·`k1`)로 맞는 한 쌍인가(앱의 _verify_signature와 같은 읽기)."""
    try:
        signature = base64.b64decode(sig.strip(), validate=True)
    except ValueError:
        return False
    return ed25519_ok(base64.b64decode(channel_key()), info, signature)


def check_old_release(info: bytes, sig: bytes, installer: Path, version: str) -> list[str]:
    """옛 판 릴리스 자산이 이번 채널 열쇠로 서명된 그 판이고 설치기가 판 정보의 크기·해시와 같은가. 어긋난 칸 이름들."""
    try:
        data = json.loads(info)
    except ValueError:
        return ["info"]
    if not isinstance(data, dict):
        return ["info"]
    problems = []
    if not pair_ok(info, sig):
        problems.append("signature")
    if data.get("product") != "yakdong-rx" or data.get("key_id") != ("k1" if _CHANNEL == "stable" else "t1"):
        problems.append("key_id")
    if data.get("channel") != _CHANNEL:
        problems.append("channel")
    if data.get("version") != version:
        problems.append("version")
    if data.get("file") != installer.name:
        problems.append("file")
    if data.get("size") != installer.stat().st_size:
        problems.append("size")
    digest = hashlib.sha256()
    with open(installer, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    if data.get("sha256") != digest.hexdigest():
        problems.append("sha256")
    return problems


def _claimed(info: bytes) -> str | None:
    try:
        version = json.loads(info).get("version")
    except (ValueError, AttributeError):
        return None
    return version if isinstance(version, str) else None


def fetch_latest(repo: str) -> tuple[bytes | None, bytes | None]:
    """고정 주소(결정 8-1)가 지금 내주는 판 정보와 서명 바이트. 못 읽은 쪽은 없음."""
    got = []
    for name, limit in ((INFO_NAME, 16 * 1024), (SIG_NAME, 256)):
        url = f"https://github.com/{repo}/releases/latest/download/{name}"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"Cache-Control": "no-cache"}),
                                        timeout=30) as r:
                got.append(r.read(limit))
        except Exception:  # noqa: BLE001 — 재는 쪽이다. 못 읽으면 없음으로 본다
            got.append(None)
    return got[0], got[1]


def snapshot_latest(repo: str, label: str) -> dict:
    """지금 고정 주소가 내주는 판 정보·서명 바이트를 결과물에 남기고 쌍 검증 결과를 돌려준다."""
    info, sig = fetch_latest(repo)
    for data, suffix in ((info, INFO_NAME), (sig, SIG_NAME)):
        if data is not None:
            (OUT / f"{label}-{suffix}").write_bytes(data)
    return {"label": label, "info_version": _claimed(info) if info is not None else None,
            "info_bytes": None if info is None else len(info), "sig_bytes": None if sig is None else len(sig),
            "pair_ok": info is not None and sig is not None and pair_ok(info, sig)}


def make_latest(repo: str, version: str) -> dict:
    """최신 표시를 바꾸고, 고정 주소의 판 정보가 그 판이고 서명과 한 쌍일 때까지 기다린다. 시험 채널 전용."""
    if _CHANNEL != "test":
        raise RuntimeError("make_latest is test-channel only")
    gh("release", "edit", f"v{version}", "--repo", repo, "--latest")
    t0 = time.monotonic()
    while time.monotonic() - t0 < 300:
        info, sig = fetch_latest(repo)
        if info is not None and sig is not None and _claimed(info) == version and pair_ok(info, sig):
            return {"latest": version, "seconds": round(time.monotonic() - t0, 1)}
        time.sleep(5)
    raise RuntimeError(f"latest/download did not serve a signed {version} pair in 300 s")


# ── 결과 ──────────────────────────────────────────────────────────────────────

RESULTS: list[dict] = []


def emit(result: dict) -> dict:
    RESULTS.append(result)
    print("RESULT " + json.dumps(result, ensure_ascii=True, default=str), flush=True)
    (OUT / "results.json").write_text(json.dumps(RESULTS, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return result


def guarded(name: str, func) -> None:
    print(f"=== {name} ===", flush=True)
    try:
        func()
    except BaseException as exc:  # noqa: BLE001 — 한 장면이 죽어도 나머지를 잰다
        emit({"scenario": name, "pass": False, "error": repr(exc)[:400], "trace": traceback.format_exc()[-1500:]})
        kill_all()
        if isinstance(exc, (SystemExit, KeyboardInterrupt)):
            raise


def main() -> int:
    global OUT, _TOKEN, _CHANNEL
    _TOKEN = os.environ.pop("TEST_REPO_TOKEN", "")
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel", choices=("test", "stable"), default="test")
    for name in ("old", "old-version", "target-version", "repo", "out"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--low-version")  # 시험 채널만(판 내림 장면)
    opt = parser.parse_args()
    _CHANNEL = opt.channel
    if os.environ.get("GITHUB_ACTIONS") != "true":
        sys.exit("GitHub 윈도우 빌드 기계에서만 돌린다")
    if _CHANNEL == "stable":
        if _TOKEN:
            sys.exit("the stable channel takes no token (it only reads public releases)")
    elif not _TOKEN:
        sys.exit("TEST_REPO_TOKEN is required (test repo token, used only to switch the latest release)")
    elif not opt.low_version:
        sys.exit("--low-version is required on the test channel")
    OUT = Path(opt.out).resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    old, repo = Path(opt.old).resolve(), opt.repo
    old_v, low_v, target_v = opt.old_version, opt.low_version, opt.target_version
    target_copy = OUT / f"{SETUP_PREFIX}{target_v}.exe"  # ⑨에서 다시 쓰는 대상 판 설치기(받은 것의 사본)

    # 0. 시험 저장소에 서명해 공개한 두 판이 있는가(006-N13)
    def s_preflight() -> None:
        found = {}
        for version in (low_v, target_v):
            raw = gh("release", "view", f"v{version}", "--repo", repo, "--json", "isDraft,assets")
            data = json.loads(raw)
            names = {a["name"] for a in data["assets"]}
            found[version] = {"draft": data["isDraft"], "assets": sorted(names)}
        ok = all(not v["draft"] and {INFO_NAME, INFO_NAME + ".sig"} <= set(v["assets"]) for v in found.values())
        emit({"scenario": "00-preflight", "pass": ok, "releases": found})
        if not ok:
            sys.exit("signed, published releases are missing in the test repo (006-N13)")

    # 0(본 채널). 옛 판 릴리스 자산이 k1으로 서명된 그 판이고, 고정 주소가 이미 대상 판의 서명된 판 정보를 내주는가.
    # 최신 표시는 건드리지 않는다 — 대상 판이 이미 Latest여야 한다(011-N13).
    def s_preflight_stable() -> None:
        problems = check_old_release((old.parent / INFO_NAME).read_bytes(), (old.parent / SIG_NAME).read_bytes(),
                                     old, old_v)
        served = snapshot_latest(repo, "00-latest")
        higher = tuple(map(int, target_v.split("."))) > tuple(map(int, old_v.split(".")))
        ok = not problems and higher and served["pair_ok"] and served["info_version"] == target_v
        emit({"scenario": "00-preflight-stable", "pass": ok, "old_release_problems": problems, "target_higher": higher,
              "latest": served})
        if not ok:
            sys.exit("old release assets do not verify, or latest is not a signed target version")

    guarded("preflight", s_preflight_stable if _CHANNEL == "stable" else s_preflight)

    # ① 옛 판 설치 + 첫 기동(자료 폴더가 생긴다)
    def s_install_old() -> None:
        done = subprocess.run([str(old), *SILENT_INSTALL, f"/LOG={OUT / '01-install-old.inno.log'}"], timeout=600)
        launch()
        boot = wait_ready()
        result = {"scenario": "01-install-old", "exit_code": done.returncode, "reg_version": reg()[0], "boot": boot,
                  "close": close_app()}
        result["pass"] = done.returncode == 0 and reg()[0] == old_v and boot.get("logged_version") == old_v
        emit(result)
        if not result["pass"]:
            sys.exit("old install failed - nothing else can be measured")

    guarded("install-old", s_install_old)

    # ⑤ 판 내림 — 낮은 판을 가리키는 서명된 판 정보로는 받지 않는다
    def s_downgrade() -> None:
        latest = make_latest(repo, low_v)
        clear_last_check()
        offset = len(app_log())
        launch()
        boot = wait_ready()
        lines = wait_check(offset, 150)
        summary = state_summary()
        emit({"scenario": "05-downgrade-refused", "latest": latest, "boot": boot, "check": lines, "state": summary,
              "close": close_app(),
              "pass": bool(lines) and "result=no_update" in lines[-1] and summary["pending"] is None
              and not any(n.endswith((".exe", ".part")) for n in summary["update_files"])})

    if _CHANNEL == "test":
        guarded("downgrade", s_downgrade)

    def download_target(label: str) -> dict:
        clear_last_check()
        offset = len(app_log())
        launch()
        boot = wait_ready()
        before = snapshot_latest(repo, f"{label}-before-check")  # 앱의 첫 확인은 창이 뜬 60초 뒤다
        lines = wait_check(offset, 300)
        after = snapshot_latest(repo, f"{label}-after-check")
        t0 = time.monotonic()
        while read_state().get("pending") is None and time.monotonic() - t0 < 300:
            time.sleep(2)
        summary = state_summary()
        return {"scenario": label, "boot": boot, "check": lines, "served": [before, after], "state": summary,
                "close": close_app(),
                "pass": summary["pending"] == target_v and f"{SETUP_PREFIX}{target_v}.exe" in summary["update_files"]}

    # ② 받기 — 확인을 앞당기는 시험 전용 길 없이 last_check만 비우고 60초 뒤 확인을 기다린다
    def s_download() -> None:
        latest = make_latest(repo, target_v) if _CHANNEL == "test" else "unchanged"
        result = download_target("02-download-target")
        result["latest"] = latest
        if result["pass"]:
            shutil.copy2(UPDATE / f"{SETUP_PREFIX}{target_v}.exe", target_copy)
        emit(result)

    guarded("download", s_download)

    def verdict() -> int:
        failed = [r["scenario"] for r in RESULTS if r.get("pass") is False]
        print("FAILED: " + ", ".join(failed) if failed else "ALL JUDGED SCENARIOS PASSED", flush=True)
        return 1 if failed else 0

    # ⑥ 검증 실패 — 받아 둔 설치기 한 바이트를 바꾸면 깔지 않고 옛 판이 평소대로 뜬다(깔기 직전 재검증, 6-4)
    def s_tamper() -> None:
        path = UPDATE / f"{SETUP_PREFIX}{target_v}.exe"
        with open(path, "r+b") as handle:
            handle.seek(1024)
            byte = handle.read(1)
            handle.seek(1024)
            handle.write(bytes([byte[0] ^ 0xFF]))
        offset = len(app_log())
        watch = Watch()
        launch()
        boot = wait_ready(watch=watch)
        log = app_log()[offset:]
        summary = state_summary()
        result = {"scenario": "06-tampered-installer-not-run", "boot": boot, **watch.report(), "state": summary,
                  "reverify_line": [line[:200] for line in log.splitlines() if "step=verify" in line],
                  "close": close_app()}
        result["pass"] = (boot.get("ready") and boot.get("logged_version") == old_v and watch.max_setups == 0
                          and summary["pending"] is None and summary["failures"].get(target_v) == 1)
        emit(result)
        emit(download_target("06b-download-again-after-tamper"))

    if _CHANNEL == "test":  # 변조 뒤 다시 받기는 실패 횟수를 남긴다 — 본 채널 정방향만 보는 여정에서는 하지 않는다
        guarded("tamper", s_tamper)

    def real_apply(label: str, during=None) -> dict:
        """받아 둔 새 판을 앱 기동으로 깐다(켤 때 깔기). ``during(t0, now, setup_seen)``은 매 고리에서 불린다."""
        time.sleep(5)  # WebView2 자식 프로세스가 프로필 파일을 놓을 틈
        before = data_tree()
        offset = len(app_log())
        watch = Watch()
        t0 = time.monotonic()
        first = Run(t0)
        setup_seen = setup_gone = None
        handoff_seen = False
        while time.monotonic() - t0 < 300:
            watch.poll()
            now = round(time.monotonic() - t0, 2)
            handoff_seen = handoff_seen or mutex(HANDOFF_MUTEX)
            if setup_seen is None and setup_pids():
                setup_seen = now
            if during:
                during(t0, now, setup_seen)
            if setup_seen is not None and setup_gone is None and not setup_pids():
                setup_gone = now
            if setup_gone is not None and mutex(APP_MUTEX) and not mutex(SETUP_MUTEX):
                break
            time.sleep(0.1)
        boot = wait_ready(timeout=120, watch=watch)
        after = data_tree()
        changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
        # 판정은 "지운 파일 없음 + 부트 설정 불변"이다. DB는 새 판이 열며 바꿀 수 있어 목록만 남긴다.
        kept = set(before) <= set(after) and before.get("settings.json") == after.get("settings.json")
        log = app_log()[offset:]
        summary = state_summary()
        questions = [w for w in watch.report()["setup_windows"] if is_question(w)]
        result = {"scenario": label, "first_launch": first.report(), "setup_started_at_s": setup_seen,
                  "setup_ended_at_s": setup_gone, "handoff_mutex_seen": handoff_seen, "boot": boot,
                  "reg_version": reg()[0], **watch.report(), "question_like_windows": questions,
                  "relaunched_cmdlines": app_cmdlines(), "data_changed": changed[:20], "state": summary,
                  "result_line": [line[:200] for line in log.splitlines() if "step=result" in line],
                  **inno_log(UPDATE / "install.log")}
        result["pass"] = (boot.get("logged_version") == target_v and reg()[0] == target_v and kept
                          and first.report()["exit_code"] == 0
                          and watch.max_setups == 1 and not questions and summary["applying"] is None
                          and any("result=ok" in line for line in result["result_line"]))
        return result

    def back_to_old_with_pending(label: str) -> dict:
        """옛 판을 다시 깔고 대상 판을 다시 받아 둔다 — 켤 때 깔기를 한 번 더 재기 위해."""
        kill_all()
        done = subprocess.run([str(old), *SILENT_INSTALL, f"/LOG={OUT / (label + '-reinstall-old.inno.log')}"],
                              timeout=600)
        got = download_target(label + "-download")
        return {"reinstall_exit_code": done.returncode, "reg_version_after_reinstall": reg()[0],
                "download": got, "ready": done.returncode == 0 and got["pass"]}

    # ③④ 켤 때 깔기 — 더블클릭 없이. 진행 창 하나·질문 0개, 다시 뜬 앱이 대상 판, 자료 폴더 불변
    def s_apply() -> None:
        emit(real_apply("03-apply-on-launch"))
        screenshot("after-apply")
        emit({"scenario": "03b-close-new", "close": close_app()})

    guarded("apply", s_apply)
    if _CHANNEL == "stable":
        # 정방향 넷이 모두 판정돼 통과했어야 한다 — 빠진 장면을 통과로 읽지 않는다
        judged = {r["scenario"] for r in RESULTS if r.get("pass") is True}
        missing = {"00-preflight-stable", "01-install-old", "02-download-target", "03-apply-on-launch"} - judged
        if missing:
            emit({"scenario": "stable-forward-incomplete", "pass": False, "missing": sorted(missing)})
        return verdict()  # 아래 장면은 옛 판을 다시 깔거나 시험 판 설치기를 쓴다 — 시험 채널이 맡는다

    # ⑧ 적용 중 더블클릭(③과 따로) — 설치기 프로세스를 본 순간(그때는 넘김 뮤텍스만 있고 설치기 뮤텍스는 아직 없다.
    # 설치기 뮤텍스 갈래는 09f 연타와 11 손 설치가 잰다) 띄운 실행이 창·상자 없이 1초 안에 0으로 끝나고, 설치는 그대로 깔린다.
    # 이어서 설치가 끝난 뒤 한 번 더 띄운 실행이 다시 뜬 앱을 앞으로 올리고 끝나는지(진행 중이 남지 않음)
    def s_apply_doubleclick() -> None:
        prep = back_to_old_with_pending("08")
        if not prep["ready"]:
            emit({"scenario": "08-doubleclick-during-apply", "pass": False, "prep": prep})
            return
        clicks: list[Run] = []

        def during(t0: float, now: float, setup_seen) -> None:
            if setup_seen is not None and not clicks:
                clicks.append(Run(t0))

        result = real_apply("08-doubleclick-during-apply", during)
        for run in clicks:
            run.wait(60)  # 종료 코드·시각을 끝까지 기다려 남긴다
        second = clicks[0].report() if clicks else None
        apps_before = len(app_pids())
        later = Run(time.monotonic())
        later.wait(60)
        time.sleep(1)
        result.update({"prep": prep, "second_launch": second, "after_setup_launch": later.report(),
                       "foreground_after": foreground(), "app_processes_before_after": [apps_before, len(app_pids())]})
        result["pass"] = bool(result["pass"] and second and second["exit_code"] == 0
                              and second["seconds"] is not None and second["seconds"] <= 1.0
                              and later.report()["exit_code"] == 0 and len(app_pids()) == apps_before)
        emit(result)
        emit({"scenario": "08c-close-new", "close": close_app()})

    guarded("apply-doubleclick", s_apply_doubleclick)

    # ⑨ 추가 측정(개정 회차 1) — 앱 뮤텍스를 20초 쥔 갈래에서 넘기는 실행이 35초 안에 설치기 뮤텍스를 보고
    # 넘김으로 끝나 실패를 세지 않는가(3-7). 넘김 뮤텍스를 본 순간 보조 프로세스가 앱 뮤텍스를 20초 쥔다.
    def s_apply_mutex_20s() -> None:
        prep = back_to_old_with_pending("08b")
        if not prep["ready"]:
            emit({"scenario": "08b-app-mutex-held-20s", "skipped": "prep failed", "prep": prep})
            return
        holder: list = []

        def during(t0: float, now: float, setup_seen) -> None:
            if not holder and mutex(HANDOFF_MUTEX):
                holder.append((helper("--hold-mutex", APP_MUTEX, "20"), now))

        try:
            result = real_apply("08b-app-mutex-held-20s", during)
        finally:
            for proc, _ in holder:
                proc.kill()
        result.pop("pass", None)  # 재기만 한다
        result.update({"prep": prep, "holder_started_at_s": holder[0][1] if holder else None,
                       "failures_after": state_summary()["failures"]})
        emit(result)
        close_app()

    guarded("apply-mutex-20s", s_apply_mutex_20s)

    # ⑦ 끄기 — auto_update=false로 기동하면 확인 줄이 하나도 없다(바깥 접속 0건)
    def s_off() -> None:
        set_auto_update(False)
        clear_last_check()
        offset = len(app_log())
        launch()
        boot = wait_ready()
        time.sleep(100)  # 첫 확인(60초)이 돌았을 시간을 넘긴다
        lines = check_lines(offset)
        emit({"scenario": "07-off-no-check", "boot": boot, "check": lines, "state": state_summary(),
              "close": close_app(), "pass": boot.get("ready") and not lines})
        set_auto_update(True)

    guarded("off", s_off)

    # ⑨ Inno 갈래 — 재기만 한다. 대상 판 설치기 사본을 적용 모드로 앱처럼 띄운다
    def s_branches() -> None:
        if not target_copy.exists():
            emit({"scenario": "09-branches", "skipped": "no target installer copy"})
            return
        exe = installed_exe()
        # 가. 앱이 꺼진 평소 적용 — 설치기 뮤텍스가 언제 생기는가, 끝나고 앱이 다시 뜨는가
        emit(run_apply_setup("09a-plain-apply", target_copy, exe, OUT / "09a.inno.log"))
        close_app()
        # 나. 앱 뮤텍스를 40초 잡아 둠 — AppMutex 검사와 InitializeSetup의 순서, 거짓·중단 갈래의 DeinitializeSetup
        holder = helper("--hold-mutex", APP_MUTEX, "40")
        try:
            emit(run_apply_setup("09b-app-mutex-held-40s", target_copy, exe, OUT / "09b.inno.log", timeout=90))
        finally:
            holder.kill()
        kill_all()
        # 다. 앱 뮤텍스를 5초만 잡아 둠 — 대기 고리가 기다렸다 설치하는가(InitializeSetup이 먼저 돌 때만 뜻이 있다)
        holder = helper("--hold-mutex", APP_MUTEX, "5")
        try:
            emit(run_apply_setup("09c-app-mutex-held-5s", target_copy, exe, OUT / "09c.inno.log", timeout=90))
        finally:
            holder.kill()
        close_app()
        kill_all()
        # 라. 설치 폴더 파일을 쥔 프로세스 — 종료 코드 5 갈래에서 다시 띄우기가 도는가
        locked = next((p for p in (exe.parent / "_internal").glob("*.zip")), None) or exe.parent / "_internal" / "base_library.zip"
        holder = helper("--hold-file", str(locked), "120")
        released: dict = {}
        d_log = OUT / "09d.inno.log"

        def release_on_rollback(t0: float, _seen) -> None:
            # 파일 쥠은 Inno 로그에 되돌림이 보이는 순간 푼다 — "YRX relaunch"(DeinitializeSetup)가 설치기 종료
            # 전이라, 끝난 뒤 풀면 다시 뜬 앱이 쥔 파일을 만난다(006-N19 2차 계획 변경 제안 1)
            if "at_s" in released or time.monotonic() - released.get("checked", 0.0) < 0.25:
                return
            released["checked"] = time.monotonic()
            try:
                text = d_log.read_bytes().decode("utf-8-sig", errors="replace")
            except OSError:
                return
            if "Rolling back changes." in text:
                holder.kill()
                released["at_s"] = round(time.monotonic() - t0, 2)

        try:
            result = run_apply_setup("09d-file-locked", target_copy, exe, d_log, timeout=150,
                                     during=release_on_rollback, after_end=holder.kill)
        finally:
            holder.kill()
        result["hold_released_at_s"] = released.get("at_s")
        result["relaunched_boot"] = wait_ready(timeout=120) if result["app_relaunched_at_s"] is not None else None
        emit(result)
        kill_all()
        # 아래 갈래는 이 커밋의 설치 스크립트(--from-setup)를 재야 하므로 옛 판(이 커밋 빌드) 설치기를 쓴다.
        # 시험 저장소의 대상 판은 개정 전 빌드라 다시 띄울 때 표지를 붙이지 않는다.
        exe = installed_exe()
        # 마. 표지 — 다시 띄운 실행의 명령행에 --from-setup이 실리고, 진행 중 판정에 걸려도 끝나지 않고 뜨는가
        result = run_apply_setup("09g-from-setup-relaunch", old, exe, OUT / "09g.inno.log")
        result["relaunched_boot"] = wait_ready(timeout=120) if result["app_relaunched_at_s"] is not None else None
        emit(result)
        close_app()
        kill_all()
        # 바. 진행 창의 "취소"를 누른 갈래 — DeinitializeSetup이 옛 판을 다시 띄우는가(「확정하지 않은 것」 10)
        pressed: dict = {}

        def press_cancel(t0: float, _seen) -> None:
            for window in setup_windows():
                for button, text in child_buttons(window["hwnd"]):
                    if "cancel" not in pressed and window["class"] == "TWizardForm" and text == "취소":
                        click(button)
                        pressed["cancel"] = round(time.monotonic() - t0, 2)
                    elif "cancel" in pressed and "confirm" not in pressed and window["class"] != "TWizardForm" \
                            and text in ("예(&Y)", "&Yes"):
                        click(button)
                        pressed["confirm"] = {"at_s": round(time.monotonic() - t0, 2), "class": window["class"],
                                              "title": window["title"]}

        result = run_apply_setup("09e-cancel-progress", old, exe, OUT / "09e.inno.log", during=press_cancel)
        result["pressed"] = pressed
        emit(result)
        close_app()
        kill_all()
        # 사. 파일 복사 구간의 연타 — 1초 간격 5번 띄운 실행이 각각 1초 안에 끝나고 설치가 0으로 깔리는가(3-6 첫째 항)
        burst: list[Run] = []
        burst_t0: list[float] = []

        def press_burst(t0: float, seen) -> None:
            if seen is None or len(burst) >= 5:
                return
            if not burst_t0:
                burst_t0.append(time.monotonic())
            if time.monotonic() - burst_t0[0] >= len(burst):
                burst.append(Run(t0))

        result = run_apply_setup("09f-burst-during-copy", old, exe, OUT / "09f.inno.log", during=press_burst)
        for run in burst:
            run.wait(60)
        result["burst"] = [run.report() for run in burst]
        emit(result)
        close_app()
        kill_all()

    guarded("branches", s_branches)

    # 공백 경로(10)보다 먼저 돌고, 시작 때 이 커밋 옛 판을 기본 위치에 조용히 다시 깐다 — 등록 위치에 개정 전 대상 판이
    # 남아 있으면(10이 깔았거나 앞 장면이 실패해 09f가 돌지 않았을 때) 띄운 실행이 옛 코드가 된다(006-N19 2차·006-N21 1차)
    # ⑨ 추가 측정(개정 회차 1) — 손 설치 마법사를 시작 페이지에 띄워 둔 채와 복사 중에 띄운 실행이 마법사를 앞으로
    # 올리고 1초 안에 0으로 끝나는가, 손 설치가 0으로 깔리는가, 마지막 페이지 "실행"이 --from-setup으로 뜨는가(3-6 넷째 항)
    def s_manual_wizard() -> None:
        kill_all()
        reinstall = subprocess.run([str(old), *SILENT_INSTALL, f"/LOG={OUT / '11-reinstall-old.inno.log'}"], timeout=600)
        reinstalled = {"exit_code": reinstall.returncode, "reg_version": reg()[0], "location": reg()[1]}
        log = OUT / "11-manual-wizard.inno.log"
        watch = Watch()
        t0 = time.monotonic()
        proc = subprocess.Popen([str(old), f"/LOG={log}"], creationflags=DETACHED, close_fds=True)
        at_start: Run | None = None
        at_copy: Run | None = None
        start_fg = copy_fg = start_iconic = copy_iconic = None
        pages: list[str] = []

        def restore(hwnd: int) -> None:
            # 띄운 실행이 마법사를 올리지 못했어도 나머지 페이지를 진행한다 — 올리기 실패가 복사 중 실행·종료 코드·
            # "실행"의 --from-setup 측정을 막지 않게(006-N19 2차 계획 변경 제안 1). 올렸는지는 iconic 칸이 남긴다
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                time.sleep(0.5)
            user32.SetForegroundWindow(hwnd)

        last_click = 0.0
        while proc.poll() is None and time.monotonic() - t0 < 240:
            watch.poll()
            wizard = next((w for w in setup_windows() if w["class"] == "TWizardForm"), None)
            if wizard is None:
                time.sleep(0.1)
                continue
            texts = [t.split(": ", 1)[-1] for t in child_texts(wizard["hwnd"])]
            buttons = child_buttons(wizard["hwnd"])
            copying = any("설치 중" in t for t in texts)
            if at_start is None:
                user32.ShowWindow(wizard["hwnd"], 6)  # 최소화해 두고, 띄운 실행이 앞으로 올리는지 본다
                time.sleep(0.5)
                at_start = Run(t0)
                at_start.wait(30)
                time.sleep(0.5)
                start_fg = foreground()
                start_iconic = bool(user32.IsIconic(wizard["hwnd"]))
                restore(wizard["hwnd"])
                continue
            if copying and at_copy is None:
                at_copy = Run(t0)
                at_copy.wait(30)
                copy_fg = foreground()
                copy_iconic = bool(user32.IsIconic(wizard["hwnd"]))
                restore(wizard["hwnd"])
                continue
            if time.monotonic() - last_click >= 1.5:
                target = next(((b, t) for b, t in buttons
                               if t.startswith(("다음", "설치", "마침", "완료", "종료", "Next", "Install", "Finish"))
                               and "취소" not in t), None)
                if target and not copying:
                    pages.append(target[1])
                    click(target[0])
                    last_click = time.monotonic()
            time.sleep(0.1)
        timed_out = proc.poll() is None
        if timed_out:
            screenshot("11-wizard-timeout")
            kill_all()
        boot = wait_ready(timeout=120)
        emit({"scenario": "11-manual-wizard", "reinstalled_old": reinstalled, "exit_code": proc.poll(), "timed_out": timed_out,
              "seconds": round(time.monotonic() - t0, 1), "clicked": pages,
              "launch_at_start_page": at_start.report() if at_start else None, "foreground_at_start": start_fg,
              "wizard_still_minimized_after_start_launch": start_iconic,
              "launch_during_copy": at_copy.report() if at_copy else None, "foreground_during_copy": copy_fg,
              "wizard_still_minimized_after_copy_launch": copy_iconic,
              "run_after_finish_boot": boot, "cmdlines": app_cmdlines(), "reg_version": reg()[0],
              **watch.report(), **inno_log(log)})
        close_app()

    guarded("manual-wizard", s_manual_wizard)

    # C6 — 공백 든 경로의 /YRXEXE=·/LOG= 전달(006-N9 리뷰). 공백 든 폴더에 깔고 그 경로로 적용 모드를 띄운다
    def s_spaces() -> None:
        if not target_copy.exists():
            emit({"scenario": "10-spaced-paths", "skipped": "no target installer copy"})
            return
        SPACED_LOG.parent.mkdir(parents=True, exist_ok=True)
        done = subprocess.run([str(target_copy), *SILENT_INSTALL, f"/DIR={SPACED_APP_DIR}",
                               f"/LOG={OUT / '10-install-spaced.inno.log'}"], timeout=600)
        exe = installed_exe()
        result = run_apply_setup("10-spaced-paths", target_copy, exe, SPACED_LOG)
        result["install_exit_code"] = done.returncode
        result["install_dir_has_space"] = " " in str(exe.parent)
        result["log_written_at_spaced_path"] = SPACED_LOG.exists()
        result["pass"] = (result["install_dir_has_space"] and result["log_written_at_spaced_path"]
                          and result["app_relaunched_at_s"] is not None)
        emit(result)
        close_app()

    guarded("spaces", s_spaces)
    return verdict()


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--hold-mutex":
        _hold_mutex(sys.argv[2], float(sys.argv[3]))
    elif len(sys.argv) == 4 and sys.argv[1] == "--hold-file":
        _hold_file(sys.argv[2], float(sys.argv[3]))
    else:
        raise SystemExit(main())
