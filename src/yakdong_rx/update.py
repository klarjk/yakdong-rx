"""윈도우 설치본 자동 업데이트(ADR-006). **바깥 접속·판 정보 검증·받기·상태 기록·적용 판정은 이 모듈 하나다.**

바깥 주소를 여는 함수는 :func:`_fetch` 하나이고, 첫 줄에서 끄기 설정을 다시 읽어 끔이면 아무것도 열지
않는다(결정 7-2). 운영체제 프로세스 생성은 `opener`, 뮤텍스는 `desktop`이 맡는다 — 이 모듈은
`subprocess`·`ctypes`를 들이지 않는다.

신뢰의 뿌리는 아래 :data:`TRUSTED_KEYS`의 공개 열쇠다. 표가 비어 있으면 모든 판 정보가 서명 검증에서
거절된다 — 업데이트가 없는 쪽이 안전한 쪽이다.

로그에는 단계·판 번호·결과 코드·HTTP 상태 번호·예외 종류만 싣는다. 주소·경로·판 정보 원문·해시 값은
싣지 않는다(결정 11).
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import logging
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from yakdong_rx import __version__, config

logger = logging.getLogger(__name__)

# ── 코드 상수 ────────────────────────────────────────────────────────────────

#: 채널별 공개 열쇠 `{key_id: 원본 32바이트의 base64}`. 채널마다 지금 열쇠·다음 열쇠 최대 둘(결정 6-2·10-4).
#: **비어 있으면 모든 판 정보를 거절한다.** 값은 006-N10에서 원장님이 만든 공개 열쇠다(비밀 열쇠는 GitHub 밖).
TRUSTED_KEYS: dict[str, dict[str, str]] = {
    "stable": {
        "k1": "qLtrvRXMlMWxH/RKB1iHngmxq3pY/dCmnP5SPFUn4rA=",
        "k2": "yscHBpFCMxK+l/eOqSBcnXamTvAK0Fgb3O81+e1eGQ8=",
    },
    "test": {
        "t1": "5LAnRnjKmR8INTOxEN2x+i7u2XgxuvJEUsr3gtTpHQY=",
    },
}

#: 채널별 게시 저장소(`<소유자>/<이름>`). 비어 있으면 확인하지 않는다(접속 0건). `stable`은 본 저장소라
#: 공개 전에는 판 정보가 404(`not_found`)다(결정 8-4). `test`는 공개 전 시험용 게시 저장소다.
PUBLISH_REPOS: dict[str, str] = {"stable": "klarjk/yakdong-rx", "test": "klarjk/yakdong-rx-update-test"}

#: 고정 이름 판 정보와 서명 파일(결정 8-1·12-6).
INFO_NAME = "yakdong-rx-update.json"
SIG_NAME = INFO_NAME + ".sig"

PRODUCT = "yakdong-rx"
INFO_FORMAT = 1
MAX_INFO_BYTES = 16 * 1024
MAX_SIG_BYTES = 256
MAX_INSTALLER_BYTES = 300 * 1024 * 1024
#: 받는 조각 크기. 조각마다 끄기 설정을 다시 읽는다(결정 7-2).
CHUNK_BYTES = 1024 * 1024
NET_TIMEOUT_SECONDS = 15.0

#: 창이 뜬 뒤 첫 확인까지(결정 1-1)·실행 중 다시 확인하는 간격·건너뛰는 간격(결정 1-2).
FIRST_CHECK_DELAY_SECONDS = 60.0
CHECK_INTERVAL_SECONDS = 24 * 60 * 60.0
CHECK_SKIP_WITHIN = timedelta(hours=20)
#: 기동 실패 경로의 확인 한 번 상한(결정 3-9).
FAILURE_CHECK_TIMEOUT_SECONDS = 60.0

#: 같은 판의 적용 실패가 이 횟수가 되면 그 판은 더 적용하지 않는다(결정 5-3).
MAX_APPLY_FAILURES = 2

#: 끊긴 받기 표지로 20시간 간격을 무시하는 확인을 연달아 이 횟수까지만 한다(결정 1-4).
MAX_RESUMES = 2

_VERSION_RE = re.compile(r"^\d{1,4}\.\d{1,4}\.\d{1,4}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_INFO_FIELDS = frozenset(
    {"format", "product", "channel", "key_id", "version", "file", "size", "sha256", "issued"}
)
_CHANNEL_FILE = Path(__file__).resolve().parent / "update_channel.txt"
_STATE_NAME = "state.json"
_INSTALL_LOG_NAME = "install.log"


# 받기 알림 사건 번호(결정 16-2). 메모리에만 있고 프로세스가 시작할 때 0이다.
_notice_lock = threading.Lock()
_notice_started = 0
_notice_ready = 0


class UpdateError(Exception):
    """업데이트 한 단계가 실패했다. `code`는 로그의 결과 코드다(결정 11-2). 메시지에 값을 싣지 않는다."""

    def __init__(self, code: str, *, status: int | None = None, reason: str | None = None,
                 claimed: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.status = status
        self.reason = reason
        #: 서명 거절 때 받은 판 정보가 적은 판 번호(검증 전 값, `X.Y.Z` 모양일 때만).
        self.claimed = claimed


@dataclass(frozen=True)
class Plan:
    """다음 기동에 깔 설치기. 경로는 이 모듈이 `config.UPDATE_DIR`과 재검증한 판 정보로 만든 것뿐이다."""

    version: str
    path: Path


# ── 갈래·채널 ────────────────────────────────────────────────────────────────


def enabled_here() -> bool:
    """윈도우 설치본에서만 참이다(결정 14-1). 맥·개발 실행에서는 확인·적용·성공 판정을 하지 않는다."""
    return sys.platform == "win32" and config.FROZEN


def read_channel() -> str:
    """묶음에 든 채널 파일 한 줄(결정 8-4). 빌드가 시험판에서만 `test`로 바꾼다."""
    return _CHANNEL_FILE.read_text(encoding="utf-8").strip()


# ── 판 비교 ──────────────────────────────────────────────────────────────────


def parse_version(text: object) -> tuple[int, int, int]:
    """`X.Y.Z` 세 정수(결정 5-1). 다른 모양이면 `ValueError`."""
    if not isinstance(text, str) or not _VERSION_RE.fullmatch(text):
        raise ValueError("판 번호 모양이 아닙니다")
    major, minor, patch = (int(part) for part in text.split("."))
    return major, minor, patch


def is_newer(target: str, current: str) -> bool:
    """`target`이 `current`보다 **엄격히** 높은가."""
    return parse_version(target) > parse_version(current)


def _blocked(failures: Mapping[str, int], target: str) -> bool:
    """두 번 실패한 판 이하는 받지도 깔지도 않는다(결정 5-3)."""
    goal = parse_version(target)
    return any(
        count >= MAX_APPLY_FAILURES and goal <= parse_version(version)
        for version, count in failures.items()
    )


# ── 판 정보 검증 ─────────────────────────────────────────────────────────────


def _verify_signature(info_bytes: bytes, sig_text: bytes, keys: Mapping[str, str]) -> str:
    """받은 바이트 그대로에 서명을 검증하고, 서명한 열쇠의 `key_id`를 돌려준다(결정 6-1).

    판 정보를 읽기 전에 검증하므로 열쇠를 칸으로 고르지 않고 채널의 열쇠(최대 둘)를 차례로 대 본다.
    """
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    if len(sig_text) > MAX_SIG_BYTES:
        raise UpdateError("sig", reason="sig_shape")
    try:
        signature = base64.b64decode(sig_text.strip(), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise UpdateError("sig", reason="sig_shape") from exc
    if len(signature) != 64:
        raise UpdateError("sig", reason="sig_shape")
    for key_id, public in keys.items():
        try:
            Ed25519PublicKey.from_public_bytes(base64.b64decode(public, validate=True)).verify(
                signature, info_bytes
            )
        except InvalidSignature:
            continue
        return key_id
    raise UpdateError("sig", reason="key_mismatch")


def _claimed_version(info_bytes: bytes) -> str | None:
    """서명 거절 로그용 — 검증하지 않은 판 정보가 적은 판 번호. `X.Y.Z` 모양이 아니면 없음."""
    try:
        version = json.loads(info_bytes.decode("utf-8")).get("version")
    except (UnicodeDecodeError, ValueError, AttributeError):
        return None
    return version if isinstance(version, str) and _VERSION_RE.fullmatch(version) else None


def verify_info(info_bytes: bytes, sig_text: bytes, *, channel: str, keys: Mapping[str, str]) -> dict:
    """판 정보를 검증해 칸을 돌려준다. 실패하면 :class:`UpdateError`(`sig`·`format`·`shape`).

    순서: 크기 → 서명 → 해석 → 형식 → 칸 모양(결정 6-3·8-2·8-3). 모르는 칸이 있으면 거절한다.
    """
    if len(info_bytes) > MAX_INFO_BYTES:
        raise UpdateError("shape")
    try:
        signed_by = _verify_signature(info_bytes, sig_text, keys)
    except UpdateError as exc:
        exc.claimed = _claimed_version(info_bytes)
        raise
    try:
        info = json.loads(info_bytes.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise UpdateError("shape") from exc
    if not isinstance(info, dict):
        raise UpdateError("shape")
    if info.get("format") != INFO_FORMAT or isinstance(info.get("format"), bool):
        raise UpdateError("format")
    if set(info) != _INFO_FIELDS:
        raise UpdateError("shape")
    version = info["version"]
    size = info["size"]
    try:
        parse_version(version)
    except ValueError as exc:
        raise UpdateError("shape") from exc
    if (
        info["product"] != PRODUCT
        or info["channel"] != channel
        or info["key_id"] != signed_by
        or info["file"] != f"yakdong-rx-setup-{version}.exe"
        or isinstance(size, bool)
        or not isinstance(size, int)
        or not 1 <= size <= MAX_INSTALLER_BYTES
        or not isinstance(info["sha256"], str)
        or not _SHA256_RE.fullmatch(info["sha256"])
        or not isinstance(info["issued"], str)
    ):
        raise UpdateError("shape")
    return info


def verify_file(path: Path, size: int, sha256: str) -> None:
    """설치기 파일의 크기·SHA-256을 다시 계산해 견준다. 어긋나면 `size`/`hash`."""
    try:
        if path.stat().st_size != size:
            raise UpdateError("size")
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(CHUNK_BYTES), b""):
                digest.update(chunk)
    except OSError as exc:
        raise UpdateError("hash", reason=type(exc).__name__) from exc
    if digest.hexdigest() != sha256:
        raise UpdateError("hash")


# ── 상태 파일 ────────────────────────────────────────────────────────────────


def _state_path() -> Path:
    return config.UPDATE_DIR / _STATE_NAME


def _valid_state(data: object) -> bool:
    if not isinstance(data, dict):
        return False
    if "last_check" in data and not isinstance(data["last_check"], str):
        return False
    pending = data.get("pending")
    if pending is not None and not (
        isinstance(pending, dict)
        and all(isinstance(pending.get(key), str) for key in ("version", "file", "info", "sig"))
    ):
        return False
    applying = data.get("applying")
    if applying is not None and not (
        isinstance(applying, dict) and all(isinstance(applying.get(key), str) for key in ("version", "at"))
    ):
        return False
    downloading = data.get("downloading")
    if downloading is not None and not (
        isinstance(downloading, dict)
        and isinstance(downloading.get("version"), str)
        and _VERSION_RE.fullmatch(downloading["version"])
        and isinstance(downloading.get("resumes"), int)
        and not isinstance(downloading["resumes"], bool)
        and downloading["resumes"] >= 0
    ):
        return False
    failures = data.get("failures", {})
    if not isinstance(failures, dict) or not all(
        isinstance(version, str)
        and _VERSION_RE.fullmatch(version)
        and isinstance(count, int)
        and not isinstance(count, bool)
        for version, count in failures.items()
    ):
        return False
    return True


def load_state() -> dict:
    """상태 파일(결정 2-3). 없거나 깨졌으면 빈 상태다 — 업데이트 상태 때문에 기동이 막히는 길은 없다."""
    path = _state_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("업데이트 상태 초기화 (result=state_reset reason=%s)", type(exc).__name__)
        return {}
    if not _valid_state(data):
        logger.warning("업데이트 상태 초기화 (result=state_reset reason=shape)")
        return {}
    return data


def save_state(state: Mapping[str, object]) -> None:
    """임시 파일에 다 쓰고 디스크에 확정한 뒤 바꿔 놓는다(`settings._write_boot`와 같은 방식)."""
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(dict(state), ensure_ascii=False, indent="  "))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def _clear_downloads() -> None:
    """받아 둔 설치기·받던 조각을 지운다. 상태 파일·설치기 로그는 남긴다."""
    if not config.UPDATE_DIR.is_dir():
        return
    for entry in config.UPDATE_DIR.iterdir():
        if entry.suffix in (".exe", ".part") and entry.is_file():
            try:
                entry.unlink()
            except OSError as exc:
                logger.warning("업데이트 파일 지우기 실패 (reason=%s)", type(exc).__name__)


def _discard_pending(state: dict) -> None:
    state.pop("pending", None)
    _clear_downloads()


def _count_failure(state: dict, version: str) -> int:
    failures = state.setdefault("failures", {})
    failures[version] = failures.get(version, 0) + 1
    if failures[version] >= MAX_APPLY_FAILURES:
        _discard_pending(state)
    return failures[version]


def _now_iso(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).isoformat()


# ── 바깥 접속 ────────────────────────────────────────────────────────────────


class _HttpsOnlyRedirect(urllib.request.HTTPRedirectHandler):
    """리디렉션은 HTTPS 대상만 따른다(결정 6-6)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise urllib.error.URLError("https 밖으로 리디렉션")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch(url: str, limit: int, sink=None) -> bytes | None:
    """**바깥 주소를 여는 유일한 함수.** 끔이면 아무것도 열지 않고 `None`을 돌려준다(결정 7-2).

    `sink`가 없으면 받은 바이트를, 있으면 조각마다 `sink`에 쓰고 `b""`를 돌려준다. 받는 도중 끔이 되면
    연결을 닫고 `None`이다. `limit`을 넘으면 즉시 `size`로 끊는다. TLS 검증은 표준 라이브러리 기본값 그대로다.
    """
    if not config.auto_update():
        return None
    if not url.startswith("https://"):
        raise UpdateError("net", reason="scheme")
    opener = urllib.request.build_opener(_HttpsOnlyRedirect)
    request = urllib.request.Request(url, headers={"User-Agent": f"yakdong-rx/{__version__}"})
    chunks: list[bytes] = []
    total = 0
    try:
        with opener.open(request, timeout=NET_TIMEOUT_SECONDS) as response:
            while True:
                chunk = response.read(CHUNK_BYTES)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise UpdateError("size")
                if sink is None:
                    chunks.append(chunk)
                    continue
                try:
                    sink.write(chunk)
                except OSError as exc:
                    raise UpdateError("disk", reason=type(exc).__name__) from exc
                if not config.auto_update():
                    return None
    except UpdateError:
        raise
    except urllib.error.HTTPError as exc:
        raise UpdateError("not_found" if exc.code == 404 else "net", status=exc.code) from exc
    except Exception as exc:  # 망 끊김·시간 초과·TLS·잘린 응답 — 무엇이든 "다음 확인"이다
        raise UpdateError("net", reason=type(exc).__name__) from exc
    return b"".join(chunks)


