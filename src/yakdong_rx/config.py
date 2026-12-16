"""부트 설정과 코드 상수, 그리고 사용자가 지정한 경로의 검증.

설정은 두 층이다.

============  ======================================  ==========
층            자리                                    반영 시점
============  ======================================  ==========
부트 설정     자료 폴더 아래 파일 1개 (이 모듈)       재시작
앱 설정       DB 테이블 (``settings`` 모듈)           다음 요청
============  ======================================  ==========

부트 설정에 담는 것은 다섯뿐이다 — **DB 파일 위치·포트·백업 폴더·백업 보존 개수·자동 업데이트 켬/끔.**
DB 경로 자체를 DB에서 읽을 수 없고, 포트는 서버가 뜨기 전에 필요하며, 백업 폴더는
DB를 열지 못하는 상황에서도 알아야 회복이 되기 때문이다. 자동 업데이트는 DB를 열기 전에
적용을 판정해야 한다(ADR-006 7-1).

두 가지 규약이 이 모듈의 성질을 정한다.

1. **값은 전부 호출 시점에 읽는 함수다.** 모듈 전역에 굳히면 설정 화면에서 고친 값이
   재시작 전까지 반영되지 않는다. 코드 상수(구조적으로 고정된 것)만 대문자 전역이다.
2. **``값 or 기본값``을 쓰지 않는다.** 기본값을 고를지는 **키 부재**로만 판단한다.
   빈 문자열과 ``0``은 부재가 아니라 잘못된 값이고, 그 자리에서 예외를 낸다 —
   ``or``는 사람이 일부러 넣은 ``0``을 조용히 기본값으로 바꾼다.

``HOST``와 허용 호스트 목록은 어느 층에도 넣지 않는다. 설정으로 빼는 순간 인증 없는
의무기록 화면이 외부에 열리는 경로가 생긴다.
"""
from __future__ import annotations

import json
import os
import sys
import zipfile
from pathlib import Path

# ── 코드 상수 ────────────────────────────────────────────────────────────────
# 설정으로 빼지 않는다. 구조에서 유도되거나(SCHEMA_PATH), 설정으로 빼면
# 위험하거나(HOST·ALLOWED_HOSTS), 사용자가 알 필요가 없는 것(STAGING_DIR)이다.

#: 설치본(PyInstaller 묶음)으로 돌고 있는가. 개발·시험용 통로(환경 변수)는 이것이
#: 거짓일 때만 연다 — 설치본에서 환경 변수 하나로 DB 위치·토큰이 바뀌는 길을 만들지 않는다.
FROZEN: bool = bool(getattr(sys, "frozen", False))

#: 바인드 주소. **`127.0.0.1` 고정이다.** 인증이 없는 의무기록 화면이므로 외부 노출
#: 경로를 만들지 않는다. 설정 항목으로 만들지 않는다.
HOST = "127.0.0.1"

#: Host 헤더 허용목록. ``HOST``와 한 몸이다 — DNS 리바인딩 방어가 여기 걸린다.
#: ``*``를 넣지 않는다(검사가 통째로 꺼진다).
ALLOWED_HOSTS: tuple[str, ...] = ("localhost", "127.0.0.1")

def _resolve_app_dir() -> Path:
    """자료 폴더 자리(ADR-002 6-1, ADR-004 8-6). 윈도우·맥 분기는 이 함수 한 곳에만 둔다.

    - 개발·시험(묶음 아님)에서 ``YAKDONG_RX_HOME``이 있으면 그 폴더.
    - 윈도우: ``%LOCALAPPDATA%\\yakdong-rx``. ``LOCALAPPDATA``가 없으면 ``KeyError``로
      기동을 멈춘다 — 홈 폴더로 조용히 떨어지면 다른 자리에 빈 DB가 생긴다.
    - 그 밖(맥): ``~/.yakdong-rx``.
    - **묶지 않은 실행은 위 자리 이름에 ``-dev``를 붙인다.** 같은 기계에 실사용 자료가 있을 때
      개발 실행·시험이 기본값으로 그 폴더를 열지 않게 한다. 설치본의 자리는 바뀌지 않는다.
    """
    if not FROZEN:
        override = os.environ.get("YAKDONG_RX_HOME")
        if override:
            return Path(override)
    suffix = "" if FROZEN else "-dev"
    if sys.platform == "win32":
        return Path(os.environ["LOCALAPPDATA"]) / f"yakdong-rx{suffix}"
    return Path.home() / f".yakdong-rx{suffix}"


