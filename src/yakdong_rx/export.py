"""저장된 처방 1건을 처방전 서식 xlsx로 발행한다 (ADR-001 결정 3·5·6).

이 모듈은 **값을 받아 칸에 넣는 일만 한다.** 계산(그램·약재총량·총물량)은 저장 전에 서버가
끝냈고, 발행은 그 저장값을 그대로 옮긴다 — 발행 시점에 다시 계산하지 않는다(ADR-001 §3-4).
DB를 읽지도 않는다. 호출자(001-N7)가 처방 한 행과 약재 행들을 넘긴다. ``sqlite3.Row``와
``dict`` 둘 다 받는다(키로 읽기만 한다).

발행물 저장 폴더·파일 이름·장부 기록도 이 모듈 몫이 아니다(001-N7). 여기서는 **대상 경로를
인자로 받고, 그 자리에 이미 파일이 있으면 덮지 않고 거절한다.** 원본의 보관 폴더 관행
(경로 채번·장부 대조·이름 바뀜 방어·옛 파일 무해화·스캔 잠금·되읽기 대조)은 그 병원의 폴더
구조를 전제한 것이라 걷어냈다. 되읽기 대조는 런타임이 아니라 테스트 안에서 한다(ADR-001 §5-2).

규칙 넷이 존재 이유다.

1. **쓰기는 zip 직접 패치다.** 서식의 ``xl/worksheets/sheet1.xml``과 도형 파트만 lxml로
   고쳐 zip을 다시 쓴다. openpyxl로 저장하지 않는다 — 원본의 옛 발행 도구가 openpyxl 저장으로
   **도형을 잃었고**, 이 서식에는 복용주의 9 + 참고 3 = 글상자 12개가 얹혀 있다. 부수 이득으로
   스타일·Sheet2·Sheet3·인쇄 설정이 **바이트 그대로** 남는다.
2. **계산 셀은 수식을 살린 채 캐시값을 덮어쓴다.** ``F5``의 배열수식
   ``<f t="array" ref="F5:F34">``이 사라지면 엑셀에서 그램 열이 죽는다. 반대로 캐시값이
   없으면 파일을 다시 읽는 쪽이 0을 본다. 둘 다 필요하다.
3. **도형의 글자는 한 글자도 쓰지 않는다.** 도형에 이름이 없어 글자가 곧 판독 키다. 강조는
   글자 조각(런)의 꾸밈 속성 값만 바꾼다 — 없던 서식 조각을 새로 만들어 넣지 않는다.
4. **예외 메시지·경고에 환자 정보·경로를 담지 않는다.** 화면에 그대로 나가는 문자열이다.
"""
from __future__ import annotations

import math
import os
import re
import tempfile
import zipfile
import zlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from lxml import etree

from . import drawing, sheetmap, textnorm

_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"

# 패치 대상 파트. 이 둘만 바꾸고 나머지 zip 항목은 손대지 않는다. 도형 파트의 경로·
# 네임스페이스·순회는 `drawing` 모듈이 정본이다.
SHEET_PART = "xl/worksheets/sheet1.xml"
DRAWING_PART = drawing.DRAWING_PART

# 복용주의·참고 강조 서식. **셀이 아니라 도형이다** — `sheet1.xml`만 고치면 강조가 영영
# 붙지 않는다.
#
# 컬러: 원본 보관 파일 실측(강조 런 907건 전수)이 정했다 — **빨강 `FF0000` + 굵게 `b="1"`가
# 언제나 함께** 간다. 색만 입히고 굵게를 빠뜨리면 원본과 다른 모양이 나온다.
# 흑백(결정 7): **검정 + 굵게 + 밑줄.** 흑백 프린터에서 빨강은 회색으로 나와 구분이 흐려지므로
# 굵기·밑줄 두 겹으로 가른다. 서식의 런은 전부 `u="none"`을 이미 갖고 있어 밑줄은 그 속성
# 값을 바꾸는 것이다(새 요소를 만들지 않는다).
_HIGHLIGHT_RGB = "FF0000"
_MONO_HIGHLIGHT_RGB = "000000"
_MONO_UNDERLINE = "sng"