# ── 확인·받기 ────────────────────────────────────────────────────────────────


def _due(state: Mapping[str, object], now: datetime) -> bool:
    last = state.get("last_check")
    if last is None:
        return True
    try:
        previous = datetime.fromisoformat(str(last))
    except ValueError:
        return True
    return now - previous >= CHECK_SKIP_WITHIN


def _download(state: dict, info: dict, info_bytes: bytes, sig_text: bytes, repo: str, resumes: int) -> str:
    """설치기를 `.part`로 받아 크기·해시를 검증한 뒤 최종 이름으로 놓고 대기로 적는다(결정 2-2·6-3).

    `.part`를 열기 직전에 끊김 표지를 적는다 — 받는 도중 프로세스가 끝나면 표지가 남는다(결정 1-4).
    """
    global _notice_started, _notice_ready
    version, name = info["version"], info["file"]
    config.UPDATE_DIR.mkdir(parents=True, exist_ok=True)
    part = config.UPDATE_DIR / (name + ".part")
    part.unlink(missing_ok=True)  # 지난번에 끊긴 조각
    final = config.UPDATE_DIR / name
    url = f"https://github.com/{repo}/releases/download/v{version}/{name}"
    state["downloading"] = {"version": version, "resumes": resumes}
    save_state(state)
    try:
        try:
            with open(part, "xb") as handle:
                with _notice_lock:
                    _notice_started += 1
                received = _fetch(url, info["size"], sink=handle)
        except OSError as exc:
            raise UpdateError("disk", reason=type(exc).__name__) from exc
        if received is None:
            part.unlink(missing_ok=True)
            return "off"
        verify_file(part, info["size"], info["sha256"])
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    # 대기는 한 판만 — 새 판이 검증을 통과한 뒤에야 옛 대기를 지운다(받기 실패로 멀쩡한 대기를 잃지 않게).
    state.pop("pending", None)
    for entry in config.UPDATE_DIR.glob("*.exe"):
        entry.unlink(missing_ok=True)
    os.replace(part, final)
    state["pending"] = {
        "version": version,
        "file": name,
        "info": base64.b64encode(info_bytes).decode("ascii"),
        "sig": sig_text.strip().decode("ascii"),
    }
    state.pop("downloading", None)  # 대기를 적는 같은 쓰기에서 표지를 지운다(결정 1-4)
    save_state(state)
    with _notice_lock:
        _notice_ready += 1
    return "ok"


