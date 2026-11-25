"""앱 설정 — 요청 단위 스냅샷으로 읽고, 검증표를 지나 저장한다.

**모듈 전역에 설정값을 굳히지 않는다. 프로세스 수명 캐시를 두지 않는다.** 요청이 시작될
때 :func:`load_snapshot`으로 한 번 읽어 불변 스냅샷을 만들고, 그 요청 안에서는 같은 값을
쓰고 끝나면 버린다. 요청마다 다시 읽는 이유는 성능이 아니라 **한 요청 안의 일관성**이다 —
약재 30행을 계산하는 동안 설정이 바뀌면 행마다 다른 환산으로 계산된다. 저장이 커밋되면
다음 요청부터 새 값이다(재시작이 필요 없다).

순수 계산 함수는 설정을 스스로 읽지 않는다. 호출자가 스냅샷을 인자로 넘긴다.

**이 모듈은 숫자·불리언 기본값 리터럴을 갖지 않는다.** 기본값은 ``resources/schema.sql``의
``DEFAULT``(앱 설정)와 ``config``(부트 설정)에만 있다. 리터럴이 없으면 ``값 or 기본값``을 쓸
재료 자체가 없고, 그것이 이 규칙의 실질이다. 아래 검증표의 숫자는 기본값이 아니라 **범위
경계**다 — 환산 1돈이 ``0``으로 저장된 처방은 그램이 전부 틀린 종이를 내므로 ``or``가 아니라
범위 검증으로 막는다. 범위는 001-N9가 정했다(ADR-001 §1-3 「나머지 항목의 범위」).

**「앱 기본값으로」는 경로 칸에만 있다.** 경로의 앱 기본값은 ``NULL``(앱 설정)·키 없음(부트
설정)이라 되돌리는 데 리터럴이 필요 없다. 숫자 칸에 되돌리기를 만들면 코드가 기본값 리터럴을
다시 갖게 되므로 만들지 않는다(ADR-001 §1-3).
"""
from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from yakdong_rx import config, textnorm, update

# 저장 실패의 사유. **빈 칸과 범위 위반을 구분한다** — 화면이 "값을 넣어 주세요"와
# "0보다 커야 합니다"를 다르게 보여야 하고, 둘을 한 사유로 뭉치면 "빈 칸을 기본값으로
# 채우지 않는다"가 지켜졌는지 테스트가 확인할 수 없다.
REASON_EMPTY = "empty"
REASON_NOT_A_NUMBER = "not_a_number"
REASON_NOT_AN_INTEGER = "not_an_integer"
REASON_OUT_OF_RANGE = "out_of_range"
REASON_NOT_A_FLAG = "not_a_flag"
REASON_INVALID_PATH = "invalid_path"
REASON_UNKNOWN_FIELD = "unknown_field"
REASON_TOO_LONG = "too_long"
REASON_BAD_FORMAT = "bad_format"

#: 발행 파일 이름 형식의 자리표시 — 날짜(yymmdd)·차트번호·이름 순. 채우는 쪽은 ``publish.file_stem``.
NAME_PLACEHOLDERS: tuple[str, str, str] = ("{날짜}", "{차트번호}", "{이름}")

#: 파일 이름 형식 칸의 길이 상한(자리표시를 채우기 전 글자 수).
MAX_NAME_FORMAT = 100

#: 약종 이름의 길이 상한. 처방전 화면의 약종 단추(약 92px)에 들어갈 만큼이다.
MAX_KIND_NAME = 20

#: 부트 설정 중 설정 화면이 바꾸는 키. 나머지 키(``db_path``·``port``)는 손대지 않고 그대로 둔다.
BOOT_BACKUP_DIR = "backup_dir"
BOOT_BACKUP_KEEP = "backup_keep"
#: 자동 업데이트 켬/끔(ADR-006 7-1). 켬은 키를 지우고(키 없음 = 기본), 끔이면 ``false``를 쓴다.
BOOT_AUTO_UPDATE = "auto_update"


