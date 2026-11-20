"""처방 발행 — 파일 이름 정하기·저장 폴더·발행·장부 기록·열기(001-N7, ADR-002 7-1).

``export``는 대상 경로를 받아 그 자리에 xlsx를 놓는 일만 한다. 어디에 어떤 이름으로 놓을지,
놓은 뒤 무엇을 할지는 이 모듈이 정한다.

- **저장 위치는 설정의 발행물 저장 폴더 바로 아래다.** 발행 위치 자리(ADR-004 결정 12)가 등록돼
  있으면 그 아래 한 단계 하위 폴더이고, 폴더 이름·파일 이름 줄기·겹침 번호 범위를 확장이 정한다.
  본체는 그 이름을 :func:`check_name`으로 검사해 **고치지 않고 거절**하고, 한 단계만 만들고, 놓는다.
- **덮어쓰기 경로가 없다.** 이름이 겹치면 ``-2``·``-3``…(발행 위치가 있으면 그 범위)을 붙여 다시
  놓고, 같은 처방을 다시 발행해도 새 파일을 만든다. 겹침은 ``export.ExportTargetExists``로만
  가른다(문구 비교 금지).
- **여는 경로는 서버가 만든 경로뿐이다.** 화면이 보낸 경로를 여는 함수를 두지 않는다.
- **로그에 파일 이름·경로를 남기지 않는다** — 파일 이름에 환자 이름이 들어 있다. 예외는 종류만.
"""
from __future__ import annotations

import logging
import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from yakdong_rx import config, export, opener, textnorm
from yakdong_rx import extension as ext
from yakdong_rx.settings import NAME_PLACEHOLDERS, Settings

logger = logging.getLogger(__name__)

# 발행 파일 이름 형식은 설정(`app_setting.name_format`)에 있다. 기본값은 스키마 `DEFAULT`에만 둔다.

#: 겹침 번호의 상한. 같은 이름 100개는 정상 사용에서 나오지 않는다(ADR-002 7-1).
MAX_SUFFIX = 99

#: 파일 이름(확장자·겹침 번호 앞)의 글자 수 상한. 윈도우의 경로 260자 한도 안에 저장 폴더 경로가
#: 들어갈 자리를 남긴다 — 이름에 긴 메모가 들어가도 쓰기가 경로 길이로 실패하지 않게 한다.
MAX_STEM = 100

# 윈도우가 파일 이름에 허용하지 않는 문자와 제어문자. 맥에서도 같은 규칙을 쓴다 — 배포 대상이
# 윈도우라 개발 기계에서만 통하는 이름을 만들지 않는다.
_UNSAFE_NAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]')

# 윈도우 예약 장치 이름. 확장자를 붙여도(`CON.xlsx`) 대소문자를 바꿔도 장치로 열린다.
# `COM0`·`LPT0`과 위 첨자 숫자(`COM¹`), 콘솔 이름(`CONIN$`·`CONOUT$`)도 윈도우가 예약한다.
_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"{device}{digit}" for device in ("COM", "LPT") for digit in "0123456789¹²³"}
)


#: 발행 위치 자리의 겹침 번호 범위(결정 12-2).
PLACE_SUFFIX_LIMIT = 999

#: 발행 위치가 있는데 설정의 저장 폴더가 비었을 때의 경고(결정 12-4).
DEFAULT_DIR_WARNING = (
    "발행물 저장 폴더가 지정되지 않아 앱 기본 자리에 놓았습니다 — 설정에서 저장 폴더를 지정해 주세요"
)


class PublishRejected(Exception):
    """발행하지 않았다. 메시지는 화면 표시 전용이며 환자 정보·경로를 담지 않는다."""


def place_failed(reason: str) -> PublishRejected:
    """발행 위치를 정하지 못한 거절(결정 12-6). ``reason``에 경로·이름을 싣지 않는다."""
    return PublishRejected(f"발행 위치를 정하지 못해 발행하지 않았습니다 — {reason}")


