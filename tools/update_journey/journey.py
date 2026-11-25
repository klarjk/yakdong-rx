"""006-N14 러너 갱신 여정 — 시험 채널 설치본이 시험 게시 자리에서 새 판을 받아 다음 기동에 바뀌는지 본다(ADR-006 12-7).

    python -I tools/update_journey/journey.py --old <옛 판 설치기> --old-version <판> --low-version <판> \
        --target-version <판> --repo <소유자/시험 저장소> --out <폴더>

GitHub 윈도우 빌드 기계에서만 돈다(설치본을 깔고 앱·설치기를 강제로 끝내고, 시험 저장소의 최신 릴리스 표시를 바꾼다).
환자 등록을 하지 않는다. 시험 저장소의 낮은 판·대상 판 릴리스는 원장님이 서명해 공개해 둔 것이다(006-N13).
시험 저장소 토큰은 환경 변수 `TEST_REPO_TOKEN`으로만 받는다(최신 표시 바꾸기에만 쓴다).

결과는 표준 출력의 RESULT 줄(아스키 JSON)과 <폴더>/results.json, 설치 기록(*.inno.log), 캡처로 남는다.
판정 칸(`pass`)이 거짓인 장면이 하나라도 있으면 종료 코드 1이다. ⑨는 재기만 하고 판정하지 않는다.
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
import time
import traceback
import urllib.request
import winreg
from ctypes import wintypes as wt
from datetime import datetime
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


def run_apply_setup(label: str, setup: Path, exe: Path, log: Path, timeout: float = 150.0) -> dict:
    """적용 모드 설치기를 앱처럼 띄우고 끝날 때까지 잰다. 설치기 뮤텍스가 언제 보이는지, 앱이 다시 뜨는지 본다."""
    watch = Watch()
    apps_before = set(app_pids())
    t0 = time.monotonic()
    proc = subprocess.Popen([str(setup), *apply_args(exe, log)], creationflags=DETACHED, close_fds=True)
    setup_mutex_at = relaunched_at = None
    while proc.poll() is None and time.monotonic() - t0 < timeout:
        watch.poll()
        if setup_mutex_at is None and mutex(SETUP_MUTEX):
            setup_mutex_at = round(time.monotonic() - t0, 2)
        time.sleep(0.05)
    timed_out = proc.poll() is None
    if timed_out:
        screenshot(label + "-timeout")
        kill_all()
    seconds = round(time.monotonic() - t0, 1)
    t1 = time.monotonic()
    while time.monotonic() - t1 < 15 and relaunched_at is None:
        if set(app_pids()) - apps_before:
            relaunched_at = round(time.monotonic() - t0, 1)
        time.sleep(0.25)
    watch.poll()
    return {"scenario": label, "exit_code": proc.poll(), "seconds": seconds, "timed_out": timed_out,
            "setup_mutex_seen_at_s": setup_mutex_at, "app_relaunched_at_s": relaunched_at,
            "reg_version": reg()[0], **watch.report(), **inno_log(log)}


# ── 시험 저장소 ────────────────────────────────────────────────────────────────

#: 시험 저장소 토큰. main이 환경에서 꺼내 지운다 — 앱·설치기·보조 프로세스가 물려받지 않게.
_TOKEN = ""


def gh(*args: str) -> str:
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


def pair_ok(info: bytes, sig: bytes) -> bool:
    """판 정보와 서명이 `t1`으로 맞는 한 쌍인가(앱의 _verify_signature와 같은 읽기)."""
    try:
        signature = base64.b64decode(sig.strip(), validate=True)
    except ValueError:
        return False
    return ed25519_ok(base64.b64decode(TEST_KEY_T1), info, signature)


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
    """최신 표시를 바꾸고, 고정 주소의 판 정보가 그 판이고 서명과 한 쌍일 때까지 기다린다."""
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
    global OUT, _TOKEN
    _TOKEN = os.environ.pop("TEST_REPO_TOKEN", "")
    parser = argparse.ArgumentParser()
    for name in ("old", "old-version", "low-version", "target-version", "repo", "out"):
        parser.add_argument("--" + name, required=True)
    opt = parser.parse_args()
    if os.environ.get("GITHUB_ACTIONS") != "true":
        sys.exit("GitHub 윈도우 빌드 기계에서만 돌린다")
    if not _TOKEN:
        sys.exit("TEST_REPO_TOKEN is required (test repo token, used only to switch the latest release)")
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

    guarded("preflight", s_preflight)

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
        latest = make_latest(repo, target_v)
        result = download_target("02-download-target")
        result["latest"] = latest
        if result["pass"]:
            shutil.copy2(UPDATE / f"{SETUP_PREFIX}{target_v}.exe", target_copy)
        emit(result)

    guarded("download", s_download)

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

    guarded("tamper", s_tamper)

    # ③④⑧ 켤 때 깔기 — 진행 창 하나·질문 0개, 다시 뜬 앱이 대상 판, 자료 폴더 불변, 적용 중 더블클릭
    def s_apply() -> None:
        time.sleep(5)  # WebView2 자식 프로세스가 프로필 파일을 놓을 틈
        before = data_tree()
        offset = len(app_log())
        watch = Watch()
        t0 = time.monotonic()
        first = launch()
        first_exit = setup_seen = setup_gone = None
        second: subprocess.Popen | None = None
        handoff_seen = False
        while time.monotonic() - t0 < 300:
            watch.poll()
            now = round(time.monotonic() - t0, 2)
            handoff_seen = handoff_seen or mutex(HANDOFF_MUTEX)
            if first_exit is None and first.poll() is not None:
                first_exit = {"at_s": now, "code": first.returncode, "wall": datetime.now().isoformat(sep=" ")[:23]}
            if setup_seen is None and setup_pids():
                setup_seen = now
                second = launch()  # ⑧ 적용 중 더블클릭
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
        questions = [w for w in watch.report()["setup_windows"]
                     if any(t.split(": ", 1)[-1] in ("예(&Y)", "아니요(&N)", "&Yes", "&No", "확인", "OK", "취소")
                            for t in w["texts"])]
        result = {"scenario": "03-apply-on-launch", "first_exit": first_exit, "setup_started_at_s": setup_seen,
                  "setup_ended_at_s": setup_gone, "handoff_mutex_seen": handoff_seen, "boot": boot,
                  "reg_version": reg()[0], **watch.report(), "question_like_windows": questions,
                  "second_launch": {"exit_code": second.poll() if second else None},
                  "data_changed": changed[:20], "state": summary,
                  "result_line": [line[:200] for line in log.splitlines() if "step=result" in line],
                  **inno_log(UPDATE / "install.log")}
        result["pass"] = (boot.get("logged_version") == target_v and reg()[0] == target_v and kept
                          and watch.max_setups == 1 and not questions and summary["applying"] is None
                          and any("result=ok" in line for line in result["result_line"]))
        emit(result)
        screenshot("after-apply")
        emit({"scenario": "03b-close-new", "close": close_app()})

    guarded("apply", s_apply)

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
        try:
            emit(run_apply_setup("09d-file-locked", target_copy, exe, OUT / "09d.inno.log", timeout=150))
        finally:
            holder.kill()
        kill_all()

    guarded("branches", s_branches)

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

    failed = [r["scenario"] for r in RESULTS if r.get("pass") is False]
    print("FAILED: " + ", ".join(failed) if failed else "ALL JUDGED SCENARIOS PASSED", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--hold-mutex":
        _hold_mutex(sys.argv[2], float(sys.argv[3]))
    elif len(sys.argv) == 4 and sys.argv[1] == "--hold-file":
        _hold_file(sys.argv[2], float(sys.argv[3]))
    else:
        raise SystemExit(main())