class SettingsError(ValueError):
    """설정 칸 하나를 저장할 수 없다. 어느 칸이 왜 걸렸는지를 함께 나른다.

    ``field``·``reason``은 화면이 그 칸에 표시를 붙이는 데 쓴다.
    """

    def __init__(self, field: str, reason: str, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.reason = reason


class SettingsRejected(ValueError):
    """설정 화면 저장이 거절됐다. 걸린 칸을 **전부** 담는다 — 화면이 한 번에 모든 칸에 표시한다."""

    def __init__(self, errors: Sequence[SettingsError]) -> None:
        super().__init__(f"설정 칸 {len(errors)}개를 저장할 수 없습니다")
        self.errors = list(errors)


@dataclass(frozen=True)
class Settings:
    """한 요청 동안의 앱 설정 스냅샷. **불변이다.**

    경로 2종은 ``None``이 "앱이 정한 기본 경로를 쓴다"는 뜻이다. 읽는 자리는 ``is None``
    검사만 쓴다 — 빈 문자열은 저장 시점에 거절되므로 여기 올 수 없다.
    """

    don_to_gram: float
    liquid1_coef: float
    liquid1_const: float
    liquid2_coef: float
    liquid2_const: float
    liquid2_enabled: bool
    auto_calc_default: bool
    payment_print: bool
    mono_print: bool
    export_dir: Path | None
    template_path: Path | None
    name_format: str


@dataclass(frozen=True)
class MedicineKind:
    """약종 슬롯 한 칸. 첩수·용량·포수를 **고정값으로** 정하는 프리셋이다. 약재 목록은 건드리지 않는다."""

    slot: int
    name: str
    chub_count: float
    dose_cc: float
    po_count: int


@dataclass(frozen=True)
class KindInput:
    """설정 화면이 보낸 약종 한 칸 — 사람이 친 문자열 그대로."""

    slot: int
    name: str
    chub_count: str
    dose_cc: str
    po_count: str


@dataclass(frozen=True)
class BootView:
    """부트 설정 중 설정 화면이 보이는 값. 경로는 이미 앱 기본값으로 풀린 실제 자리다."""

    app_dir: Path
    db_path: Path
    port: int | None
    backup_dir: Path
    backup_dir_is_default: bool
    backup_keep: int
    #: 자동 업데이트(ADR-006 7-1·14-3). ``update_supported``가 거짓이면(맥·개발 실행) 화면이 칸을 감춘다.
    auto_update: bool
    auto_update_invalid: bool
    update_supported: bool
    update_failed: bool


@dataclass(frozen=True)
class _Field:
    """검증표의 한 줄. **항목을 더하려면 이 표에 줄을 하나 더한다.**

    ``kind``는 검증 갈래다 — ``number``(숫자) · ``flag``(켬/끔) · ``dir``(폴더) ·
    ``template``(서식 xlsx) · ``name_format``(발행 파일 이름 형식).
    ``minimum``은 하한이고 ``minimum_inclusive``가 거짓이면 "이 값보다 **커야** 한다"이다.
    ``maximum``은 "이 값 **이하**"다. ``None``이면 그쪽 제한이 없다. ``integer``면 정수만 받는다.
    """

    column: str
    kind: str
    minimum: float | None = None
    maximum: float | None = None
    minimum_inclusive: bool = False
    integer: bool = False


#: 설정 저장이 지나는 검증표(``app_setting``).
_FIELDS: tuple[_Field, ...] = (
    # 환산 1돈은 0이면 그램이 전부 0으로 계산돼 틀린 종이가 나간다. 1돈은 3.75~4g 언저리라
    # 상한 20은 자릿수를 잘못 친 사고(375)만 막는다.
    _Field("don_to_gram", "number", minimum=0.0, maximum=20.0),
    # 계수·상수에 상한이 없어 터무니없는 값이 저장되던 것을 막는다(001-N4 발견). 0은 "그 항을
    # 쓰지 않는다"로 받는다.
    _Field("liquid1_coef", "number", minimum=0.0, maximum=10.0, minimum_inclusive=True),
    _Field("liquid1_const", "number", minimum=0.0, maximum=10000.0, minimum_inclusive=True),
    _Field("liquid2_coef", "number", minimum=0.0, maximum=10.0, minimum_inclusive=True),
    _Field("liquid2_const", "number", minimum=0.0, maximum=10000.0, minimum_inclusive=True),
    _Field("liquid2_enabled", "flag"),
    _Field("auto_calc_default", "flag"),
    _Field("payment_print", "flag"),
    _Field("mono_print", "flag"),
    _Field("export_dir", "dir"),
    _Field("template_path", "template"),
    _Field("name_format", "name_format"),
)

_FIELDS_BY_COLUMN = {field.column: field for field in _FIELDS}

#: 약종 숫자 세 칸. 이름이 있는 약종은 셋 다 채워야 한다 — 0은 약종을 고른 순간 그 칸을 0으로
#: 덮으므로 범위로 막는다.
_KIND_FIELDS: tuple[_Field, ...] = (
    _Field("chub_count", "number", minimum=0.0, maximum=100.0),
    _Field("dose_cc", "number", minimum=0.0, maximum=1000.0),
    _Field("po_count", "number", minimum=1.0, maximum=200.0, minimum_inclusive=True, integer=True),
)

#: 백업 보존 개수. 범위는 ``config.backup_keep``이 읽을 때 쓰는 범위와 같아야 한다 — 다르면
#: 저장은 됐는데 다음 기동이 그 값을 거절한다.
_BACKUP_KEEP_FIELD = _Field(
    BOOT_BACKUP_KEEP, "number", minimum=1.0, maximum=10000.0, minimum_inclusive=True, integer=True
)


def load_snapshot(conn: sqlite3.Connection) -> Settings:
    """앱 설정을 한 번 읽어 불변 스냅샷을 만든다."""
    row = conn.execute(
        "SELECT don_to_gram, liquid1_coef, liquid1_const, liquid2_coef, liquid2_const, "
        "       liquid2_enabled, auto_calc_default, payment_print, mono_print, "
        "       export_dir, template_path, name_format "
        "FROM app_setting WHERE id = 1"
    ).fetchone()
    return Settings(
        don_to_gram=row["don_to_gram"],
        liquid1_coef=row["liquid1_coef"],
        liquid1_const=row["liquid1_const"],
        liquid2_coef=row["liquid2_coef"],
        liquid2_const=row["liquid2_const"],
        liquid2_enabled=bool(row["liquid2_enabled"]),
        auto_calc_default=bool(row["auto_calc_default"]),
        payment_print=bool(row["payment_print"]),
        mono_print=bool(row["mono_print"]),
        # `is None` 검사만 쓴다 — `or`를 쓰면 저장된 경로가 조용히 기본 경로로 바뀐다.
        export_dir=None if row["export_dir"] is None else Path(row["export_dir"]),
        template_path=None if row["template_path"] is None else Path(row["template_path"]),
        name_format=row["name_format"],
    )


def medicine_kinds(conn: sqlite3.Connection) -> tuple[MedicineKind, ...]:
    """약종 슬롯 5행을 슬롯 순으로 돌려준다.

    **이름이 빈 슬롯도 그대로 돌려준다.** 화면 목록에서 거르는 것은 부르는 쪽 몫이다 —
    설정 화면은 빈 칸도 보여야 채울 수 있다.
    """
    rows = conn.execute(
        "SELECT slot, name, chub_count, dose_cc, po_count "
        "FROM medicine_kind ORDER BY slot"
    ).fetchall()
    return tuple(
        MedicineKind(
            slot=row["slot"],
            name=row["name"],
            chub_count=row["chub_count"],
            dose_cc=row["dose_cc"],
            po_count=row["po_count"],
        )
        for row in rows
    )


def boot_view() -> BootView:
    """부트 설정을 화면에 보일 모양으로 읽는다. 값은 ``config``의 함수가 푼다(규칙을 다시 쓰지 않는다)."""
    return BootView(
        app_dir=config.APP_DIR,
        db_path=config.db_path(),
        port=config.port(),
        backup_dir=config.backup_dir(),
        backup_dir_is_default=BOOT_BACKUP_DIR not in config._load_boot_settings(),
        backup_keep=config.backup_keep(),
        auto_update=config.auto_update(),
        auto_update_invalid=config.auto_update_invalid(),
        update_supported=update.enabled_here(),
        update_failed=update.enabled_here() and update.failed_notice(),
    )


def _range_message(field: _Field) -> str:
    low = "" if field.minimum is None else (
        f"{field.minimum:g} 이상" if field.minimum_inclusive else f"{field.minimum:g}보다 크고"
    )
    high = "" if field.maximum is None else f"{field.maximum:g} 이하"
    if low and high:
        return f"{low} {high}인 값을 넣어 주세요"
    return f"{low or high}인 값을 넣어 주세요"


def _parse_number(field: _Field, raw: str, name: str | None = None) -> float:
    """숫자 칸 하나를 검증한다. **비었으면 기본값으로 채우지 않고 거절한다.**

    스키마의 ``DEFAULT``는 이 순간 아무 일도 하지 않는다 — 행이 이미 있으므로
    ``UPDATE``이고 ``DEFAULT``는 ``INSERT``에만 걸린다. 그래서 핸들러 안에
    ``float(raw or "4.0")`` 같은 한 줄이 태어나고, 그 한 줄은 빈 칸과 함께 사용자가
    일부러 넣은 ``0``도 삼킨다. 여기가 그 한 줄이 태어나는 자리이고, 태어나지 않게 한다.

    ``name``은 사유에 실을 칸 이름이다(약종 칸은 ``kind_<슬롯>_<칸>``). 없으면 ``field.column``.
    """
    key = name or field.column
    text = raw.strip()
    if not text:
        raise SettingsError(key, REASON_EMPTY, "값을 넣어 주세요")
    try:
        value = float(text)
    except ValueError as exc:
        raise SettingsError(key, REASON_NOT_A_NUMBER, "숫자를 넣어 주세요") from exc
    if value != value or value in (float("inf"), float("-inf")):
        raise SettingsError(key, REASON_NOT_A_NUMBER, "숫자를 넣어 주세요")
    if field.integer and value != int(value):
        raise SettingsError(key, REASON_NOT_AN_INTEGER, "소수점 없는 숫자를 넣어 주세요")
    too_low = field.minimum is not None and (
        value < field.minimum if field.minimum_inclusive else value <= field.minimum
    )
    too_high = field.maximum is not None and value > field.maximum
    if too_low or too_high:
        raise SettingsError(key, REASON_OUT_OF_RANGE, _range_message(field))
    return value


def _parse_flag(field: _Field, raw: str) -> int:
    """켬/끔 칸 하나를 검증한다. ``"0"``·``"1"``만 받는다.

    체크박스는 꺼져 있으면 폼에 아예 오지 않으므로, 화면 쪽이 켬/끔을 두 값 중
    하나로 정해 보낸다. 받는 글자를 넓히면 어느 글자가 참인지가 화면과 서버 두 곳에
    갈려 적히고, 그 어긋남은 조용하다.
    """
    text = raw.strip()
    if not text:
        raise SettingsError(field.column, REASON_EMPTY, "값을 넣어 주세요")
    if text not in ("0", "1"):
        raise SettingsError(field.column, REASON_NOT_A_FLAG, "켬(1)·끔(0)만 받습니다")
    return int(text)


def _parse_path(field: _Field, raw: str | None) -> str | None:
    """경로 칸 하나를 검증한다. **저장 직전에 실제로 확인하고 절대경로로 정규화한다.**

    검증 규칙을 이 모듈에 다시 쓰지 않고 ``config``의 함수를 부른다 — 두 벌이 되면
    한쪽만 고쳐지는 날이 온다.

    ``None``은 「앱 기본값으로」다 — ``NULL``로 저장한다. **빈 문자열은 거절한다.** 빈 칸과
    "기본값으로 되돌린다"는 다른 일이고, 빈 문자열을 받아 ``NULL``로 바꾸면 오타로 지운 칸이
    조용히 기본 경로로 돌아간다. 되돌리기는 화면이 명시적으로 ``None``을 보낼 때뿐이다.
    """
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        raise SettingsError(field.column, REASON_EMPTY, "경로를 넣어 주세요")
    validate = config.validate_dir if field.kind == "dir" else config.validate_template_path
    try:
        return str(validate(text))
    except config.PathValidationError as exc:
        raise SettingsError(field.column, REASON_INVALID_PATH, str(exc)) from exc


def _parse_name_format(field: _Field, raw: str) -> str:
    """발행 파일 이름 형식을 검증한다. 저장·채우기가 같은 글자를 보도록 ``textnorm.clean``을 지난다.

    자리표시가 하나도 없으면 모든 발행물이 같은 이름이 되어 겹침 번호 상한에서 발행이 멈추므로
    막는다. 셋 밖의 ``{``·``}``는 자리표시 오타로 보고 막는다 — 그대로 두면 파일 이름에 글자째 찍힌다.
    """
    text = textnorm.clean(raw)
    if not text:
        raise SettingsError(field.column, REASON_EMPTY, "값을 넣어 주세요")
    if len(text) > MAX_NAME_FORMAT:
        raise SettingsError(
            field.column, REASON_TOO_LONG, f"{MAX_NAME_FORMAT}자 이내로 줄여 주세요"
        )
    if not any(token in text for token in NAME_PLACEHOLDERS):
        raise SettingsError(
            field.column, REASON_BAD_FORMAT, "{날짜}·{차트번호}·{이름} 중 하나 이상을 넣어 주세요"
        )
    rest = text
    for token in NAME_PLACEHOLDERS:
        rest = rest.replace(token, "")
    if "{" in rest or "}" in rest:
        raise SettingsError(
            field.column,
            REASON_BAD_FORMAT,
            "중괄호는 {날짜}·{차트번호}·{이름}에만 쓸 수 있습니다",
        )
    return text


def check_name_format(raw: str) -> str:
    """파일 이름 형식 한 칸만 검증한다(저장 전 예시 보기용). 저장과 같은 검증을 지난다."""
    return _parse_name_format(_FIELDS_BY_COLUMN["name_format"], raw)


def _parse_value(field: _Field, raw: str | None) -> object:
    if field.kind in ("dir", "template"):
        return _parse_path(field, raw)
    if raw is None:
        # 「앱 기본값으로」는 경로 칸에만 있다(모듈 머리말).
        raise SettingsError(field.column, REASON_EMPTY, "값을 넣어 주세요")
    if field.kind == "number":
        return _parse_number(field, raw)
    if field.kind == "flag":
        return _parse_flag(field, raw)
    return _parse_name_format(field, raw)


def _collect_updates(
    values: Mapping[str, str | None],
) -> tuple[dict[str, object], list[SettingsError]]:
    updates: dict[str, object] = {}
    errors: list[SettingsError] = []
    for column, raw in values.items():
        field = _FIELDS_BY_COLUMN.get(column)
        if field is None:
            # 조용히 무시하면 화면의 오타가 "저장했는데 안 바뀐다"로만 드러난다.
            errors.append(SettingsError(column, REASON_UNKNOWN_FIELD, "모르는 설정 항목입니다"))
            continue
        try:
            updates[column] = _parse_value(field, raw)
        except SettingsError as exc:
            errors.append(exc)
    return updates, errors


def _collect_kinds(
    kinds: Sequence[KindInput],
) -> tuple[list[tuple[int, dict[str, object]]], list[SettingsError]]:
    """약종 칸을 검증한다. 슬롯마다 ``(슬롯, 고칠 칸)``을 돌려준다.

    **이름이 빈 약종은 쓰지 않는 칸이다.** 숫자도 비워 둘 수 있고, 빈 숫자 칸은 0(스키마 시드의
    "채운 적 없음")으로 되돌린다 — 화면의 약종 지우기가 이 길로 칸을 처음 상태로 돌린다. 0은 설정
    화면에 빈 칸으로 보이므로 화면과 저장값이 어긋나지 않는다. 숫자를 넣었으면 범위는 그대로 본다.
    """
    errors: list[SettingsError] = []
    slots = [kind.slot for kind in kinds]
    if len(set(slots)) != len(slots) or any(not 1 <= slot <= 5 for slot in slots):
        errors.append(SettingsError("kinds", REASON_UNKNOWN_FIELD, "약종 칸 번호가 맞지 않습니다"))
        return [], errors

    rows: list[tuple[int, dict[str, object]]] = []
    for kind in kinds:
        prefix = f"kind_{kind.slot}_"
        updates: dict[str, object] = {}
        name = textnorm.clean(kind.name)
        if len(name) > MAX_KIND_NAME:
            errors.append(
                SettingsError(prefix + "name", REASON_TOO_LONG, f"{MAX_KIND_NAME}자 이내로 줄여 주세요")
            )
        updates["name"] = name
        raws = {"chub_count": kind.chub_count, "dose_cc": kind.dose_cc, "po_count": kind.po_count}
        for field in _KIND_FIELDS:
            raw = raws[field.column]
            if not name and not raw.strip():
                updates[field.column] = 0
                continue
            try:
                value = _parse_number(field, raw, prefix + field.column)
            except SettingsError as exc:
                errors.append(exc)
                continue
            updates[field.column] = int(value) if field.integer else value
        rows.append((kind.slot, updates))
    return rows, errors


def _collect_boot(
    boot: Mapping[str, str | None],
) -> tuple[dict[str, object | None], list[SettingsError]]:
    """부트 설정 칸을 검증한다. 값 ``None``은 「앱 기본값으로」(키 삭제)다."""
    updates: dict[str, object | None] = {}
    errors: list[SettingsError] = []
    for key, raw in boot.items():
        try:
            if key == BOOT_BACKUP_DIR:
                if raw is None:
                    updates[key] = None
                elif not raw.strip():
                    raise SettingsError(key, REASON_EMPTY, "경로를 넣어 주세요")
                else:
                    try:
                        updates[key] = str(config.validate_dir(raw.strip()))
                    except config.PathValidationError as exc:
                        raise SettingsError(key, REASON_INVALID_PATH, str(exc)) from exc
            elif key == BOOT_BACKUP_KEEP:
                if raw is None:
                    raise SettingsError(key, REASON_EMPTY, "값을 넣어 주세요")
                keep = int(_parse_number(_BACKUP_KEEP_FIELD, raw))
                # 바뀌었을 때만 쓴다 — 화면은 늘 이 칸을 보내므로, 그대로 쓰면 저장 한 번에
                # `config`의 기본 보존 개수가 파일에 굳어 이후 기본값이 바뀌어도 따라가지 않는다.
                if keep != config.backup_keep():
                    updates[key] = keep
            elif key == BOOT_AUTO_UPDATE:
                if raw is None:
                    raise SettingsError(key, REASON_EMPTY, "값을 넣어 주세요")
                text = raw.strip()
                if text not in ("0", "1"):
                    raise SettingsError(key, REASON_NOT_A_FLAG, "켬(1)·끔(0)만 받습니다")
                stored = config._load_boot_settings().get(key, None)
                # 바뀌었을 때만 쓴다. 켬은 키를 지운다 — 기본과 같은 값을 파일에 굳히지 않는다. 잘못된 값이
                # 들어 있던 칸은 어느 쪽을 골라도 고쳐 쓴다.
                if text == "1" and key in config._load_boot_settings():
                    updates[key] = None
                elif text == "0" and stored is not False:
                    updates[key] = False
            else:
                # DB 위치·포트는 설정 화면이 바꾸지 않는다(원장님 결정 2026-10-04).
                raise SettingsError(key, REASON_UNKNOWN_FIELD, "모르는 설정 항목입니다")
        except SettingsError as exc:
            errors.append(exc)
    return updates, errors


def _update_app_setting(conn: sqlite3.Connection, updates: Mapping[str, object]) -> None:
    if not updates:
        return
    # 컬럼명은 위 검증표의 리터럴뿐이다(외부에서 들어온 문자열이 이 자리에 닿지 않는다).
    assignments = ", ".join(f"{column} = ?" for column in updates)
    conn.execute(f"UPDATE app_setting SET {assignments} WHERE id = 1", tuple(updates.values()))


def _write_boot(updates: Mapping[str, object | None]) -> None:
    """부트 설정 파일에 바뀐 키만 반영한다. 다른 키(``db_path``·``port``)는 그대로 둔다.

    임시 파일에 다 쓴 뒤 바꿔 놓는다 — 쓰다 끊기면 반쯤 쓴 JSON이 남아 다음 기동이 멈춘다.
    """
    if not updates:
        return
    # 읽기 규칙(깨진 파일은 거절)을 다시 쓰지 않는다.
    data = dict(config._load_boot_settings())
    for key, value in updates.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    path = config.boot_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(data, ensure_ascii=False, indent="  "))
        # 디스크에 확정한 뒤 바꿔 놓는다 — 그 사이 전원이 나가면 빈 파일이 남아 다음 기동이 멈춘다.
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def save_settings(conn: sqlite3.Connection, values: Mapping[str, str | None]) -> None:
    """검증표를 지난 값만 ``app_setting``에 ``UPDATE``한다.

    **행을 만들거나 지우지 않는다.** 단일 행은 스키마 시드가 이미 심었다.

    ``values``에 담긴 칸만 고친다. 하나라도 검증에 걸리면 첫 :class:`SettingsError`를 내고
    **아무것도 저장하지 않는다** — 절반만 저장되면 화면이 보여주는 값과 저장된 값이
    어긋난다. 설정 화면은 걸린 칸을 전부 받는 :func:`save_all`을 쓴다.
    """
    updates, errors = _collect_updates(values)
    if errors:
        raise errors[0]
    _update_app_setting(conn, updates)
    conn.commit()


