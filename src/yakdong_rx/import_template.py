"""샘플 템플릿 — 칸 위치 대응·이름표·자동 인식·저장 형식(ADR-003 §5).

샘플 템플릿은 「항목 → 칸 위치」 대응과 서식 일치 검사용 이름표다. **환자 정보 칸이 없다** — 샘플의
셀 값은 저장하지 않고 좌표와 이름표 글자만 남긴다. 하나만 보관하고 새로 저장하면 갈아 끼운다.

이 모듈은 열린 시트(openpyxl 워크시트)를 읽기만 한다. 파일을 여는 일과 안전 검사는 ``importing``이 한다.
가져오기 전용 정규화를 두지 않는다 — 셀은 :func:`cell_text`로 글자가 된 뒤 기존 정규화·파서를 지난다.
"""
from __future__ import annotations

import json
import re
import sqlite3
import warnings
from dataclasses import dataclass, field
from datetime import date, datetime, time
from functools import lru_cache
from io import BytesIO

from openpyxl.utils.cell import column_index_from_string, coordinate_from_string, get_column_letter

from yakdong_rx import config, export, numfmt, rules, sheetmap, textnorm

#: 템플릿 본문 JSON의 판 번호. 모양을 바꾸면 올린다 — 옛 판은 「템플릿 없음」으로 떨어진다.
TEMPLATE_VERSION = 1

#: 항목 키와 화면 이름. 순서가 곧 화면·검사 순서다. 필수 4 + 선택 9(ADR-003 §5-1).
FIELD_LABELS: dict[str, str] = {
    "date": "날짜",
    "chart_no": "차트번호",
    "name": "이름",
    "formula_name": "처방명",
    "formula_source": "출전",
    "chub_count": "첩수",
    "dose_cc": "용량",
    "po_count": "포수",
    "total_herb_g": "약재총량",
    "total_liquid_cc": "총물량",
    "total_liquid2_cc": "총물량 둘째 줄",
    "don_to_gram": "환산 1돈",
    "payment_amount": "결제금액",
}
FIELD_KEYS: tuple[str, ...] = tuple(FIELD_LABELS)
REQUIRED_KEYS: tuple[str, ...] = ("date", "chart_no", "name", "formula_name")

#: 약재 표의 열 넷. 약재명만 필수다.
ITEM_COLUMNS: tuple[str, ...] = ("herb_name", "processing", "don", "gram")
ITEMS_LABEL = "약재"

#: 약재 표 높이 상한(행 수).
MAX_ITEM_SPAN = 100

#: 자동 인식이 끝 행을 못 정했을 때 시작 행에서 더하는 값(30줄).
_DEFAULT_ITEM_SPAN = sheetmap.ITEM_ROW_COUNT

#: 첫 짐작용 동의어 표(002-N6 실물로 다듬는다). 비교 키는 :func:`_label_key`를 지난 글자다.
SYNONYMS: dict[str, tuple[str, ...]] = {
    "date": ("날짜", "일자", "처방일", "조제일"),
    "chart_no": ("차트번호", "차트", "등록번호", "환자번호"),
    "name": ("이름", "성명", "환자명"),
    "formula_name": ("처방명", "처방"),
    "formula_source": ("출전",),
    "chub_count": ("첩수", "첩"),
    "dose_cc": ("용량",),
    "po_count": ("포수", "팩수"),
    "total_herb_g": ("약재총량", "총량"),
    "total_liquid_cc": ("총물량", "물량"),
    "don_to_gram": ("1돈", "환산", "환산1돈"),
    "payment_amount": ("결제", "금액", "결제금액"),
}
_ITEM_HEADER_SYNONYMS: dict[str, tuple[str, ...]] = {
    "herb_name": ("약재", "약재명", "본초"),
    "processing": ("수치", "법제", "포제"),
    "don": ("돈", "돈수"),
    "gram": ("g", "그램"),
}