def _check(state: dict, channel: str, repo: str, resumes: int) -> str:
    base = f"https://github.com/{repo}/releases/latest/download"
    info_bytes = _fetch(f"{base}/{INFO_NAME}", MAX_INFO_BYTES)
    if info_bytes is None:
        return "off"
    sig_text = _fetch(f"{base}/{SIG_NAME}", MAX_SIG_BYTES)
    if sig_text is None:
        return "off"
    info = verify_info(info_bytes, sig_text, channel=channel, keys=TRUSTED_KEYS.get(channel, {}))
    version = info["version"]
    if not is_newer(version, __version__):
        return "no_update"
    if _blocked(state.get("failures", {}), version):
        return "failed_twice"
    pending = state.get("pending")
    if pending is not None and pending["version"] == version and (config.UPDATE_DIR / pending["file"]).is_file():
        return "ok"
    return _download(state, info, info_bytes, sig_text, repo, resumes)


def check_once(*, force: bool = False, now: datetime | None = None) -> str:
    """확인 한 번. 결과 코드를 돌려주고 한 줄 남긴다. 예외를 올리지 않는다(결정 15-1).

    20시간 안에 확인했으면 건너뛴다(`force`는 기동 실패 경로, 결정 3-9). 확인을 시작하면 시각을 먼저 적는다 —
    실패해도 다음 시도는 20시간 뒤다(결정 1-3). 예외는 끊긴 받기 표지다 — 표지의 판이 지금 판보다 높고
    예외를 쓴 횟수가 상한 전이면 20시간 안이어도 처음부터 다시 확인한다(결정 1-4).
    """
    try:
        if not config.auto_update():
            return "off"
    except config.BootSettingsError:
        return "off"
    now = now or datetime.now(timezone.utc)
    state = load_state()
    marker = state.get("downloading")
    stale = marker is not None and not is_newer(marker["version"], __version__)
    if stale:
        state.pop("downloading")  # 그 사이 손 설치 — 앞당길 이유가 없다
        marker = None
    resumes = 0
    if not force and not _due(state, now):
        if marker is None or marker["resumes"] >= MAX_RESUMES:
            if stale:
                _save_quietly(state)
            _log_result("skip", None, reason="interval" if marker is None else "resume_limit")
            return "skip"
        resumes = marker["resumes"] + 1
        _log_result("resume", marker["version"], reason="interrupted")
    state["last_check"] = _now_iso(now)
    target = None
    try:
        save_state(state)
        channel = read_channel()
        repo = PUBLISH_REPOS.get(channel, "")
        if not repo:
            result = "not_configured"
        else:
            result = _check(state, channel, repo, resumes)
            target = state.get("pending", {}).get("version") if result == "ok" else None
        _clear_marker(state)
    except UpdateError as exc:
        _clear_marker(state)
        _log_result(exc.code, exc.claimed or target, status=exc.status, reason=exc.reason)
        return exc.code
    except config.BootSettingsError:
        return "off"  # 확인 도중 부트 설정이 깨졌다 — 끄기 여부를 모르면 열지 않는다
    except OSError as exc:
        _clear_marker(state)
        _log_result("disk", target, reason=type(exc).__name__)
        return "disk"
    _log_result(result, target)
    return result