def save_all(
    conn: sqlite3.Connection,
    *,
    values: Mapping[str, str | None],
    kinds: Sequence[KindInput],
    boot: Mapping[str, str | None],
) -> None:
    """설정 화면 저장 — 앱 설정·약종·부트 설정을 **한꺼번에** 검증하고 저장한다.

    걸린 칸이 하나라도 있으면 전부 모아 :class:`SettingsRejected`를 내고 아무것도 저장하지 않는다.
    DB 변경을 커밋하기 **전에** 부트 설정 파일을 쓰고, 파일 쓰기가 실패하면 DB를 되돌린다.
    남는 틈은 하나다 — 파일을 쓴 뒤 커밋이 실패하면 백업 폴더·보존 개수만 새 값이 된다(처방 기록과
    계산에는 닿지 않는다). 순서를 뒤집으면 반대 틈이 생기므로 영향이 작은 쪽을 골랐다.

    부트 설정 파일의 읽고-고치고-쓰기는 따로 잠그지 않는다. 앞의 ``UPDATE``가 SQLite 쓰기 잠금을
    쥔 채로 파일을 쓰므로 동시 저장 둘이 직렬로 돈다 — 화면 저장은 언제나 ``app_setting``을 고친다.
    """
    updates, errors = _collect_updates(values)
    kind_rows, kind_errors = _collect_kinds(kinds)
    boot_updates, boot_errors = _collect_boot(boot)
    errors += kind_errors + boot_errors
    if errors:
        raise SettingsRejected(errors)

    try:
        _update_app_setting(conn, updates)
        for slot, columns in kind_rows:
            assignments = ", ".join(f"{column} = ?" for column in columns)
            conn.execute(
                f"UPDATE medicine_kind SET {assignments} WHERE slot = ?",
                (*columns.values(), slot),
            )
        _write_boot(boot_updates)
    except BaseException:
        conn.rollback()
        raise
    conn.commit()