#: 이름표를 찾을 때 왼쪽·위로 보는 칸 수(ADR-003 §5-3).
_LABEL_LEFT_SPAN = 3
_LABEL_UP_SPAN = 2

#: 샘플 격자 상한.
GRID_MAX_ROWS = 120
GRID_MAX_COLS = 40

_CELL_RE = re.compile(r"^[A-Z]{1,3}[1-9][0-9]{0,6}$")

#: 차트번호 칸에서 숫자 셀을 받는 상한 — 엑셀이 정확히 보존하는 15자리.
_CHART_FLOAT_LIMIT = 1e15


# --------------------------------------------------------------------------- 셀 → 글자


def cell_text(value) -> str:
    """셀 값 → 글자 한 함수(ADR-003 §4-4). 가져오기의 모든 칸이 이것을 지난 뒤 기존 정규화로 간다.

    ``str(1.0)``을 쓰지 않는다 — 정수 값 실수는 ``"1"``, 그 밖은 ``numfmt.format_exact``.
    """
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, time):
        return ""
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return ""
        if value.is_integer() and abs(value) < _CHART_FLOAT_LIMIT:
            return str(int(value))
        return numfmt.format_exact(value)
    # 오류 값(`#VALUE!` 등)은 openpyxl이 글자로 주지만, 그 밖의 형은 읽지 못함이다.
    return ""


def chart_text(value) -> str | None:
    """차트번호 칸 → 글자. 읽지 못하면 ``None``(소수·15자리 넘는 실수)."""
    if isinstance(value, float) and (not value.is_integer() or abs(value) >= _CHART_FLOAT_LIMIT):
        return None
    return cell_text(value)


def has_value(value) -> bool:
    """값 있는 칸 — ``None``이 아니고, 글자면 정규화 뒤 빈 문자열이 아닌 칸(ADR-003 §4-3)."""
    if value is None:
        return False
    if isinstance(value, str):
        return textnorm.clean(value) != ""
    return True


def _label_key(text: str) -> str:
    """첫 짐작용 검색 키 — 정규화 뒤 공백과 끝의 쌍점·등호를 뺀다. **저장값이 아니다.**"""
    key = re.sub(r"\s+", "", textnorm.clean(text))
    return key.rstrip(":：=")


# --------------------------------------------------------------------------- 시트 읽기 도우미


class Sheet:
    """열린 워크시트를 병합 범위 보정과 함께 읽는다.

    ``ws._cells``(openpyxl 3.1 내부 속성)로 시트가 실제로 가진 칸만 돈다 — ``iter_rows()``는 먼 칸
    서식 하나로 100만 행을 돈다. 판 고정(``openpyxl>=3.1.5,<3.2.0``)이 이 의존을 받친다.
    """

    def __init__(self, ws) -> None:
        self.ws = ws
        self._anchor: dict[tuple[int, int], tuple[int, int]] = {}
        self._merge_end: dict[tuple[int, int], tuple[int, int]] = {}
        for merged in ws.merged_cells.ranges:
            top_left = (merged.min_row, merged.min_col)
            self._merge_end[top_left] = (merged.max_row, merged.max_col)
            for row in range(merged.min_row, merged.max_row + 1):
                for col in range(merged.min_col, merged.max_col + 1):
                    self._anchor[(row, col)] = top_left

    def anchor(self, row: int, col: int) -> tuple[int, int]:
        return self._anchor.get((row, col), (row, col))

    def merge_end(self, row: int, col: int) -> tuple[int, int]:
        return self._merge_end.get((row, col), (row, col))

    def raw(self, row: int, col: int):
        """병합 보정한 칸의 원값. 칸이 없거나 오류 값(``#REF!`` 등)이면 ``None`` — 읽기가 칸을 만들지 않는다.

        ``data_only``로 열면 깨진 수식의 캐시값이 글자로 온다. 칸 형(``e``)으로 걸러야 「#REF!」 환자가 생기지 않는다.
        """
        cell = self.ws._cells.get(self.anchor(row, col))
        return None if cell is None or cell.data_type == "e" else cell.value

    def raw_at(self, coord: str):
        row, col = parse_cell(coord)
        return self.raw(row, col)

    def text_at(self, coord: str) -> str:
        return cell_text(self.raw_at(coord))

    def value_cells(self) -> list[tuple[int, int]]:
        """값 있는 칸(병합이면 왼쪽 위만), 행·열 순."""
        found = {
            (row, col)
            for (row, col), cell in self.ws._cells.items()
            if has_value(cell.value) and self.anchor(row, col) == (row, col)
        }
        return sorted(found)