def dev_token() -> str | None:
    """개발 실행·E2E의 서버 토큰(``YAKDONG_RX_DEV_TOKEN``). **설치본에서는 언제나 ``None``이다.**

    설치본의 토큰은 실행기가 기동마다 새로 만들어 프로세스 밖으로 내보내지 않는다(ADR-002
    4-3·4-5). 환경 변수로 토큰을 바꾸는 통로는 묶음이 아닐 때만 연다.
    """
    if FROZEN:
        return None
    return os.environ.get("YAKDONG_RX_DEV_TOKEN") or None


#: 앱이 자기 파일을 두는 자리. **이 폴더만은 앱이 스스로 만든다** — 코드가 정한
#: 경로라 오타가 없다. 사용자가 지정한 폴더는 없으면 만들지 않고 거절한다.
APP_DIR = _resolve_app_dir()

#: 로그 폴더(ADR-002 6-4).
LOG_DIR = APP_DIR / "logs"

#: 오류 보고 파일 자리(003-N10). 앱이 만든 파일만 놓이고, 앱은 이 파일을 어디로도 보내지 않는다.
REPORT_DIR = APP_DIR / "reports"

#: 처방 DB 구조. 패키지 안에 둔다 — 설치본에는 저장소 루트가 없다(ADR-002 6-3).
SCHEMA_PATH = Path(__file__).resolve().parent / "resources" / "schema.sql"

#: 발행 중간 파일 자리.
STAGING_DIR = APP_DIR / "staging"

#: 발행물 저장 폴더의 앱 기본값. ``app_setting.export_dir``가 ``NULL``이면 이 자리다.
DEFAULT_EXPORT_DIR = APP_DIR / "exports"

#: 창을 닫을 때의 위치·크기. 다음 실행 때 그 자리에 연다(``desktop``만 읽고 쓴다).
WINDOW_STATE_PATH = APP_DIR / "window.json"

#: 자동 업데이트가 받아 둔 설치기·상태 파일 자리(ADR-006 2-1). 앱이 쓰고 설치기는 이 자리를 모른다
#: (적용 때 명령행 ``/LOG=`` 값 하나만 받는다). 윈도우 설치본에서만 쓰인다.
UPDATE_DIR = APP_DIR / "update"

#: 맥 단일 실행의 잠금 파일(ADR-004 8-5). 첫 실행이 배타 잠금을 쥐고, 창이 떠 있는 동안
#: 자기 프로세스 번호를 적어 둔다(``desktop``만 읽고 쓴다). 윈도우는 뮤텍스라 이 파일을 쓰지 않는다.
INSTANCE_LOCK_PATH = APP_DIR / "instance.lock"

#: 함께 배포하는 빈 서식. 서식 파일 변경은 막혀 있어 발행은 언제나 이 파일을 쓴다
#: (``app_setting.template_path``에 예전 값이 남아 있어도 읽지 않는다).
#: (파일 자체는 발행 노드가 넣는다 — 이 모듈은 자리만 안다.)
BUNDLED_TEMPLATE_PATH = Path(__file__).resolve().parent / "resources" / "처방전.xlsx"

#: 기본 서식 자료 파일(ADR-008 1-1). **고정 목록이다** — 폴더를 훑지 않는다. 순서가 지문의 일부다.
#: 파일을 넣을 때 윈도우 빌드의 필수 파일 목록과 ``tests/test_config.py``의 자원 경로 시험을 같은 커밋에서 고친다.
BUILTIN_FORMULA_FILES: tuple[Path, ...] = (
    Path(__file__).resolve().parent / "resources" / "builtin_formulas" / "donguibogam.json",
    Path(__file__).resolve().parent / "resources" / "builtin_formulas" / "dongui_suse_bowon.json",
    Path(__file__).resolve().parent / "resources" / "builtin_formulas" / "shanghan_jingui.json",
)

#: 서식 xlsx가 갖고 있어야 하는 zip 항목. 좌표가 맞는지는 확인할 수 없고(좌표는
#: 코드에 있다), 확인할 수 있는 것은 "엑셀 통합문서이고 첫 시트가 있다"까지다.
_REQUIRED_TEMPLATE_PARTS: tuple[str, ...] = ("xl/workbook.xml", "xl/worksheets/sheet1.xml")

# ── 부트 설정 ────────────────────────────────────────────────────────────────

_KEY_DB_PATH = "db_path"
_KEY_PORT = "port"
_KEY_BACKUP_DIR = "backup_dir"
_KEY_BACKUP_KEEP = "backup_keep"
_KEY_AUTO_UPDATE = "auto_update"


