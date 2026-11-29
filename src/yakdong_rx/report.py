"""오류 보고 파일 — 만든이에게 보낼 글자 파일 하나를 이 컴퓨터에 만든다(003-N10).

**파일에 넣는 것은 아래 ``INCLUDED``의 넷뿐이다.** 환자 이름·차트번호·처방 내용·파일 이름·
폴더 경로가 실릴 자리를 만들지 않는다.

- 오류는 로그에서 **예외 줄**(``logsetup.SafeFormatter``가 쓴 ``종류 at 파일:줄 <- …``)만 골라
  옮긴다. 로그 문구(``%(message)s``)는 옮기지 않는다 — 로그 규칙이 이름을 막지만, 보고 파일은 그
  규칙이 어긋난 날에도 새지 않아야 한다.
- 설정값은 숫자·켜고 끔·이름 형식·약종만 옮기고, 경로 칸은 "기본값인가"만 적는다.

``INCLUDED``·``EXCLUDED``는 설정 화면 카드가 그대로 받아 보인다 — 카드 문구와 파일 내용이
한 곳에서 나온다(사양서 6절).
"""
from __future__ import annotations

import platform
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from yakdong_rx import __version__, config, db, logsetup, numfmt, opener, settings

INCLUDED: tuple[str, ...] = (
    "앱 판 번호",
    "운영체제 판",
    "최근 오류의 종류와 난 자리",
    "설정값(폴더 경로 제외)",
)
EXCLUDED: tuple[str, ...] = (
    "환자 이름·차트번호",
    "처방 내용",
    "파일 이름과 폴더 경로",
)


@dataclass(frozen=True)
class Channel:
    """신고 창구 하나. 화면은 ``key``로만 고르고, 여는 주소는 이 표의 값뿐이다(DEV_PLAN-011 011-N7)."""

    key: str
    label: str
    url: str
    note: str


#: 신고 창구 — 설정 화면 오류 보고 카드가 보이고 브라우저로 연다. 주소를 요청으로 받지 않는다.
#: 계정 없이 쓰는 구글 폼을 앞에 둔다 — 소개 웹페이지의 신고 칸과 같은 순서다.
CHANNELS: tuple[Channel, ...] = (
    Channel(
        key="google-form",
        label="구글 폼",
        url="https://forms.gle/r485UfVgujQwkupRA",
        note="계정 없이 보낼 수 있습니다. 만든 사람이 읽고, 응답은 Google 서버에 저장됩니다.",
    ),
    Channel(
        key="github",
        label="GitHub 게시판",
        url="https://github.com/klarjk/yakdong-rx/issues/new/choose",
        note="GitHub 계정이 있어야 글을 쓸 수 있습니다.",
    ),
)

#: 옮길 최근 오류 개수.
_MAX_ERRORS = 20

#: 로그 기록 머리 — ``2026-11-19 18:00:01,123 ERROR yakdong_rx.publish: …``. 문구는 잡지 않는다.
_RECORD_HEAD = re.compile(
    r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),\d+ ([A-Z]+) ([A-Za-z0-9_.]+): "
)
#: 예외 줄 — 종류와 ``파일:줄`` 사슬만으로 된 줄. 다른 글자가 하나라도 섞이면 옮기지 않는다.
_EXCEPTION_LINE = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_.]* at (?:\?|[A-Za-z0-9_.<>-]+:\d+(?: <- [A-Za-z0-9_.<>-]+:\d+)*)$"
)


#: 파일 이름 형식의 자리표시(``{날짜}`` 등). 화면이 쓰는 자리표시는 짧은 한글 낱말뿐이다.
_PLACEHOLDER = re.compile(r"\{[가-힣]{1,8}\}")


class ReportFailed(Exception):
    """보고 파일을 만들지 못했다. 메시지는 화면에 그대로 보인다(경로를 싣지 않는다)."""


@dataclass(frozen=True)
class Made:
    file_name: str


def _log_files() -> list[Path]:
    """앱 로그를 오래된 것부터. 회전 파일(``app.log.3`` … ``app.log.1``) 다음에 지금 파일."""
    base = config.LOG_DIR / logsetup.LOG_FILE_NAME
    rotated = [base.with_name(f"{base.name}.{n}") for n in (3, 2, 1)]
    return [path for path in [*rotated, base] if path.is_file()]


def recent_errors(limit: int = _MAX_ERRORS) -> list[str]:
    """로그의 예외 줄을 ``때 로거: 종류 at 자리`` 모양으로, 최근 ``limit``개."""
    found: list[str] = []
    for path in _log_files():
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        head: re.Match[str] | None = None
        for line in text.splitlines():
            match = _RECORD_HEAD.match(line)
            if match is not None:
                head = match
                continue
            # 예외 줄은 기록 머리 바로 다음 줄 하나만 인정한다 — 문구가 여러 줄로 번진 기록의 꼬리는 받지 않는다.
            if head is not None and _EXCEPTION_LINE.match(line):
                found.append(f"{head.group(1)} {head.group(3)}: {line}")
            head = None
    return found[-limit:]


def _yes_no(value: bool) -> str:
    return "예" if value else "아니오"