def parse_cell(coord: str) -> tuple[int, int]:
    """A1 표기 → (행, 열). 꼴 검사는 부르는 쪽(요청 모양)이 한다."""
    letters, row = coordinate_from_string(coord)
    return row, column_index_from_string(letters)


def cell_name(row: int, col: int) -> str:
    return f"{get_column_letter(col)}{row}"


def is_cell(coord: str) -> bool:
    return bool(_CELL_RE.match(coord))


def sheet_has_values(ws) -> bool:
    """시트에 값 있는 칸이 하나라도 있는가(숨김 시트도 같은 판정)."""
    return any(has_value(cell.value) for cell in ws._cells.values())


# --------------------------------------------------------------------------- 대응·템플릿 모양


@dataclass(frozen=True)
class Items:
    start_row: int
    end_row: int
    herb_name: str
    processing: str | None = None
    don: str | None = None
    gram: str | None = None

    def columns(self) -> dict[str, str]:
        return {key: getattr(self, key) for key in ITEM_COLUMNS if getattr(self, key)}


@dataclass(frozen=True)
class Mapping:
    """항목 → 칸 좌표(병합 왼쪽 위). 빠진 선택 항목은 키가 없다."""

    fields: dict[str, str]
    items: Items | None = None

    def to_json(self) -> dict:
        return {
            "fields": dict(self.fields),
            "items": None
            if self.items is None
            else {
                "start_row": self.items.start_row,
                "end_row": self.items.end_row,
                **{key: getattr(self.items, key) for key in ITEM_COLUMNS},
            },
        }

    @staticmethod
    def from_json(data: dict) -> Mapping:
        fields = {key: str(value) for key, value in (data.get("fields") or {}).items()}
        raw_items = data.get("items")
        items = None
        if raw_items:
            items = Items(
                start_row=int(raw_items["start_row"]),
                end_row=int(raw_items["end_row"]),
                herb_name=str(raw_items["herb_name"]),
                processing=raw_items.get("processing") or None,
                don=raw_items.get("don") or None,
                gram=raw_items.get("gram") or None,
            )
        return Mapping(fields=fields, items=items)


@dataclass(frozen=True)
class Label:
    for_: str
    cell: str
    text: str

    def to_json(self) -> dict:
        return {"for": self.for_, "cell": self.cell, "text": self.text}


@dataclass(frozen=True)
class Template:
    mapping: Mapping
    labels: tuple[Label, ...]
    saved_at: str


@dataclass(frozen=True)
class Loaded:
    """DB에서 읽은 템플릿. ``broken``이면 판을 모르거나 JSON이 깨졌다 — 「다시 만들어 주세요」."""

    template: Template | None
    broken: bool = False


def normalize_mapping(sheet: Sheet, mapping: Mapping) -> Mapping:
    """좌표를 병합 왼쪽 위로 맞춘다."""
    fields = {}
    for key, coord in mapping.fields.items():
        row, col = sheet.anchor(*parse_cell(coord))
        fields[key] = cell_name(row, col)
    return Mapping(fields=fields, items=mapping.items)


# --------------------------------------------------------------------------- 이름표 잡기(§5-3)


def _occupied(mapping: Mapping) -> set[tuple[int, int]]:
    """항목의 값 칸 + 약재 표 범위 — 이름표가 될 수 없는 칸."""
    cells = {parse_cell(coord) for coord in mapping.fields.values()}
    if mapping.items is not None:
        cols = [column_index_from_string(c) for c in mapping.items.columns().values()]
        for row in range(mapping.items.start_row, mapping.items.end_row + 1):
            cells.update((row, col) for col in cols)
    return cells


