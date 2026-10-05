"""처방 발행 — 파일 이름 정하기·저장 폴더·발행·장부 기록·열기(001-N7, ADR-002 7-1).

``export``는 대상 경로를 받아 그 자리에 xlsx를 놓는 일만 한다. 어디에 어떤 이름으로 놓을지,
놓은 뒤 무엇을 할지는 이 모듈이 정한다.

- **저장 위치는 설정의 발행물 저장 폴더 바로 아래다**(환자별 하위 폴더 없음).
- **덮어쓰기 경로가 없다.** 이름이 겹치면 ``-2``·``-3``…을 붙여 다시 놓고, 같은 처방을 다시
  발행해도 새 파일을 만든다. 겹침은 ``export.ExportTargetExists``로만 가른다(문구 비교 금지).
- **여는 경로는 서버가 만든 경로뿐이다.** 화면이 보낸 경로를 여는 함수를 두지 않는다.
- **로그에 파일 이름·경로를 남기지 않는다** — 파일 이름에 환자 이름이 들어 있다. 예외는 종류만.
"""
from __future__ import annotations

import logging
import re
import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from yakdong_rx import config, export, opener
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


class PublishRejected(Exception):
    """발행하지 않았다. 메시지는 화면 표시 전용이며 환자 정보·경로를 담지 않는다."""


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


def _candidate(stem: str, number: int) -> str:
    return f"{stem}.xlsx" if number == 1 else f"{stem}-{number}.xlsx"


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
) -> Published:
    """저장된 처방 1건을 발행하고 연결 프로그램으로 연다.

    발행하는 것은 **저장된 값**이다 — 화면의 편집 상태가 아니다. 지운 처방은 발행하지 않는다.
    """
    row = conn.execute("SELECT * FROM prescription WHERE id = ?", (prescription_id,)).fetchone()
    if row is None:
        raise PublishRejected("발행할 처방을 찾지 못했습니다.")
    if row["deleted_at"] is not None:
        raise PublishRejected("지운 처방입니다 — 되돌리기 화면에서 되살린 뒤 발행해 주세요.")
    items = conn.execute(
        "SELECT herb_name, processing, don, gram FROM prescription_item "
        "WHERE prescription_id = ? ORDER BY item_no, id",
        (prescription_id,),
    ).fetchall()

    folder = export_dir(settings)
    # 서식 파일 변경은 막혀 있다 — 예전에 저장된 ``template_path``가 남아 있어도 기본 서식만 쓴다.
    template = config.BUNDLED_TEMPLATE_PATH
    stem = file_stem(
        name_format,
        pres_date=date.fromisoformat(row["date"]),
        chart_no=row["patient_no"],
        name=row["patient_name"],
    )

    for number in range(1, MAX_SUFFIX + 1):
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
        warnings=result.warnings,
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