def _save_quietly(state: Mapping[str, object]) -> None:
    """표지를 지우는 쓰기. 실패하면 표지가 남아 한 번 더 앞당겨 확인할 뿐이다 — 상한이 묶는다(결정 1-4)."""
    try:
        save_state(state)
    except OSError as exc:
        logger.warning("업데이트 상태 쓰기 실패 (step=check reason=%s)", type(exc).__name__)


def _clear_marker(state: dict) -> None:
    """확인이 결과 코드를 내며 끝났다 — 끊김 표지를 지운다. 정상 반환과 실패 처리 갈래에서만 부른다."""
    if state.pop("downloading", None) is not None:
        _save_quietly(state)


def notice_status() -> dict[str, object]:
    """받기 알림 창구의 값(결정 16-1·16-2). 켬 여부와 메모리의 사건 번호만 읽는다.

    `_fetch`·상태 파일·확인·받기·적용 어느 것도 부르지 않는다. 맥·개발 실행·끔이면 거짓·0·0이다(16-5).
    """
    try:
        active = enabled_here() and config.auto_update()
    except config.BootSettingsError:
        active = False
    if not active:
        return {"active": False, "started": 0, "ready": 0}
    with _notice_lock:
        return {"active": True, "started": _notice_started, "ready": _notice_ready}