def _label_for(sheet: Sheet, row: int, col: int, occupied: set[tuple[int, int]]) -> tuple[int, int] | None:
    """값 칸 (row, col)의 이름표 칸. 왼쪽 3칸 → 위 2칸, 첫 값 있는 칸이 글자이고 다른 항목 칸이 아니면."""
    own = sheet.anchor(row, col)
    candidates = [(row, col - step) for step in range(1, _LABEL_LEFT_SPAN + 1) if col - step >= 1]
    for direction in (candidates, [(row - step, col) for step in range(1, _LABEL_UP_SPAN + 1) if row - step >= 1]):
        for r, c in direction:
            anchor = sheet.anchor(r, c)
            if anchor == own:
                continue
            value = sheet.raw(*anchor)
            if not has_value(value):
                continue
            if isinstance(value, str) and anchor not in occupied:
                return anchor
            break
    return None


def labels_for(sheet: Sheet, mapping: Mapping) -> tuple[Label, ...]:
    """샘플에서 이름표를 다시 계산한다. **화면이 보낸 이름표 글자를 쓰지 않는다.**"""
    occupied = _occupied(mapping)
    labels: list[Label] = []
    seen: set[tuple[int, int]] = set()
    for key in FIELD_KEYS:
        coord = mapping.fields.get(key)
        if coord is None:
            continue
        found = _label_for(sheet, *parse_cell(coord), occupied)
        if found is None or found in seen:
            continue
        seen.add(found)
        labels.append(Label(key, cell_name(*found), textnorm.clean(sheet.raw(*found))))
    if mapping.items is not None and mapping.items.start_row > 1:
        row = mapping.items.start_row - 1
        col = column_index_from_string(mapping.items.herb_name)
        anchor = sheet.anchor(row, col)
        value = sheet.raw(*anchor)
        if isinstance(value, str) and has_value(value) and anchor not in seen:
            labels.append(Label(ITEMS_LABEL, cell_name(*anchor), textnorm.clean(value)))
    return tuple(labels)


def form_matches(sheet: Sheet, labels: tuple[Label, ...]) -> bool:
    """이름표 **전부**가 같은 칸에 같은 글자로 있는가(점수·문턱값 없음 — 성공 조건 8)."""
    return all(textnorm.clean(sheet.text_at(label.cell)) == label.text for label in labels)


# --------------------------------------------------------------------------- 자동 인식(§5-2)


APP_MAPPING = Mapping(
    fields={
        "date": export.CELL_DATE,
        "chart_no": export.CELL_PATIENT_NO,
        "name": export.CELL_PATIENT_NAME,
        "formula_name": export.CELL_FORMULA_NAME,
        "formula_source": export.CELL_FORMULA_SOURCE,
        "chub_count": export.CELL_CHUB_COUNT,
        "dose_cc": export.CELL_DOSE_CC,
        "po_count": export.CELL_PO_COUNT,
        "total_herb_g": export.CELL_TOTAL_HERB_G,
        "total_liquid_cc": export.CELL_TOTAL_LIQUID_CC,
        "total_liquid2_cc": export.CELL_TOTAL_LIQUID_CC_2,
        "don_to_gram": export.CELL_DON_TO_GRAM,
        "payment_amount": export.CELL_PAYMENT_AMOUNT,
    },
    items=Items(
        start_row=sheetmap.ITEM_ROW_START,
        end_row=sheetmap.ITEM_ROW_END,
        herb_name=export.COL_HERB_NAME,
        processing=export.COL_PROCESSING,
        don=export.COL_DON,
        gram=export.COL_GRAM,
    ),
)


