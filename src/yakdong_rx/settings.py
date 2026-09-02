"""앱 설정 — 요청 단위 스냅샷으로 읽고, 검증표를 지나 저장한다.

**모듈 전역에 설정값을 굳히지 않는다. 프로세스 수명 캐시를 두지 않는다.** 요청이 시작될
때 :func:`load_snapshot`으로 한 번 읽어 불변 스냅샷을 만들고, 그 요청 안에서는 같은 값을
쓰고 끝나면 버린다. 요청마다 다시 읽는 이유는 성능이 아니라 **한 요청 안의 일관성**이다 —
약재 30행을 계산하는 동안 설정이 바뀌면 행마다 다른 환산으로 계산된다. 저장이 커밋되면
다음 요청부터 새 값이다(재시작이 필요 없다).

순수 계산 함수는 설정을 스스로 읽지 않는다. 호출자가 스냅샷을 인자로 넘긴다.

**이 모듈은 숫자·불리언 기본값 리터럴을 갖지 않는다.** 기본값은 ``db/schema.sql``의
``DEFAULT``에만 있다. 리터럴이 없으면 ``값 or 기본값``을 쓸 재료 자체가 없고, 그것이 이
규칙의 실질이다. 아래 :data:`_FIELDS`의 ``minimum``은 기본값이 아니라 **범위 경계**다 —
환산 1돈이 ``0``으로 저장된 처방은 그램이 전부 틀린 종이를 내므로 ``or``가 아니라 범위
검증으로 막는다.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from yakdong_rx import config

# 저장 실패의 사유. **빈 칸과 범위 위반을 구분한다** — 화면이 "값을 넣어 주세요"와
# "0보다 커야 합니다"를 다르게 보여야 하고, 둘을 한 사유로 뭉치면 "빈 칸을 기본값으로
# 채우지 않는다"가 지켜졌는지 테스트가 확인할 수 없다.
REASON_EMPTY = "empty"
REASON_NOT_A_NUMBER = "not_a_number"
REASON_OUT_OF_RANGE = "out_of_range"
REASON_NOT_A_FLAG = "not_a_flag"
REASON_INVALID_PATH = "invalid_path"
REASON_UNKNOWN_FIELD = "unknown_field"


class SettingsError(ValueError):
    """설정을 저장할 수 없다. 어느 칸이 왜 걸렸는지를 함께 나른다.

    ``field``·``reason``은 화면이 그 칸에 표시를 붙이는 데 쓴다.
    """

    def __init__(self, field: str, reason: str, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.reason = reason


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


@dataclass(frozen=True)
class MedicineKind:
    """약종 슬롯 한 칸. 첩수·용량·포수·자동 추가 약재를 **고정값으로** 정하는 프리셋이다."""

    slot: int
    name: str
    chub_count: float
    dose_cc: float
    po_count: int
    auto_herb_name: str
    auto_herb_don: float


@dataclass(frozen=True)
class _Field:
    """검증표의 한 줄. **항목을 더하려면 이 표에 줄을 하나 더한다.**

    ``kind``는 검증 갈래다 — ``number``(숫자) · ``flag``(켬/끔) · ``dir``(폴더) ·
    ``template``(서식 xlsx). ``minimum``은 "이 값보다 **커야** 한다"는 하한이고,
    ``None``이면 범위 제한이 없다는 뜻이다.
    """

    column: str
    kind: str
    minimum: float | None = None


#: 설정 저장이 지나는 검증표.
_FIELDS: tuple[_Field, ...] = (
    # 환산 1돈만 하한이 있다. 0이면 그램이 전부 0으로 계산돼 틀린 종이가 나간다.
    _Field("don_to_gram", "number", minimum=0.0),
    _Field("liquid1_coef", "number"),
    _Field("liquid1_const", "number"),
    _Field("liquid2_coef", "number"),
    _Field("liquid2_const", "number"),
    _Field("liquid2_enabled", "flag"),
    _Field("auto_calc_default", "flag"),
    _Field("payment_print", "flag"),
    _Field("mono_print", "flag"),
    _Field("export_dir", "dir"),
    _Field("template_path", "template"),
)

_FIELDS_BY_COLUMN = {field.column: field for field in _FIELDS}


def load_snapshot(conn: sqlite3.Connection) -> Settings:
    """앱 설정을 한 번 읽어 불변 스냅샷을 만든다."""
    row = conn.execute(
        "SELECT don_to_gram, liquid1_coef, liquid1_const, liquid2_coef, liquid2_const, "
        "       liquid2_enabled, auto_calc_default, payment_print, mono_print, "
        "       export_dir, template_path "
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
    )


def medicine_kinds(conn: sqlite3.Connection) -> tuple[MedicineKind, ...]:
    """약종 슬롯 5행을 슬롯 순으로 돌려준다.

    **이름이 빈 슬롯도 그대로 돌려준다.** 화면 목록에서 거르는 것은 부르는 쪽 몫이다 —
    설정 화면은 빈 칸도 보여야 채울 수 있다.
    """
    rows = conn.execute(
        "SELECT slot, name, chub_count, dose_cc, po_count, auto_herb_name, auto_herb_don "
        "FROM medicine_kind ORDER BY slot"
    ).fetchall()
    return tuple(
        MedicineKind(
            slot=row["slot"],
            name=row["name"],
            chub_count=row["chub_count"],
            dose_cc=row["dose_cc"],
            po_count=row["po_count"],
            auto_herb_name=row["auto_herb_name"],
            auto_herb_don=row["auto_herb_don"],
        )
        for row in rows
    )


def _parse_number(field: _Field, raw: str) -> float:
    """숫자 칸 하나를 검증한다. **비었으면 기본값으로 채우지 않고 거절한다.**

    스키마의 ``DEFAULT``는 이 순간 아무 일도 하지 않는다 — 행이 이미 있으므로
    ``UPDATE``이고 ``DEFAULT``는 ``INSERT``에만 걸린다. 그래서 핸들러 안에
    ``float(raw or "4.0")`` 같은 한 줄이 태어나고, 그 한 줄은 빈 칸과 함께 사용자가
    일부러 넣은 ``0``도 삼킨다. 여기가 그 한 줄이 태어나는 자리이고, 태어나지 않게 한다.
    """
    text = raw.strip()
    if not text:
        raise SettingsError(field.column, REASON_EMPTY, "값을 넣어 주세요")
    try:
        value = float(text)
    except ValueError as exc:
        raise SettingsError(field.column, REASON_NOT_A_NUMBER, "숫자를 넣어 주세요") from exc
    if value != value or value in (float("inf"), float("-inf")):
        raise SettingsError(field.column, REASON_NOT_A_NUMBER, "숫자를 넣어 주세요")
    if field.minimum is not None and value <= field.minimum:
        raise SettingsError(
            field.column,
            REASON_OUT_OF_RANGE,
            f"{field.minimum:g}보다 큰 값을 넣어 주세요",
        )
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


def _parse_path(field: _Field, raw: str) -> str:
    """경로 칸 하나를 검증한다. **저장 직전에 실제로 확인하고 절대경로로 정규화한다.**

    검증 규칙을 이 모듈에 다시 쓰지 않고 ``config``의 함수를 부른다 — 두 벌이 되면
    한쪽만 고쳐지는 날이 온다.

    빈 문자열은 거절한다. ``NULL``(= 앱 기본 경로)과 "빈 칸을 저장했다"는 다른 일이고,
    빈 문자열을 받아 ``NULL``로 바꾸면 오타로 지운 칸이 조용히 기본 경로로 돌아간다.
    """
    text = raw.strip()
    if not text:
        raise SettingsError(field.column, REASON_EMPTY, "경로를 넣어 주세요")
    validate = config.validate_dir if field.kind == "dir" else config.validate_template_path
    try:
        return str(validate(text))
    except config.PathValidationError as exc:
        raise SettingsError(field.column, REASON_INVALID_PATH, str(exc)) from exc


def save_settings(conn: sqlite3.Connection, values: Mapping[str, str]) -> None:
    """검증표를 지난 값만 ``app_setting``에 ``UPDATE``한다.

    **행을 만들거나 지우지 않는다.** 단일 행은 스키마 시드가 이미 심었다.

    ``values``에 담긴 칸만 고친다. 하나라도 검증에 걸리면 :class:`SettingsError`를 내고
    **아무것도 저장하지 않는다** — 절반만 저장되면 화면이 보여주는 값과 저장된 값이
    어긋난다.

    ``values``의 경로 값에 빈 문자열을 넣어 ``NULL``(앱 기본 경로)로 되돌릴 수 없다.
    "기본값으로 되돌리기"를 만들지 않기로 했고, 만들면 코드가 기본값 리터럴을 다시 갖는다.
    """
    updates: dict[str, object] = {}
    for column, raw in values.items():
        field = _FIELDS_BY_COLUMN.get(column)
        if field is None:
            # 조용히 무시하면 화면의 오타가 "저장했는데 안 바뀐다"로만 드러난다.
            raise SettingsError(column, REASON_UNKNOWN_FIELD, "모르는 설정 항목입니다")
        if field.kind == "number":
            updates[column] = _parse_number(field, raw)
        elif field.kind == "flag":
            updates[column] = _parse_flag(field, raw)
        else:
            updates[column] = _parse_path(field, raw)

    if not updates:
        return

    # 컬럼명은 위 검증표의 리터럴뿐이다(외부에서 들어온 문자열이 이 자리에 닿지 않는다).
    assignments = ", ".join(f"{column} = ?" for column in updates)
    conn.execute(
        f"UPDATE app_setting SET {assignments} WHERE id = 1", tuple(updates.values())
    )
    conn.commit()