_INFO_RESULTS = frozenset({"ok", "no_update", "not_found", "not_configured", "off", "format", "skip", "resume"})


def _log_result(code: str, target: str | None, *, status: int | None = None, reason: str | None = None) -> None:
    level = logging.INFO if code in _INFO_RESULTS else logging.WARNING
    logger.log(
        level,
        "업데이트 확인 (step=check result=%s current=%s target=%s status=%s reason=%s)",
        code, __version__, target or "-", status if status is not None else "-", reason or "-",
    )


def _checker_loop() -> None:
    time.sleep(FIRST_CHECK_DELAY_SECONDS)
    while True:
        try:
            check_once()
        except Exception as exc:  # 확인 스레드는 앱을 죽이지 않는다
            logger.warning("업데이트 확인 실패 (step=check reason=%s)", type(exc).__name__)
        time.sleep(CHECK_INTERVAL_SECONDS)


def start_checker() -> threading.Thread | None:
    """창이 뜬 뒤 부른다. 윈도우 설치본·켬일 때만 데몬 스레드를 띄운다(결정 1-1·1-4·7-2)."""
    if not enabled_here():
        return None
    try:
        if not config.auto_update():
            return None
    except config.BootSettingsError:
        return None
    thread = threading.Thread(target=_checker_loop, name="update-check", daemon=True)
    thread.start()
    return thread