@lru_cache(maxsize=1)
def app_labels() -> tuple[Label, ...]:
    """내장 처방전 서식에서 잡은 이름표 — 앱 서식 지문. 이름표 글자를 코드에 다시 적지 않는다."""
    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(
            BytesIO(config.BUNDLED_TEMPLATE_PATH.read_bytes()), data_only=True, keep_links=False
        )
    return labels_for(Sheet(wb.worksheets[0]), APP_MAPPING)


def _value_cell_beside(sheet: Sheet, row: int, col: int) -> tuple[int, int]:
    """이름표 병합 범위 바로 오른쪽 칸, 비었으면 바로 아래 칸."""
    end_row, end_col = sheet.merge_end(row, col)
    right = sheet.anchor(row, end_col + 1)
    if has_value(sheet.raw(*right)):
        return right
    below = sheet.anchor(end_row + 1, col)
    if has_value(sheet.raw(*below)):
        return below
    return right


def _guess_by_labels(sheet: Sheet) -> Mapping | None:
    lookup = {syn: key for key, syns in SYNONYMS.items() for syn in syns}
    item_lookup = {syn: key for key, syns in _ITEM_HEADER_SYNONYMS.items() for syn in syns}
    fields: dict[str, str] = {}
    used: set[tuple[int, int]] = set()
    label_cells: set[tuple[int, int]] = set()
    items_header: tuple[int, int] | None = None
    for row, col in sheet.value_cells():
        value = sheet.raw(row, col)
        if not isinstance(value, str):
            continue
        key = _label_key(value)
        if items_header is None and item_lookup.get(key) == "herb_name":
            items_header = (row, col)
            label_cells.add((row, col))
            continue
        field_key = lookup.get(key)
        if field_key is None or field_key in fields:
            continue
        target = _value_cell_beside(sheet, row, col)
        label_cells.add((row, col))
        if target in used:
            continue  # 한 칸에 두 항목이 겹치면 뒤의 것을 비운다
        used.add(target)
        fields[field_key] = cell_name(*target)

    items = None
    if items_header is not None:
        header_row = sheet.merge_end(*items_header)[0]
        start_row = header_row + 1
        herb_col = items_header[1]
        cols: dict[str, str] = {"herb_name": get_column_letter(herb_col)}
        for (row, col) in sheet.value_cells():
            if row != items_header[0] or col == herb_col:
                continue
            value = sheet.raw(row, col)
            item_key = item_lookup.get(_label_key(value)) if isinstance(value, str) else None
            if item_key and item_key != "herb_name" and item_key not in cols:
                cols[item_key] = get_column_letter(col)
                label_cells.add((row, col))
        stops = used | label_cells
        end_row = start_row + _DEFAULT_ITEM_SPAN - 1
        for row in range(start_row, start_row + MAX_ITEM_SPAN):
            if sheet.anchor(row, herb_col) in stops:
                end_row = row - 1
                break
        if end_row >= start_row:
            items = Items(start_row=start_row, end_row=end_row, **cols)

    if not fields and items is None:
        return None
    mapping = Mapping(fields=fields, items=items)
    # 약재 표 범위와 겹친 단일 항목은 비운다.
    if items is not None:
        occupied_items = _occupied(Mapping(fields={}, items=items))
        mapping = Mapping(
            fields={k: v for k, v in fields.items() if parse_cell(v) not in occupied_items},
            items=items,
        )
    return mapping


def guess(sheet: Sheet) -> tuple[Mapping, str]:
    """자동 인식 — 앱 서식 지문 → 이름표 찾기 → 못 찾으면 빈 대응. ``(대응, 출처)``."""
    labels = app_labels()
    if labels and form_matches(sheet, labels):
        return APP_MAPPING, "app"
    found = _guess_by_labels(sheet)
    if found is not None:
        return found, "labels"
    return Mapping(fields={}), "none"


# --------------------------------------------------------------------------- 해석 값(resolve)


_NUMBER_KEYS = ("chub_count", "dose_cc", "po_count", "total_herb_g", "total_liquid_cc", "total_liquid2_cc", "don_to_gram")