def check_name(text: str, *, max_len: int = MAX_STEM) -> str | None:
    """폴더·파일 이름으로 쓸 수 없으면 사유 종류, 쓸 수 있으면 ``None``. **고치지 않는다**(결정 12-5).

    ``file_stem``과 같은 윈도우 규칙을 맥에서도 쓴다. 대조는 :func:`textnorm.nfc`를 지난 값으로 한다.
    """
    if not isinstance(text, str):
        return "type"
    name = textnorm.nfc(text)
    if not name:
        return "empty"
    if name.startswith("."):
        return "dot"  # `.`·`..`·숨김 이름
    if name[-1] in " .":
        return "edge"
    if _UNSAFE_NAME_RE.search(name):
        return "char"
    if name.split(".")[0].rstrip(" ").upper() in _RESERVED_NAMES:
        return "reserved"
    if len(name) > max_len:
        return "long"
    return None


def folder_names(base: Path) -> tuple[str, ...]:
    """저장 폴더 바로 아래 폴더 이름(파일·점 이름 제외, NFC, 이름순). 읽지 못하면 ``OSError``를 올린다(결정 12-3)."""
    with os.scandir(base) as entries:
        names = [
            textnorm.nfc(entry.name)
            for entry in entries
            if not entry.name.startswith(".") and entry.is_dir()
        ]
    return tuple(sorted(names))


def _subfolder(base: Path, folder: str) -> Path:
    """하위 폴더 한 단계를 찾거나 만든다. NFC로 같은 기존 폴더가 있으면 디스크의 그 이름을 쓴다(결정 12-4)."""
    try:
        with os.scandir(base) as entries:
            existing = next(
                (e.name for e in entries if textnorm.nfc(e.name) == folder and e.is_dir()), None
            )
    except OSError:
        raise PublishRejected(
            "발행물 저장 폴더를 찾지 못했습니다 — 설정의 저장 폴더를 확인해 주세요."
        ) from None
    sub = base / (existing or folder)
    # 담김 확인 — 하위 폴더가 밖을 가리키는 링크면 거절한다. 만들기보다 먼저 본다.
    resolved, home = sub.resolve(), base.resolve()
    if resolved != home and resolved.parent != home:
        logger.warning("발행 위치 거절 (reason=outside)")
        raise place_failed("하위 폴더가 저장 폴더 밖을 가리킵니다")
    if existing is None:
        try:
            # 한 단계만 — 저장 폴더가 없으면 실패하므로 상위 폴더가 새로 생기는 길이 없다.
            sub.mkdir(parents=False, exist_ok=True)
        except OSError as exc:
            logger.warning("발행 폴더 만들기 실패 (reason=%s)", type(exc).__name__)
            raise PublishRejected("발행 폴더를 만들지 못했습니다.") from None
    return sub


def _checked_placement(placement: ext.Placement) -> tuple[str, str, int, int]:
    """확장이 정한 자리를 검사한다. 고치지 않고 거절한다(결정 12-2·12-5)."""
    first, last = placement.suffix_from, placement.suffix_max
    if not all(isinstance(n, int) and not isinstance(n, bool) for n in (first, last)) or not (
        1 <= first <= last <= PLACE_SUFFIX_LIMIT
    ):
        logger.warning("발행 위치 거절 (reason=suffix)")
        raise place_failed("확장이 정한 겹침 번호 범위가 맞지 않습니다")
    reason = check_name(placement.folder) or check_name(placement.stem)
    if reason is None:
        stem = textnorm.nfc(placement.stem)
        # 겹침 번호를 붙인 최종 이름도 각각 본다. 길이는 줄기 상한에 번호·확장자 몫을 더한다.
        longest = MAX_STEM + len(f"-{PLACE_SUFFIX_LIMIT}.xlsx")
        reason = next(
            (r for n in _numbers(first, last) if (r := check_name(_candidate(stem, n), max_len=longest))),
            None,
        )
    if reason is not None:
        logger.warning("발행 위치 거절 (reason=%s)", reason)
        raise place_failed("확장이 정한 이름을 쓸 수 없습니다")
    return textnorm.nfc(placement.folder), textnorm.nfc(placement.stem), first, last