class BootSettingsError(Exception):
    """부트 설정 파일을 읽을 수 없거나, 담긴 값이 쓸 수 없는 값이다.

    메시지에는 키 이름과 사유만 담는다 — 사용자가 손으로 고치는 파일이라 무엇이
    잘못됐는지 알려야 하고, 그 내용에 환자 정보가 섞일 자리는 없다.
    """


def boot_settings_path() -> Path:
    """부트 설정 파일의 자리."""
    return APP_DIR / "settings.json"


def _load_boot_settings() -> dict:
    """부트 설정 파일을 읽는다. 파일이 없으면 빈 표다(전 항목이 기본값이라는 뜻).

    파일이 있는데 JSON이 아니거나 표가 아니면 **거절한다.** 사람이 손으로 고치는
    파일이므로 깨진 파일은 실재하고, 조용히 기본값으로 떨어지면 사용자가 지정한 DB
    위치가 무시된 채 빈 DB가 새로 생긴다 — 이 앱에서 가장 무서운 화면이다.
    """
    path = boot_settings_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BootSettingsError(f"부트 설정 파일을 읽을 수 없습니다: {type(exc).__name__}") from exc
    if not isinstance(data, dict):
        raise BootSettingsError("부트 설정 파일의 내용이 표(JSON object)가 아닙니다")
    return data


def _boot_str(data: dict, key: str) -> str:
    """부트 설정에서 문자열 값을 꺼낸다. 호출자가 **키가 있는 것을 확인한 뒤** 부른다."""
    value = data[key]
    if not isinstance(value, str):
        raise BootSettingsError(f"부트 설정 {key}: 문자열이어야 합니다")
    if not value.strip():
        # 빈 값은 "미설정"이 아니다. 키를 지운 것과 빈 문자열을 넣은 것을 구분한다.
        raise BootSettingsError(f"부트 설정 {key}: 비어 있습니다")
    return value