def check_on_failure() -> None:
    """기동 실패 상자를 닫은 뒤 확인 한 번(결정 3-9). 간격을 무시하고 전체 60초까지만 기다린다."""
    if not enabled_here():
        return
    try:
        if not config.auto_update():
            return
    except config.BootSettingsError:
        return  # 끄기 여부를 알 수 없다 — 꺼진 동안 0건이 먼저다

    def run() -> None:
        try:
            check_once(force=True)
        except Exception as exc:
            logger.warning("업데이트 확인 실패 (step=check reason=%s)", type(exc).__name__)

    thread = threading.Thread(target=run, name="update-check-failure", daemon=True)
    thread.start()
    thread.join(FAILURE_CHECK_TIMEOUT_SECONDS)


# ── 다음 기동: 성공 판정·적용 판정 ───────────────────────────────────────────


def settle_previous() -> None:
    """앞선 적용의 성공 판정 — 자기 판 번호가 대상 판이면 성공(결정 5-2). 적용 판정보다 먼저 돈다."""
    if not enabled_here():
        return
    state = load_state()
    applying = state.pop("applying", None)
    if applying is None:
        return
    version = applying["version"]
    if version == __version__:
        _discard_pending(state)
        state.get("failures", {}).pop(version, None)
        logger.info("업데이트 적용 성공 (step=result result=ok current=%s)", __version__)
    else:
        count = _count_failure(state, version)
        logger.warning(
            "업데이트 적용 실패 (step=result result=failed current=%s target=%s failures=%s)",
            __version__, version, count,
        )
    save_state(state)