# 단일 셀 좌표(001-N1 §4-1). 병합 셀은 **좌상단에만** 쓴다. 우측 계산 영역의 행 번호와
# 약재 행 범위는 화면과 함께 읽는 정본 `sheetmap`에서 가져온다 — 여기 다시 적지 않는다.
CELL_PATIENT_NO = "C1"        # 병합 C1:E1
CELL_DATE = "G1"              # 병합 G1:I1
CELL_PATIENT_NAME = "B2"      # 병합 B2:E2
CELL_FORMULA_SOURCE = "G2"    # 병합 G2:I2 — 출전
CELL_REFERENCE = "B3"         # 병합 B3:E3
CELL_FORMULA_NAME = "G3"      # 병합 G3:I3 — Code
CELL_ETC_CAUTION = "H12"      # 병합 H12:I14
CELL_MEMO = "G17"             # 병합 G17:I22
CELL_PAYMENT_DATE = "B35"     # 병합 B35:C35 — 라벨 문자열을 값으로 갈아끼운다(결정 5)
CELL_PAYMENT_AMOUNT = "F35"   # 병합 F35:G35 — 표시형식 `#,##0`은 셀 속성이 이미 갖고 있다
CELL_PAYMENT_METHOD = "H35"   # 병합 H35:I35 — 라벨 문자열을 값으로 갈아끼운다(결정 5)

(
    _ROW_CHUB,
    _ROW_DOSE,
    _ROW_PO,
    _ROW_MULTIPLIER,
    _ROW_TOTAL_HERB,
    _ROW_LIQUID1,
    _ROW_LIQUID2,
    _ROW_DON_TO_GRAM,
) = sheetmap.CALC_AREA_ROWS
CELL_CHUB_COUNT = f"H{_ROW_CHUB}"
CELL_DOSE_CC = f"H{_ROW_DOSE}"
CELL_PO_COUNT = f"H{_ROW_PO}"
# =H34*H24 — 배열수식 F열이 참조하는 곱수. 흰 글씨로 숨겨져 있고 화면에는 자리가 없다.
CELL_MULTIPLIER = f"H{_ROW_MULTIPLIER}"
CELL_TOTAL_HERB_G = f"H{_ROW_TOTAL_HERB}"         # =SUM(F5:F34)
CELL_TOTAL_LIQUID_CC = f"H{_ROW_LIQUID1}"         # 총물량 첫 줄
CELL_TOTAL_LIQUID_CC_2 = f"H{_ROW_LIQUID2}"       # 총물량 둘째 줄(라벨 없음)
CELL_LIQUID2_UNIT = f"I{_ROW_LIQUID2}"            # 둘째 줄 단위 글자 `cc`
CELL_DON_TO_GRAM = f"H{_ROW_DON_TO_GRAM}"

COL_HERB_NAME = "C"
COL_PROCESSING = "D"
COL_DON = "E"
COL_GRAM = "F"

# 엑셀 1900 날짜 체계의 기준일. 엑셀이 1900-02-29를 실재하는 날로 세는 버그 때문에
# 1900-03-01 이후 날짜는 **1899-12-30 기준 경과일수**와 맞는다(검산: 2026-07-24 → 46227).
_EXCEL_EPOCH = date(1899, 12, 30)

# XML 1.0이 문자로 허용하지 않는 코드포인트. **탭·개행·복귀는 남긴다.** 워드·한글에서 붙여넣은
# 소프트 줄바꿈(`\x0b`)이 자유 입력 칸을 타고 들어오는데, 그대로 `<is><t>`에 넣으면 lxml이
# `ValueError`를 던져 **발행이 사유 없는 500으로 죽는다.**
# 짝 없는 서로게이트(`\ud800`~`\udfff`)도 같은 부류다 — UTF-8로 인코딩되지 않아 직렬화에서 죽는다.
_XML_UNSAFE_RE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff￾￿]")

# 엑셀이 숫자 셀에서 정확히 보존하는 자릿수. 이보다 긴 숫자열 차트번호를 숫자로 쓰면 뒤가 잘린다.
_EXCEL_DIGITS = 15

# 서식 zip의 압축 해제 총량 상한. 함께 배포하는 서식은 100KB 남짓이다 — 사용자가 꽂은 서식이
# 압축 폭탄이어도 발행이 메모리를 다 먹으며 멈추지 않게 한다.
_MAX_TEMPLATE_BYTES = 50 * 1024 * 1024

# 서식 zip을 열고 읽을 때 손상·암호화·미지원 압축에서 나는 예외들. 전부 "서식을 열지 못했다"다.
_TEMPLATE_READ_ERRORS = (OSError, zipfile.BadZipFile, zlib.error, NotImplementedError, RuntimeError)

# 서식이 수식을 갖고 있는 계산 셀(34칸). 여기에는 `<v>`(캐시값)만 갈아끼우고 `<f>`는 남긴다.
_FORMULA_CACHE_CELLS = frozenset(
    {CELL_MULTIPLIER, CELL_TOTAL_HERB_G, CELL_TOTAL_LIQUID_CC, CELL_TOTAL_LIQUID_CC_2}
    | {f"{COL_GRAM}{r}" for r in range(sheetmap.ITEM_ROW_START, sheetmap.ITEM_ROW_END + 1)}
)