@dataclass(frozen=True)
class Published:
    file_name: str
    warnings: list[str]
    missing_highlights: int
    #: 연결 프로그램에 열기를 넘겼는지. 거짓이면 "발행은 됐고 열기만 실패"다.
    opened: bool


def file_stem(name_format: str, *, pres_date: date, chart_no: str, name: str) -> str:
    """형식 문자열의 자리표시를 채운 파일 이름(확장자 없음).

    ``str.format``을 쓰지 않는다 — 사용자가 바꾸는 형식 문자열이 속성 접근(``{0.__class__}``)
    자리가 되지 않게, 정해진 자리표시 셋만 글자 그대로 바꾼다. 경로 문자는 ``_``로 바꾸고,
    :data:`MAX_STEM`자로 자른 뒤 윈도우가 지워 버리는 끝의 점·공백을 걷는다. 윈도우 예약 이름
    (``CON``·``com1.x`` 등 첫 점 앞이 예약어)이면 앞에 ``_``를 붙인다.
    """
    date_token, chart_token, name_token = NAME_PLACEHOLDERS
    stem = (
        name_format.replace(date_token, pres_date.strftime("%y%m%d"))
        .replace(chart_token, chart_no)
        .replace(name_token, name)
    )
    # 자른 뒤에 끝을 걷는다 — 자른 자리가 점·공백이면 윈도우가 그것을 지워 다른 이름이 된다.
    stem = _UNSAFE_NAME_RE.sub("_", stem)[:MAX_STEM].rstrip(" .")
    # 다 걷어 내고 비면(이름이 `..` 등) 숨김 파일 `.xlsx`가 되지 않게 고정 이름을 쓴다.
    if not stem:
        return "처방전"
    if stem.split(".")[0].rstrip(" ").upper() in _RESERVED_NAMES:
        return "_" + stem
    return stem


def _candidate(stem: str, number: int | None) -> str:
    return f"{stem}.xlsx" if number is None else f"{stem}-{number}.xlsx"


def _numbers(first: int, last: int) -> list[int | None]:
    """겹침 번호 순서 — 번호 없는 이름 다음 ``first``…``last``(결정 12-2). 기본은 ``2``…:data:`MAX_SUFFIX`."""
    return [None, *range(first, last + 1)]


def export_dir(settings: Settings) -> Path:
    """발행물 저장 폴더. 설정이 비었으면 앱 기본 자리를 만들어 쓴다.

    사용자가 지정한 폴더는 만들지 않는다 — 없으면 ``export``가 "저장 폴더를 찾지 못했다"로
    거절한다(외장 디스크를 뺀 경우에 엉뚱한 자리에 새 폴더가 생기지 않게).
    """
    if settings.export_dir is not None:
        return settings.export_dir
    try:
        config.DEFAULT_EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    except OSError:
        raise PublishRejected("발행물 저장 폴더를 만들지 못했습니다.") from None
    return config.DEFAULT_EXPORT_DIR


def published_row(conn: sqlite3.Connection, prescription_id: int) -> sqlite3.Row:
    """발행할 처방 행. 없거나 지운 처방이면 거절한다."""
    row = conn.execute("SELECT * FROM prescription WHERE id = ?", (prescription_id,)).fetchone()
    if row is None:
        raise PublishRejected("발행할 처방을 찾지 못했습니다.")
    if row["deleted_at"] is not None:
        raise PublishRejected("지운 처방입니다 — 되돌리기 화면에서 되살린 뒤 발행해 주세요.")
    return row


def place_values(row: sqlite3.Row) -> tuple[str, str, date]:
    """발행 위치에 건네는 값 — 처방 행에 저장된 차트번호·이름·처방일(결정 12-1)."""
    return row["patient_no"], row["patient_name"], date.fromisoformat(row["date"])