def _boot_int(data: dict, key: str, minimum: int, maximum: int) -> int:
    """부트 설정에서 정수 값을 꺼낸다. 호출자가 **키가 있는 것을 확인한 뒤** 부른다.

    범위를 벗어나면 거절한다 — ``0``을 조용히 기본값으로 바꾸지 않는다.
    ``bool``을 정수로 받지 않는다(파이썬에서 ``True``는 ``1``이라 그냥 두면 샌다).
    """
    value = data[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise BootSettingsError(f"부트 설정 {key}: 정수여야 합니다")
    if not minimum <= value <= maximum:
        raise BootSettingsError(f"부트 설정 {key}: {minimum}~{maximum} 범위여야 합니다")
    return value


def db_path() -> Path:
    """처방 DB 파일의 자리."""
    data = _load_boot_settings()
    if _KEY_DB_PATH not in data:
        return APP_DIR / "prescriptions.db"
    return Path(_boot_str(data, _KEY_DB_PATH))


def port() -> int | None:
    """서버 포트. **키가 없으면 ``None`` — 운영체제가 고르는 임의 포트다**(ADR-002 4-2).

    키가 있으면 그 포트를 쓰고, 이미 쓰이고 있으면 실행기가 기동 실패로 다룬다.
    """
    data = _load_boot_settings()
    if _KEY_PORT not in data:
        return None
    return _boot_int(data, _KEY_PORT, 1, 65535)


def backup_dir() -> Path:
    """백업을 두는 폴더."""
    data = _load_boot_settings()
    if _KEY_BACKUP_DIR not in data:
        return APP_DIR / "backups"
    return Path(_boot_str(data, _KEY_BACKUP_DIR))


def backup_keep() -> int:
    """라벨별 백업 보존 개수.

    ``0``을 1로 끌어올리지 않고 **거절한다.** 0이면 방금 만든 백업까지 회전 대상이
    되어 실질적으로 백업이 사라지는데, 그것을 조용히 고쳐 주면 사용자는 자기가 0을
    넣은 줄 모른 채 다른 값이 적용된 상태로 쓴다.
    """
    data = _load_boot_settings()
    if _KEY_BACKUP_KEEP not in data:
        return 30
    return _boot_int(data, _KEY_BACKUP_KEEP, 1, 10_000)


def auto_update() -> bool:
    """자동 업데이트 켬/끔(ADR-006 7-1). **키가 없으면 켬**(기본값)이다.

    참·거짓이 아닌 값은 부트 설정 전체를 거절하지 않고 **끔으로 본다** — 켬으로 보면 "꺼진 동안 접속 0건"이
    깨지고, 거절하면 업데이트 칸 하나 때문에 진료가 막힌다. 확인 스레드가 확인 직전마다 다시 읽는다.
    """
    data = _load_boot_settings()
    if _KEY_AUTO_UPDATE not in data:
        return True
    return data[_KEY_AUTO_UPDATE] is True


def auto_update_invalid() -> bool:
    """자동 업데이트 칸에 참·거짓이 아닌 값이 들어 있는가(설정 화면 안내·경고 한 줄용)."""
    data = _load_boot_settings()
    return _KEY_AUTO_UPDATE in data and not isinstance(data[_KEY_AUTO_UPDATE], bool)


# ── 사용자가 지정하는 경로의 검증 ────────────────────────────────────────────
# 이 앱은 `127.0.0.1` 바인드에 단일 사용자이므로 검증의 목적은 권한 상승 방어가
# 아니라 **오타 방어**다. 셋 다 저장 시점에 돌고, 통과하면 절대경로로 정규화해
# 돌려준다 — 상대경로는 서버를 어디서 띄웠는지에 따라 다른 곳을 가리킨다.
# 경로 문자열을 운영체제 명령에 넘기지 않는다(전부 표준 경로 API다).


class PathValidationError(Exception):
    """사용자가 지정한 경로를 쓸 수 없다. 메시지는 화면의 그 칸에 그대로 보인다."""


def validate_dir(value: Path | str) -> Path:
    """폴더의 존재와 쓰기 가능을 확인하고 절대경로로 정규화해 돌려준다.

    **없으면 만들지 않고 거절한다.** 오타로 새 폴더를 파면 발행물이 사용자가 보지
    않는 곳에 쌓이거나, 백업이 엉뚱한 자리에 생겨 회복 시점에야 없다는 것이 드러난다.
    앱이 정한 기본 경로(``APP_DIR`` 아래)만은 예외이고, 그 자리는 코드가 정했으므로
    오타가 없어 앱이 첫 실행 때 만든다.
    """
    path = Path(value).expanduser()
    if not str(path).strip():
        raise PathValidationError("폴더 경로가 비어 있습니다")
    if not path.exists():
        raise PathValidationError("폴더가 없습니다. 폴더를 먼저 만든 뒤 지정해 주세요")
    if not path.is_dir():
        raise PathValidationError("폴더가 아닙니다")
    if not os.access(path, os.W_OK | os.X_OK):
        raise PathValidationError("폴더에 쓸 수 없습니다")
    return path.resolve()


def validate_template_path(value: Path | str) -> Path:
    """서식 xlsx가 읽을 수 있는 엑셀 통합문서인지 확인하고 절대경로로 돌려준다.

    존재·읽기 가능에 더해 **zip으로 열리고 필요한 시트가 있는지** 본다. 확장자만
    보면 이름만 바꾼 파일이 통과하고, 그 사실은 발행 시점에야 드러난다.

    **좌표가 맞는 서식인지는 확인할 수 없다.** 좌표는 코드에 있고, 다른 서식을
    꽂으면 값이 엉뚱한 칸에 조용히 찍힌다 — 이 함수가 막는 것은 거기까지다.
    """
    path = Path(value).expanduser()
    if not str(path).strip():
        raise PathValidationError("서식 파일 경로가 비어 있습니다")
    if not path.exists():
        raise PathValidationError("서식 파일이 없습니다")
    if not path.is_file():
        raise PathValidationError("서식 파일이 파일이 아닙니다")
    if not os.access(path, os.R_OK):
        raise PathValidationError("서식 파일을 읽을 수 없습니다")
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
    except (OSError, zipfile.BadZipFile) as exc:
        raise PathValidationError("엑셀 파일(xlsx)이 아닙니다") from exc
    missing = [part for part in _REQUIRED_TEMPLATE_PARTS if part not in names]
    if missing:
        raise PathValidationError("엑셀 파일이지만 처방전 시트가 없습니다")
    return path.resolve()


def validate_db_path(value: Path | str) -> Path:
    """DB 파일 자리를 확인하고 절대경로로 정규화해 돌려준다.

    파일이 아직 없어도 통과한다 — **없는 것이 정상 상태의 하나다**(그 자리에 새 DB를
    만든다는 것을 화면이 사용자에게 명시하고 확인을 받는다). 다만 **놓일 폴더는
    존재하고 쓰기 가능해야 한다.** 이미 파일이 있으면 스키마·버전 검사는
    ``db.open_or_die``가 맡는다 — 이 모듈은 DB를 열지 않는다.
    """
    path = Path(value).expanduser()
    if not str(path).strip():
        raise PathValidationError("DB 파일 경로가 비어 있습니다")
    if path.is_dir():
        raise PathValidationError("폴더가 아니라 DB 파일 이름까지 지정해 주세요")
    validate_dir(path.parent)
    return path.resolve()