# 수식 칸을 "빈 글자를 내는 식"으로 바꾸라는 표시. 둘째 식을 끈 둘째 줄에만 쓴다 — 수식을 통째로
# 지우면 계산 순서 파트(`calcChain.xml`)가 수식 없는 칸을 가리켜 엑셀이 파일 복구를 띄운다.
_BLANK_FORMULA = object()

_PAYMENT_METHOD_TEXT = {
    "cash": sheetmap.PAYMENT_METHOD_CASH_TEXT,
    "card": sheetmap.PAYMENT_METHOD_CARD_TEXT,
}


class ExportRejected(Exception):
    """발행을 수행하지 않고 거절했다. 대상 경로에는 아무 파일도 남지 않는다.

    메시지는 **화면 표시 전용**이며 환자 정보·경로를 담지 않는다.
    """


class ExportTargetExists(ExportRejected):
    """대상 이름에 이미 파일이 있어 거절했다. 호출자는 이것만 잡아 다음 이름으로 다시 시도한다
    — 메시지 문구로 가르지 않는다."""


_TARGET_EXISTS_MESSAGE = "발행하려는 자리에 이미 파일이 있습니다 — 덮어쓰지 않았습니다."


@dataclass(frozen=True)
class ExportResult:
    warnings: list[str]          # 발행을 막지 않는 알림 — 화면에 그대로 보인다
    missing_highlights: int      # 서식에서 찾지 못했거나 칠하지 못한 강조 문구 개수(결정 6-2)


# --------------------------------------------------------------------------- 값 변환


def _text(value) -> str | None:
    """셀에 넣을 문자열. 빈 값은 ``None``(= 빈 셀)이다.

    **XML이 허용하지 않는 제어문자를 걷어낸다.** 값을 통째로 버리지 않고 그 문자만 뺀다 —
    메모 한 글자 때문에 발행이 막히는 것보다 낫고, 어차피 엑셀 셀에 표시될 수 없는 문자다.
    """
    if value is None:
        return None
    text = _XML_UNSAFE_RE.sub("", textnorm.nfc(value)).strip()
    return text or None