def _setting_lines() -> list[str]:
    with db.connect() as conn:
        snap = settings.load_snapshot(conn)
        kinds = settings.medicine_kinds(conn)
    boot = settings.boot_view()
    lines = [
        f"환산 1돈 (g): {numfmt.format_exact(snap.don_to_gram)}",
        f"총물량 첫째 줄 계수·상수: {numfmt.format_exact(snap.liquid1_coef)} · {numfmt.format_exact(snap.liquid1_const)}",
        f"총물량 둘째 줄 계수·상수: {numfmt.format_exact(snap.liquid2_coef)} · {numfmt.format_exact(snap.liquid2_const)}",
        f"둘째 줄도 쓰기: {_yes_no(snap.liquid2_enabled)}",
        f"총물량 자동 계산: {_yes_no(snap.auto_calc_default)}",
        f"결제일·결제수단 인쇄: {_yes_no(snap.payment_print)}",
        f"흑백 인쇄 모드: {_yes_no(snap.mono_print)}",
        # 형식의 자리표시 순서만 옮긴다 — 사이에 친 글자(병원 이름 등)는 옮기지 않는다.
        f"파일 이름 형식의 자리표시: {' '.join(_PLACEHOLDER.findall(snap.name_format)) or '(없음)'}",
        f"발행 폴더 기본값 사용: {_yes_no(snap.export_dir is None)}",
        f"서식 기본값 사용: {_yes_no(snap.template_path is None)}",
        f"백업 폴더 기본값 사용: {_yes_no(boot.backup_dir_is_default)}",
        f"백업 보존 개수: {boot.backup_keep}",
        f"포트: {'기동마다 고름' if boot.port is None else boot.port}",
    ]
    for kind in kinds:
        lines.append(
            # 약종 이름은 사람이 친 글자라 옮기지 않고 있고 없음만 적는다.
            f"약종 {kind.slot}: {'이름 있음' if kind.name else '비어 있음'} · 첩수 {numfmt.format_exact(kind.chub_count)}"
            f" · 용량 cc {numfmt.format_exact(kind.dose_cc)} · 포수 {numfmt.format_exact(kind.po_count)}"
        )
    return lines


def _setting_lines_or_note() -> list[str]:
    """설정을 못 읽는 날(DB 잠김·부트 설정 깨짐)에도 나머지 절로 보고 파일을 만든다 — 그날 쓰는 기능이다."""
    try:
        return _setting_lines()
    except Exception as exc:  # noqa: BLE001 - 무엇이 깨졌든 이 절만 비운다. 메시지는 싣지 않는다
        return [f"(읽지 못함 — {type(exc).__name__})"]


def render(now: datetime) -> str:
    """보고 파일의 글자 전부."""
    errors = recent_errors()
    parts = [
        "약동 오류 보고",
        f"만든 때: {now:%Y-%m-%d %H:%M:%S}",
        "",
        "[이 파일에 들어 있는 것]",
        *(f"- {item}" for item in INCLUDED),
        "",
        "[이 파일에 들어 있지 않은 것]",
        *(f"- {item}" for item in EXCLUDED),
        "",
        f"[{INCLUDED[0]}]",
        __version__,
        "",
        f"[{INCLUDED[1]}]",
        platform.platform(terse=True),
        "",
        f"[{INCLUDED[2]}]",
        *(errors or ["(없음)"]),
        "",
        f"[{INCLUDED[3]}]",
        *_setting_lines_or_note(),
        "",
    ]
    return "\n".join(parts)


def make(now: datetime | None = None) -> Made:
    """``config.REPORT_DIR``에 보고 파일을 새로 만든다. 같은 이름이 있으면 덮지 않는다."""
    stamp = now or datetime.now()
    name = f"error-report-{stamp:%Y%m%d-%H%M%S}.txt"
    target = config.REPORT_DIR / name
    content = render(stamp)
    try:
        config.REPORT_DIR.mkdir(parents=True, exist_ok=True)
        # 배타 생성 — 있는 파일·심볼릭 링크를 덮거나 따라가지 않는다. BOM은 윈도우 옛 메모장 몫이다.
        handle = open(target, "x", encoding="utf-8-sig", newline="\r\n")
    except FileExistsError:
        raise ReportFailed("같은 이름의 파일이 있습니다 — 잠시 뒤 다시 눌러 주세요.") from None
    except OSError:
        raise ReportFailed("보고 폴더에 쓰지 못했습니다.") from None
    try:
        with handle:
            handle.write(content)
    except OSError:
        # 반쪽 파일을 남기지 않는다 — 사용자가 그대로 보낼 파일이다.
        target.unlink(missing_ok=True)
        raise ReportFailed("보고 폴더에 쓰지 못했습니다.") from None
    return Made(file_name=name)


def open_folder() -> bool:
    """보고 폴더를 연다. 서버가 정한 자리만 연다. 열기를 넘겼으면 참."""
    if not config.REPORT_DIR.is_dir():
        return False
    try:
        opener.open_path(config.REPORT_DIR)
    except Exception:  # noqa: BLE001 - 열기 실패는 종류를 가리지 않고 "열기만 실패"다
        return False
    return True


def open_channel(key: str) -> bool | None:
    """신고 창구 ``key``의 고정 주소를 브라우저에 넘긴다. 없는 창구면 ``None``, 넘겼으면 참."""
    channel = next((c for c in CHANNELS if c.key == key), None)
    if channel is None:
        return None
    try:
        return opener.open_url(channel.url)
    except Exception:  # noqa: BLE001 - 열기 실패는 종류를 가리지 않고 "열기만 실패"다
        return False