def _open(path: Path) -> bool:
    try:
        opener.open_path(path)
    except Exception as exc:  # noqa: BLE001 - 열기 실패는 종류를 가리지 않고 "열기만 실패"다
        logger.warning("발행물 열기 실패 (reason=%s)", type(exc).__name__)
        return False
    return True


def publish(
    conn: sqlite3.Connection,
    prescription_id: int,
    settings: Settings,
    *,
    name_format: str,
    placement: ext.Placement | None = None,
    expect: tuple[str, str, date] | None = None,
) -> Published:
    """저장된 처방 1건을 발행하고 연결 프로그램으로 연다.

    발행하는 것은 **저장된 값**이다 — 화면의 편집 상태가 아니다. 지운 처방은 발행하지 않는다.

    ``placement``가 ``None``이면 저장 폴더 바로 아래 ``name_format`` 이름이다. 있으면 확장이 정한
    하위 폴더·줄기·겹침 범위를 쓰고, ``expect``(확장에 건넨 차트번호·이름·처방일)가 지금 행과
    다르면 거절한다(결정 12-7).
    """
    row = published_row(conn, prescription_id)
    if placement is not None and expect != place_values(row):
        raise PublishRejected("처방이 바뀌었습니다 — 다시 발행해 주세요.")
    items = conn.execute(
        "SELECT herb_name, processing, don, gram FROM prescription_item "
        "WHERE prescription_id = ? ORDER BY item_no, id",
        (prescription_id,),
    ).fetchall()

    # 서식 파일 변경은 막혀 있다 — 예전에 저장된 ``template_path``가 남아 있어도 기본 서식만 쓴다.
    template = config.BUNDLED_TEMPLATE_PATH
    notes: list[str] = []
    if placement is None:
        folder = export_dir(settings)
        stem = file_stem(
            name_format,
            pres_date=date.fromisoformat(row["date"]),
            chart_no=row["patient_no"],
            name=row["patient_name"],
        )
        numbers = _numbers(2, MAX_SUFFIX)
    else:
        # 검사가 폴더 만들기보다 먼저다 — 거절이면 파일·폴더·장부 어느 것도 바뀌지 않는다(결정 12-6).
        sub_name, stem, first, last = _checked_placement(placement)
        base = export_dir(settings)
        if settings.export_dir is None:
            notes.append(DEFAULT_DIR_WARNING)
        folder = _subfolder(base, sub_name)
        numbers = _numbers(first, last)

    for number in numbers:
        target = folder / _candidate(stem, number)
        try:
            result = export.export_prescription(
                row,
                items,
                template=template,
                target=target,
                payment_print=settings.payment_print,
                mono_print=settings.mono_print,
                liquid2_enabled=settings.liquid2_enabled,
            )
        except export.ExportTargetExists:
            continue
        except export.ExportRejected as exc:
            raise PublishRejected(str(exc)) from None
        break
    else:
        raise PublishRejected(
            "같은 이름의 발행물이 너무 많습니다 — 발행물 저장 폴더를 정리해 주세요."
        )

    # 장부에는 마지막 발행물만 남는다. 내용이 바뀐 것이 아니므로 판 번호·갱신 시각을 올리지 않는다.
    try:
        conn.execute(
            "UPDATE prescription SET exported_file = ? WHERE id = ?", (str(target), prescription_id)
        )
        conn.commit()
    except BaseException:
        conn.rollback()
        raise

    return Published(
        file_name=target.name,
        warnings=[*notes, *result.warnings],
        missing_highlights=result.missing_highlights,
        opened=_open(target),
    )


def open_export_folder(settings: Settings) -> bool:
    """설정의 발행물 저장 폴더를 연다. 열기를 넘겼으면 참."""
    try:
        folder = export_dir(settings)
    except PublishRejected:
        return False
    if not folder.is_dir():
        return False
    return _open(folder)