def interpret(key: str, raw) -> tuple[str, str | None]:
    """항목 하나를 저장될 모양의 글자로. ``(값, 문제 문장)`` — 비면 ``("", None)``."""
    if key == "chart_no":
        text = chart_text(raw)
        if text is None:
            return "", "차트번호로 읽을 수 없음"
        return textnorm.chart_no(text), None
    text = cell_text(raw)
    if key == "date":
        if not textnorm.clean(text):
            return "", None
        parsed = rules.parse_pres_date_input(textnorm.clean(text))
        return ("", "날짜로 읽을 수 없음") if parsed is None else (parsed.isoformat(), None)
    if key in _NUMBER_KEYS:
        if not textnorm.clean(text):
            return "", None
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            return numfmt.format_exact(float(raw)), None
        number = rules.parse_number(text)
        return ("", "숫자로 읽을 수 없음") if number is None else (numfmt.format_exact(number), None)
    if key == "payment_amount":
        amount, payment_text = rules.split_payment(text)
        if amount is not None:
            return numfmt.format_exact(amount), None
        return payment_text or "", None
    return textnorm.clean(text), None


@dataclass(frozen=True)
class Resolved:
    key: str
    cell: str
    text: str
    value: str
    problem: str | None


def resolve(sheet: Sheet, mapping: Mapping) -> list[Resolved]:
    out: list[Resolved] = []
    for key in FIELD_KEYS:
        coord = mapping.fields.get(key)
        if coord is None:
            continue
        raw = sheet.raw_at(coord)
        value, problem = interpret(key, raw)
        out.append(Resolved(key, coord, cell_text(raw), value, problem))
    return out


# --------------------------------------------------------------------------- 저장 조건(§5-6)


def validate(mapping: Mapping, labels: tuple[Label, ...]) -> list[str]:
    """템플릿 저장 조건 — 핵심 경로만. 문장 목록이 비면 저장해도 된다."""
    problems: list[str] = []
    missing = [FIELD_LABELS[key] for key in REQUIRED_KEYS if key not in mapping.fields]
    if missing:
        problems.append(f"필수 항목의 칸을 정해 주세요({'·'.join(missing)}).")

    cells: dict[tuple[int, int], str] = {}
    for key, coord in mapping.fields.items():
        spot = parse_cell(coord)
        if spot in cells:
            problems.append(f"{FIELD_LABELS[cells[spot]]}와 {FIELD_LABELS[key]}의 칸이 겹칩니다.")
        cells.setdefault(spot, key)
    if mapping.items is not None:
        items = mapping.items
        if items.end_row < items.start_row:
            problems.append("약재 표의 끝 행이 시작 행보다 앞입니다.")
        elif items.end_row - items.start_row + 1 > MAX_ITEM_SPAN:
            problems.append(f"약재 표는 {MAX_ITEM_SPAN}행까지 정할 수 있습니다.")
        item_cols = list(items.columns().values())
        if len(set(item_cols)) != len(item_cols):
            problems.append("약재 표의 열이 서로 겹칩니다.")
        inside = _occupied(Mapping(fields={}, items=items))
        clashing = [FIELD_LABELS[key] for spot, key in cells.items() if spot in inside]
        if clashing:
            problems.append(f"약재 표와 칸이 겹칩니다({'·'.join(clashing)}).")
    if not labels:
        problems.append("이름표를 하나도 찾지 못했습니다 — 칸 옆에 항목 이름이 적힌 샘플을 넣어 주세요.")
    return problems


# --------------------------------------------------------------------------- DB 저장·읽기(§5-1)


def _body(mapping: Mapping, labels: tuple[Label, ...]) -> str:
    data = {"version": TEMPLATE_VERSION, **mapping.to_json(), "labels": [lb.to_json() for lb in labels]}
    return json.dumps(data, ensure_ascii=False)