def _number(value) -> float | None:
    """셀에 넣을 숫자. ``None``·비유한수·숫자로 읽히지 않는 값은 ``None``(= 빈 셀)이다."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _zero(value) -> float:
    """엑셀이 빈 셀을 0으로 참조하는 규칙을 계산 셀에 적용한다."""
    number = _number(value)
    return 0.0 if number is None else number


def _chart_value(value):
    """차트번호 셀(`C1`)에 넣을 값 — 숫자로 읽히면 **숫자**다.

    **앞의 0은 여기서 사라진다**(``0123`` → ``123``). 원본 보관 관례로 용인된 표시 손실이고
    저장 손실이 아니다(ADR-001 §2-2) — DB의 차트번호는 이 변환을 지나지 않는다.

    ``isdecimal()``이지 ``isdigit()``이 아니다 — 윗첨자류(``"²"``)는 ``isdigit()``을 통과시키지만
    ``int()``가 ``ValueError``로 터진다. 15자리를 넘는 숫자열은 엑셀이 뒤를 잘라 표시하므로
    문자열로 둔다.
    """
    text = _text(value)
    if text is None:
        return None
    return int(text) if text.isdecimal() and len(text) <= _EXCEL_DIGITS else text


def _iso_date(value) -> date | None:
    """ISO8601 날짜 문자열(``2026-09-02``)을 읽는다. 못 읽으면 ``None``."""
    text = _text(value)
    if text is None:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _date_serial(value: date) -> int:
    """날짜 → 엑셀 일련번호(`G1`에 넣는 값).

    문자열이 아니라 **날짜 값**으로 넣는다(원본 보관 파일 실측). 화면에 어떻게 찍히는지는
    서식 파일의 셀 속성(`G1`의 표시형식)이 정하고, 우리는 그 속성을 그대로 보존한다.
    """
    return (value - _EXCEL_EPOCH).days


def _payment_date_text(value: date) -> str:
    """결제일 칸(`B35`) 표기 — ``9 월   2 일``. 공백 폭은 `sheetmap`의 숫자에서 조립한다."""
    return (
        f"{value.month}"
        + " " * sheetmap.PAYMENT_DATE_MONTH_LEAD_GAP
        + "월"
        + " " * sheetmap.PAYMENT_DATE_MONTH_TRAIL_GAP
        + f"{value.day}"
        + " " * sheetmap.PAYMENT_DATE_DAY_TRAIL_GAP
        + "일"
    )


def _number_text(value) -> str:
    """숫자 셀의 ``<v>`` 텍스트. 정수로 떨어지는 실수는 소수점 없이 쓴다."""
    if isinstance(value, float) and value == int(value):
        return str(int(value))
    return str(value)


# --------------------------------------------------------------------------- 셀 기입 맵


def _cell_updates(
    prescription: Mapping,
    items: Sequence[Mapping],
    *,
    payment_print: bool,
    liquid2_enabled: bool,
    warnings: list[str],
) -> dict[str, object]:
    """처방 1건 → 좌표별 셀 값. **약재 30행 전부**를 명시적으로 채운다(ADR-001 §5-5).

    약재가 없는 행까지 쓰는 것은 의도다 — 서식에 남은 값이 발행물로 새지 않고, 행이 밀렸는지가
    파일 자체로 드러난다. 그램 0도 **빈 셀이 아니라 0**으로 쓴다 — 서식의 조건부 서식이
    `F5:F34`의 0을 흰 글씨로 감추는데, 빈 셀로 두면 그 동작이 달라진다.

    결제일·결제수단은 **값이 있고 인쇄가 켜져 있을 때만** 칸을 쓴다. 그 밖에는 칸을 건드리지
    않아 서식 원문(`월        일`·`현금 / 카드`)이 그대로 남는다 — 손으로 적던 지금 동작이다.
    값이 있는데 읽지 못했으면 원문을 두되 ``warnings``에 알린다 — 조용히 빠뜨리지 않는다.
    """
    pres_date = _iso_date(prescription["date"])
    payment_text = _text(prescription["payment_text"])
    updates: dict[str, object] = {
        CELL_PATIENT_NO: _chart_value(prescription["patient_no"]),
        # 날짜를 읽지 못하면 원문을 문자열로 싣는다 — 말없이 비우지 않는다.
        CELL_DATE: _date_serial(pres_date) if pres_date else _text(prescription["date"]),
        CELL_PATIENT_NAME: _text(prescription["patient_name"]),
        CELL_FORMULA_SOURCE: _text(prescription["formula_source"]),
        CELL_REFERENCE: _text(prescription["reference"]),
        CELL_FORMULA_NAME: _text(prescription["formula_name"]),
        CELL_ETC_CAUTION: _text(prescription["etc_caution"]),
        CELL_MEMO: _text(prescription["memo"]),
        CELL_CHUB_COUNT: _number(prescription["chub_count"]),
        CELL_DOSE_CC: _number(prescription["dose_cc"]),
        CELL_PO_COUNT: _number(prescription["po_count"]),
        # 숨김 곱수 = 환산 1돈 × 첩수. 서식의 식(`=H34*H24`) 그대로이고 F열 배열수식의 캐시값과
        # 맞물리는 값이다(총물량 계산과는 다르다 — 계산 규칙이 아니라 서식 식의 캐시값이다).
        CELL_MULTIPLIER: _zero(prescription["don_to_gram"]) * _zero(prescription["chub_count"]),
        # 수식 칸 넷은 값이 비어 있으면 **0**을 캐시값으로 쓴다 — `None`이면 `<v>`가 지워지고
        # `<f>`만 남아 "수식과 캐시값을 둘 다 남긴다"(ADR-001 §5-5 ③)가 깨진다. 특히 둘째 줄은
        # 칸을 비우면 서식 사본의 캐시값(300)이 그대로 인쇄된다(§3-5). 둘째 식을 끈 동안은
        # 아래에서 둘째 줄을 통째로 비운다.
        CELL_TOTAL_HERB_G: _zero(prescription["total_herb_g"]),
        CELL_TOTAL_LIQUID_CC: _zero(prescription["total_liquid_cc"]),
        CELL_TOTAL_LIQUID_CC_2: _zero(prescription["total_liquid2_cc"]),
        # 서식 `H34`의 리터럴 4를 **조건 없이 언제나** 덮는다 — 값이 기본값과 같아도 쓴다
        # (ADR-001 §5-2 4번). 안 쓰면 서식 리터럴이 새어 나온다.
        CELL_DON_TO_GRAM: _number(prescription["don_to_gram"]),
        # 결제 칸은 금액 전용이 아니다 — 글자(`자보`·`건보`)면 문자열 셀로 나간다. 서식이 물려
        # 둔 표시형식 `#,##0`은 문자열 셀에서 무시되므로 스타일을 손대지 않는다.
        CELL_PAYMENT_AMOUNT: (
            payment_text if payment_text is not None else _number(prescription["payment_amount"])
        ),
    }

    if not liquid2_enabled:
        # 둘째 식을 끈 동안 화면에 둘째 줄이 없다 — 종이에도 `0 cc`를 남기지 않는다(원장님 2026-10-05).
        updates[CELL_TOTAL_LIQUID_CC_2] = _BLANK_FORMULA
        updates[CELL_LIQUID2_UNIT] = None

    if payment_print:
        payment_date = _iso_date(prescription["payment_date"])
        if payment_date is not None:
            updates[CELL_PAYMENT_DATE] = _payment_date_text(payment_date)
        elif _text(prescription["payment_date"]) is not None:
            warnings.append("결제일을 읽지 못해 발행물에 싣지 않았습니다.")
        method = prescription["payment_method"]
        method_text = _PAYMENT_METHOD_TEXT.get(method)
        if method_text is not None:
            updates[CELL_PAYMENT_METHOD] = method_text
        elif method is not None:
            warnings.append("결제수단을 읽지 못해 발행물에 싣지 않았습니다.")

    for offset in range(sheetmap.ITEM_ROW_COUNT):
        sheet_row = sheetmap.ITEM_ROW_START + offset
        item = items[offset] if offset < len(items) else None
        updates[f"{COL_HERB_NAME}{sheet_row}"] = _text(item["herb_name"]) if item else None
        updates[f"{COL_PROCESSING}{sheet_row}"] = _text(item["processing"]) if item else None
        updates[f"{COL_DON}{sheet_row}"] = _number(item["don"]) if item else None
        updates[f"{COL_GRAM}{sheet_row}"] = _zero(item["gram"]) if item else 0.0

    return updates


def _highlight_labels(prescription: Mapping) -> list[str]:
    """저장된 태그 키 목록(쉼표 구분) → 강조할 도형 글자 목록.

    모르는 키는 건너뛴다 — 손으로 넣은 값에 모르는 키가 있어도 발행이 죽지 않게 한다.
    """
    labels: list[str] = []
    for column in ("caution_tags", "reference_tags"):
        for key in str(prescription[column] or "").split(","):
            label = sheetmap.TAG_LABEL_BY_KEY.get(key.strip())
            if label is not None and label not in labels:
                labels.append(label)
    return labels


# --------------------------------------------------------------------------- XML 패치


def _col_to_num(col: str) -> int:
    num = 0
    for c in col.upper():
        num = num * 26 + (ord(c) - ord("A") + 1)
    return num


def _template_row_number(row_elem) -> int:
    """서식 시트의 ``<row r="…">`` 번호. 숫자가 아니면 손상된 서식으로 보고 거절한다."""
    raw = row_elem.get("r") or ""
    if not raw.isdecimal():
        raise ExportRejected("처방전 서식의 시트 구조를 읽지 못했습니다 — 서식 파일을 확인해 주세요.")
    return int(raw)


def _row_of(coord: str) -> int:
    return int("".join(c for c in coord if c.isdecimal()))


def _set_cell(row_elem, coord: str, value, *, keep_formula: bool = False) -> None:
    """셀 하나를 채운다. 문자열 → ``inlineStr``, 숫자 → ``<v>``, ``None`` → 빈 셀.

    ``keep_formula``이면 ``<f>``를 남기고 ``<v>``만 갈아끼운다 — ``F5:F34``에 값을 쓰므로 그대로
    지우면 ``F5``의 배열수식이 삭제된다.

    ``s``(스타일) 속성은 언제나 보존한다 — 표시형식(`G1`의 날짜, `F35`의 ``#,##0``)과 테두리가
    전부 그 속성에 걸려 있다.
    """
    col_num = _col_to_num("".join(c for c in coord if c.isalpha()))

    cell = None
    insert_before = None
    for c in row_elem.findall(f"{{{_NS}}}c"):
        if c.get("r") == coord:
            cell = c
            break
        c_col = "".join(ch for ch in c.get("r", "") if ch.isalpha())
        if _col_to_num(c_col) > col_num and insert_before is None:
            insert_before = c

    if cell is None:
        cell = etree.Element(f"{{{_NS}}}c")
        cell.set("r", coord)
        if insert_before is not None:
            insert_before.addprevious(cell)
        else:
            row_elem.append(cell)

    cell.attrib.pop("t", None)
    for child in list(cell):
        if keep_formula and child.tag == f"{{{_NS}}}f":
            continue
        if child.tag in (f"{{{_NS}}}v", f"{{{_NS}}}is", f"{{{_NS}}}f"):
            cell.remove(child)

    if value is None:
        pass  # 빈 셀 — 스타일만 남긴다
    elif value is _BLANK_FORMULA:
        # 식과 캐시값을 둘 다 빈 글자로 맞춘다 — 엑셀이 다시 계산해도 빈 칸 그대로다.
        # 수식 칸이라 위에서 서식의 `<f>`를 남겼으므로 여기서 걷어 내고 새 식을 넣는다.
        for child in list(cell):
            if child.tag == f"{{{_NS}}}f":
                cell.remove(child)
        cell.set("t", "str")
        etree.SubElement(cell, f"{{{_NS}}}f").text = '""'
        etree.SubElement(cell, f"{{{_NS}}}v").text = ""
    elif isinstance(value, str):
        # `<f>`를 남긴 셀에 문자열을 넣는 조합은 만들지 않는다(계산 셀은 전부 숫자다).
        cell.set("t", "inlineStr")
        is_elem = etree.SubElement(cell, f"{{{_NS}}}is")
        etree.SubElement(is_elem, f"{{{_NS}}}t").text = value
    else:
        etree.SubElement(cell, f"{{{_NS}}}v").text = _number_text(value)


def _parse_part(xml_bytes: bytes):
    """서식 파트를 ``drawing.PARSER``로 읽는다. **DOCTYPE이 있는 파트는 거절한다.**

    파서가 외부 개체를 해석하지 않아 파일 내용은 새지 않지만, 해석하지 않은 개체 참조가
    트리에 남고 직렬화 때 선언만 빠져 **정의되지 않은 개체를 가진 XML**이 발행물에 실린다.
    엑셀이 만든 xlsx 파트에는 DOCTYPE이 없으므로 있으면 손댄 서식으로 보고 발행하지 않는다.
    """
    root = etree.fromstring(xml_bytes, parser=drawing.PARSER)
    if root.getroottree().docinfo.doctype:
        raise ExportRejected("처방전 서식 파일을 읽지 못했습니다 — 서식 파일을 확인해 주세요.")
    return root


def _patch_sheet_xml(xml_bytes: bytes, cell_updates: dict) -> bytes:
    """``sheet1.xml`` 바이트에 셀 값을 반영해 돌려준다."""
    root = _parse_part(xml_bytes)
    sheet_data = root.find(f"{{{_NS}}}sheetData")
    if sheet_data is None:
        raise ExportRejected("처방전 서식의 시트 구조를 읽지 못했습니다 — 서식 파일을 확인해 주세요.")

    row_map: dict[int, dict] = {}
    for coord, value in cell_updates.items():
        row_map.setdefault(_row_of(coord), {})[coord] = value

    for row_elem in sheet_data.findall(f"{{{_NS}}}row"):
        updates = row_map.pop(_template_row_number(row_elem), None)
        if updates is None:
            continue
        for coord, value in updates.items():
            _set_cell(row_elem, coord, value, keep_formula=coord in _FORMULA_CACHE_CELLS)

    # 서식에 없는 행은 만들어 넣는다(행 번호 오름차순 자리를 지킨다).
    if row_map:
        all_rows = sheet_data.findall(f"{{{_NS}}}row")
        for row_num in sorted(row_map):
            insert_before = next(
                (el for el in all_rows if _template_row_number(el) > row_num), None
            )
            row_elem = etree.Element(f"{{{_NS}}}row")
            row_elem.set("r", str(row_num))
            if insert_before is not None:
                insert_before.addprevious(row_elem)
            else:
                sheet_data.append(row_elem)
            for coord, value in row_map[row_num].items():
                _set_cell(row_elem, coord, value, keep_formula=coord in _FORMULA_CACHE_CELLS)

    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _patch_drawing_xml(
    xml_bytes: bytes, labels: list[str], *, mono_print: bool
) -> tuple[bytes, list[str], int]:
    """``drawing1.xml``의 해당 글상자 글자 조각을 강조 모양으로 바꿔 돌려준다.

    반환값은 ``(바이트, 경고, 강조 미검출 개수)``다.

    **되돌리기를 따로 하지 않는다** — 매번 서식 원본을 새로 복사하므로 시작 상태는 언제나 전부
    검정·보통 굵기·밑줄 없음이다.

    짚지 못한 라벨은 예외가 아니라 **경고와 개수**로 돌려준다. 값(약재·수량·금액)은 전부 제대로
    실린 채 강조만 빠진 상태이므로, 여기서 발행을 막으면 서식 글자 한 자 바뀐 일로 진료가
    멈춘다. 대신 조용히 넘기지도 않는다(결정 6-2).

    **없는 서식 조각을 만들어 넣지 않는다.** 서식의 12개 도형은 런마다 ``rPr``과 ``solidFill``을
    갖고 있다. 구조가 다른 도형이 들어오면 색을 새로 만들어 끼우는 대신 **그 도형 전체를 건드리지
    않고 경고**한다 — DrawingML은 ``rPr``의 자식 순서가 스키마로 고정돼 있어 잘못 끼우면 엑셀이
    파일을 손상으로 본다. ``b``·``u``는 ``rPr``의 속성이라 순서 문제가 없다.
    """
    if not labels:
        return xml_bytes, [], 0

    root = _parse_part(xml_bytes)
    # 라벨도 도형 글자와 같은 정규화를 지난다 — `drawing.iter_shapes`가 글자를 NFC로 돌려주는데
    # 여기서 원문 그대로 대면 자모 분해형 라벨이 영영 안 짚힌다.
    remaining = [textnorm.nfc(label) for label in labels]
    malformed: list[str] = []
    rgb = _MONO_HIGHLIGHT_RGB if mono_print else _HIGHLIGHT_RGB
    for _shape, runs, text in drawing.iter_shapes(root):
        if text not in remaining:
            continue
        remaining.remove(text)

        fills = [run.find(f"{{{drawing.NS_A}}}rPr/{{{drawing.NS_A}}}solidFill") for run in runs]
        if any(fill is None for fill in fills):
            malformed.append(text)
            continue
        for run, fill in zip(runs, fills):
            rpr = run.find(f"{{{drawing.NS_A}}}rPr")
            rpr.set("b", "1")
            if mono_print:
                rpr.set("u", _MONO_UNDERLINE)
            for child in list(fill):
                fill.remove(child)
            etree.SubElement(fill, f"{{{drawing.NS_A}}}srgbClr").set("val", rgb)

    warnings = [
        f"복용주의·참고의 '{label}' 항목을 서식에서 찾지 못해 강조가 빠졌습니다."
        for label in remaining
    ] + [
        f"복용주의·참고의 '{label}' 글상자 구조가 서식과 달라 강조를 입히지 못했습니다."
        for label in malformed
    ]
    patched = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    return patched, warnings, len(remaining) + len(malformed)


def _read_template(template: Path) -> list[tuple[zipfile.ZipInfo, bytes]]:
    """서식 zip의 항목을 **한 번에 전부** 읽어 둔다. 손상·과대·암호화면 거절한다.

    두 번 열지 않는다 — 처음 읽을 때 멀쩡하던 서식이 다시 쓸 때 깨진 것으로 드러나면 그 예외가
    다른 자리에서 터진다. 항목을 디스크에 풀지 않으므로 항목 이름의 경로 탈출은 닿지 않는다.
    """
    try:
        with zipfile.ZipFile(template, "r") as archive:
            infos = archive.infolist()
            if sum(info.file_size for info in infos) > _MAX_TEMPLATE_BYTES:
                raise ExportRejected(
                    "처방전 서식 파일이 너무 큽니다 — 서식 파일을 확인해 주세요."
                )
            return [(info, archive.read(info.filename)) for info in infos]
    except _TEMPLATE_READ_ERRORS:
        raise ExportRejected("처방전 서식 파일을 열지 못했습니다 — 서식 파일을 확인해 주세요.") from None


def _rewrite_zip(entries: list[tuple[zipfile.ZipInfo, bytes]], dst: Path, parts: dict[str, bytes]) -> None:
    """서식 항목을 ``dst``로 다시 쓰되 ``parts``의 파트만 교체한다.

    나머지 항목은 ``ZipInfo``째로 다시 써 **압축 방식·타임스탬프까지 그대로** 옮긴다.
    """
    with zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for info, data in entries:
            patched = parts.get(info.filename)
            zout.writestr(info, data if patched is None else patched)


def _place(tmp: Path, target: Path) -> None:
    """완성된 임시 파일을 ``target`` 이름으로 놓는다. **대상이 있으면 덮지 않고 거절한다.**

    하드링크를 먼저 쓴다 — 대상이 있으면 운영체제가 그 자리에서 실패시켜 확인과 놓기 사이의
    틈이 없다. `Path.rename`은 맥·리눅스에서 대상을 조용히 덮으므로 기본 경로로 쓰지 않는다.
    하드링크를 못 만드는 볼륨(FAT·exFAT 외장 디스크, 일부 네트워크 드라이브)에서만 확인 후
    이름 바꾸기로 물러선다 — 그때 남는 틈은 감수한다(한 대에서 한 사람이 쓰는 앱이다).
    """
    try:
        os.link(tmp, target)
        return
    except FileExistsError:
        raise ExportTargetExists(_TARGET_EXISTS_MESSAGE) from None
    except OSError:
        pass
    if target.exists():
        raise ExportTargetExists(_TARGET_EXISTS_MESSAGE)
    try:
        tmp.rename(target)  # 윈도우는 대상이 있으면 여기서 실패한다
    except FileExistsError:
        raise ExportTargetExists(_TARGET_EXISTS_MESSAGE) from None


# --------------------------------------------------------------------------- 진입점


def export_prescription(
    prescription: Mapping,
    items: Sequence[Mapping],
    *,
    template: Path,
    target: Path,
    payment_print: bool,
    mono_print: bool,
    liquid2_enabled: bool,
) -> ExportResult:
    """처방 1건을 ``target``에 xlsx로 발행한다.

    ``prescription``은 처방 한 행이다. 아래 키는 **모두 필수다**(값은 ``None``이어도 된다 —
    빠진 키는 ``KeyError``로 드러나게 둔다. 부르는 쪽의 조회 컬럼 누락을 조용히 넘기지 않는다): ``patient_no``·``patient_name``·``date``(ISO)·
    ``formula_name``·``formula_source``·``reference``·``etc_caution``·``memo``·``chub_count``·
    ``dose_cc``·``po_count``·``don_to_gram``·``total_herb_g``·``total_liquid_cc``·
    ``total_liquid2_cc``·``payment_amount``·``payment_text``·``payment_date``(ISO)·
    ``payment_method``(``'cash'``|``'card'``|``None``)·``caution_tags``·``reference_tags``.
    ``items``는 약재 행을 저장 순서대로 — 키 ``herb_name``·``processing``·``don``·``gram``.

    ``payment_print``·``mono_print``·``liquid2_enabled``는 발행 시점의 설정값이다(처방에 저장하지
    않는다, ADR-001 §1-5). 둘째 식이 꺼져 있으면 둘째 줄(숫자·``cc``)을 비운다.

    **실패하면 ``target``에 아무것도 남기지 않는다.** 순서는 서식·저장 폴더 확인 → 같은 폴더의
    임시 파일에 완성 → 놓기(:func:`_place`)다. 놓는 순간 대상이 있으면 덮지 않고 거절한다.
    """
    if not template.is_file():
        raise ExportRejected("처방전 서식 파일을 찾지 못했습니다 — 설정의 서식 경로를 확인해 주세요.")
    if not target.parent.is_dir():
        raise ExportRejected("발행물 저장 폴더를 찾지 못했습니다 — 설정의 저장 폴더를 확인해 주세요.")
    if target.exists():
        raise ExportTargetExists(_TARGET_EXISTS_MESSAGE)

    warnings: list[str] = []
    if len(items) > sheetmap.ITEM_ROW_COUNT:
        warnings.append(
            f"약재가 {sheetmap.ITEM_ROW_COUNT}줄을 넘어 뒤의 "
            f"{len(items) - sheetmap.ITEM_ROW_COUNT}줄이 발행물에 실리지 않았습니다."
        )

    labels = _highlight_labels(prescription)
    entries = _read_template(template)
    data_by_name = {info.filename: data for info, data in entries}
    sheet_xml = data_by_name.get(SHEET_PART)
    if sheet_xml is None:
        raise ExportRejected("처방전 서식에서 시트를 찾지 못했습니다 — 서식 파일을 확인해 주세요.")
    drawing_xml = data_by_name.get(DRAWING_PART) if labels else None

    missing = 0
    try:
        parts = {
            SHEET_PART: _patch_sheet_xml(
                sheet_xml,
                _cell_updates(
                    prescription,
                    items,
                    payment_print=payment_print,
                    liquid2_enabled=liquid2_enabled,
                    warnings=warnings,
                ),
            )
        }
        if labels and drawing_xml is None:
            # 강조할 항목이 있는데 도형 파트가 없다 = 서식이 글상자를 잃은 상태다.
            # 값은 정상이므로 발행은 진행하고 경고만 낸다.
            missing = len(labels)
            warnings.append(
                "처방전 서식에서 복용주의 글상자를 찾지 못해 강조가 빠졌습니다 — "
                "서식 파일을 확인해 주세요."
            )
        elif drawing_xml is not None:
            parts[DRAWING_PART], drawing_warnings, missing = _patch_drawing_xml(
                drawing_xml, labels, mono_print=mono_print
            )
            warnings.extend(drawing_warnings)
    except etree.XMLSyntaxError:
        raise ExportRejected("처방전 서식 파일을 읽지 못했습니다 — 서식 파일을 확인해 주세요.") from None

    # 임시 파일은 대상과 **같은 폴더**에 둔다 — 같은 볼륨이라 놓기가 한 번에 끝나고, 반쯤 쓴
    # 파일이 대상 이름으로 보이는 순간이 없다. 이름은 매번 새로 받는다 — 고정 이름이면 같은
    # 대상으로 겹친 두 발행이 서로의 임시 파일을 지운다.
    try:
        fd, tmp_name = tempfile.mkstemp(prefix=".발행중-", suffix=".tmp", dir=target.parent)
        os.close(fd)
    except OSError:
        raise ExportRejected(
            "발행물을 저장 폴더에 쓰지 못했습니다 — 설정의 저장 폴더를 확인해 주세요."
        ) from None
    tmp = Path(tmp_name)
    try:
        _rewrite_zip(entries, tmp, parts)
        _place(tmp, target)
    except OSError:
        raise ExportRejected(
            "발행물을 저장 폴더에 쓰지 못했습니다 — 설정의 저장 폴더를 확인해 주세요."
        ) from None
    finally:
        # 윈도우에서는 백신·색인 프로그램이 방금 만든 파일을 잠시 붙들어 지우기가 실패할 수
        # 있다. 그 실패가 위의 결과(성공이든 거절이든)를 덮지 않게 한다.
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass

    return ExportResult(warnings=warnings, missing_highlights=missing)