def pending_apply() -> Plan | None:
    """이번 기동에 깔 설치기가 있으면 :class:`Plan`(결정 3-1의 3단계). 하나라도 어긋나면 `None`.

    상태 파일의 `version`·`file` 칸은 믿지 않는다 — 적어 둔 판 정보 원문·서명을 다시 검증하고, 설치기
    파일의 크기·해시를 다시 계산한 뒤 재검증한 판 정보에서 판과 이름을 읽는다(결정 6-4).
    """
    if not enabled_here():
        return None
    if config.auto_update_invalid():
        logger.warning("자동 업데이트 설정 값이 잘못되어 끔으로 봄 (step=apply)")
    state = load_state()
    pending = state.get("pending")
    if not config.auto_update():
        if pending is not None or any(config.UPDATE_DIR.glob("*.exe")):
            _discard_pending(state)  # 끄는 사람은 판이 바뀌지 않기를 바란다(결정 7-3)
            save_state(state)
        return None
    if pending is None:
        return None
    channel = read_channel()
    try:
        info_bytes = base64.b64decode(pending["info"], validate=True)
        info = verify_info(info_bytes, pending["sig"].encode("ascii"), channel=channel,
                           keys=TRUSTED_KEYS.get(channel, {}))
        path = config.UPDATE_DIR / info["file"]
        verify_file(path, info["size"], info["sha256"])
    except (UpdateError, binascii.Error, ValueError) as exc:
        code = exc.code if isinstance(exc, UpdateError) else "shape"
        failed = pending["version"] if _VERSION_RE.fullmatch(pending["version"]) else None
        _discard_pending(state)
        if failed is not None:
            _count_failure(state, failed)
        save_state(state)
        logger.warning("업데이트 재검증 실패 (step=verify result=%s current=%s)", code, __version__)
        return None
    version = info["version"]
    if not is_newer(version, __version__) or _blocked(state.get("failures", {}), version):
        _discard_pending(state)
        save_state(state)
        return None
    return Plan(version=version, path=path)


def mark_applying(version: str) -> bool:
    """적용 시작을 적는다(결정 3-1의 4단계). 쓰지 못하면 `False` — 성공 판정의 근거 없이 깔지 않는다."""
    state = load_state()
    state["applying"] = {"version": version, "at": _now_iso()}
    try:
        save_state(state)
    except OSError as exc:
        logger.warning("업데이트 적용 기록 실패 (step=apply reason=%s)", type(exc).__name__)
        return False
    logger.info("업데이트 적용 시작 (step=apply current=%s target=%s)", __version__, version)
    return True


def cancel_applying() -> None:
    """설치기를 띄우기 전에 넘기기를 접었다. 실패로 세지 않고 적용 기록만 지운다."""
    state = load_state()
    if state.pop("applying", None) is not None:
        save_state(state)


def record_spawn_failure(version: str, reason: str = "-") -> None:
    """설치기를 띄우지 못했다(결정 3-1의 8단계). 실패 1을 세고 적용 기록을 지운다."""
    state = load_state()
    state.pop("applying", None)
    count = _count_failure(state, version)
    save_state(state)
    logger.warning(
        "업데이트 적용 실패 (step=apply result=spawn target=%s failures=%s reason=%s)", version, count, reason
    )


def installer_args(executable: str) -> list[str]:
    """적용 모드 설치기 인자(결정 4-3) — 상수 목록과 앱이 만든 두 경로뿐이다."""
    return [
        "/SILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART",
        "/SP-",
        "/NOCLOSEAPPLICATIONS",
        "/NORESTARTAPPLICATIONS",
        f"/LOG={config.UPDATE_DIR / _INSTALL_LOG_NAME}",
        "/YRXAPPLY=1",
        f"/YRXEXE={executable}",
    ]


def failed_notice() -> bool:
    """설정 화면의 "최근 업데이트를 설치하지 못했습니다" 한 줄을 보일지(결정 5-4)."""
    failures = load_state().get("failures", {})
    return any(
        count >= MAX_APPLY_FAILURES and is_newer(version, __version__) for version, count in failures.items()
    )