def save(conn: sqlite3.Connection, mapping: Mapping, labels: tuple[Label, ...], now: str | None = None) -> Template:
    """갈아 끼워 저장하고 커밋한다 — 한 문장이라 원자적이다. 이전 템플릿은 남기지 않는다."""
    stamp = now or datetime.now().isoformat(timespec="seconds")
    conn.execute(
        "INSERT INTO import_template (id, body, saved_at) VALUES (1, ?, ?) "
        "ON CONFLICT(id) DO UPDATE SET body = excluded.body, saved_at = excluded.saved_at",
        (_body(mapping, labels), stamp),
    )
    conn.commit()
    return Template(mapping=mapping, labels=labels, saved_at=stamp)


def load(conn: sqlite3.Connection) -> Loaded:
    """저장된 템플릿. 판을 모르거나 깨졌으면 ``broken`` — 고쳐 쓰지 않는다."""
    row = conn.execute("SELECT body, saved_at FROM import_template WHERE id = 1").fetchone()
    if row is None:
        return Loaded(template=None)
    try:
        data = json.loads(row["body"])
        if data.get("version") != TEMPLATE_VERSION:
            return Loaded(template=None, broken=True)
        mapping = Mapping.from_json(data)
        labels = tuple(
            Label(str(item["for"]), str(item["cell"]), str(item["text"])) for item in data.get("labels") or []
        )
        if not all(is_cell(coord) for coord in mapping.fields.values()) or not all(
            is_cell(label.cell) for label in labels
        ):
            return Loaded(template=None, broken=True)
    except (ValueError, TypeError, KeyError, AttributeError):
        return Loaded(template=None, broken=True)
    return Loaded(template=Template(mapping=mapping, labels=labels, saved_at=row["saved_at"]))


# --------------------------------------------------------------------------- 격자(샘플 미리보기)


@dataclass(frozen=True)
class Grid:
    rows: int
    cols: int
    col_widths_px: list[int]
    row_heights_px: list[int]
    merges: list[dict[str, int]]
    cells: list[dict] = field(default_factory=list)
    truncated: bool = False


_DEFAULT_COL_WIDTH = 8.43
_DEFAULT_ROW_HEIGHT = 15.0


def grid(sheet: Sheet) -> Grid:
    """칸 모양 — 값 있는 칸과 병합 범위를 덮는 사각형(상한 120×40). 픽셀 환산은 서버가 한다."""
    ws = sheet.ws
    max_row = max_col = 0
    for row, col in sheet.value_cells():
        max_row, max_col = max(max_row, row), max(max_col, col)
    for merged in ws.merged_cells.ranges:
        max_row, max_col = max(max_row, merged.max_row), max(max_col, merged.max_col)
    truncated = max_row > GRID_MAX_ROWS or max_col > GRID_MAX_COLS
    rows, cols = min(max_row, GRID_MAX_ROWS), min(max_col, GRID_MAX_COLS)

    default_width = ws.sheet_format.defaultColWidth or ws.sheet_format.baseColWidth or _DEFAULT_COL_WIDTH
    default_height = ws.sheet_format.defaultRowHeight or _DEFAULT_ROW_HEIGHT
    widths = []
    for col in range(1, cols + 1):
        letter = get_column_letter(col)
        dim = ws.column_dimensions.get(letter) if letter in ws.column_dimensions else None
        width = dim.width if dim is not None and dim.width else default_width
        widths.append(int(round(float(width) * 7 + 5)))
    heights = []
    for row in range(1, rows + 1):
        dim = ws.row_dimensions.get(row) if row in ws.row_dimensions else None
        height = dim.height if dim is not None and dim.height else default_height
        heights.append(int(round(float(height) * 4 / 3)))

    merges = [
        {"r1": m.min_row, "c1": m.min_col, "r2": min(m.max_row, rows), "c2": min(m.max_col, cols)}
        for m in ws.merged_cells.ranges
        if m.min_row <= rows and m.min_col <= cols
    ]
    cells = [
        {"r": row, "c": col, "text": cell_text(sheet.raw(row, col))}
        for row, col in sheet.value_cells()
        if row <= rows and col <= cols
    ]
    return Grid(rows, cols, widths, heights, merges, cells, truncated)
