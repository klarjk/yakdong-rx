"""처방전 계산 정본.

- 돈↔그램 환산 · 약재총량 · 총물량 두 줄의 계산 정본은 이 모듈이다. 계산은 서버가 하고
  화면은 미리보기만 한다 — **저장되는 값은 이 모듈이 다시 계산한 값이다**(클라이언트 계산값을
  저장하지 않는다).
- 식은 서식 엑셀에 들어 있는 식을 그대로 옮긴 것이다. 곱수 = 환산 1돈 × 첩수,
  그램 = 돈 × 곱수, 약재총량 = Σ그램, 총물량 = 약재총량 × 계수 + 용량 × 포수 + 상수.
  총물량의 계수·상수는 **설정에서 온다**(ADR-001 결정 3). 기본값(1.35·800 / 2·300)은
  스키마 ``DEFAULT``에만 있고 이 모듈에는 없다.
- **이 모듈은 설정을 스스로 읽지 않는다.** 호출자가 요청 단위 스냅샷
  (``settings.Settings``·``settings.MedicineKind``)을 인자로 넘긴다(ADR-001 §1-4). 전역을
  읽는 계산 함수는 "같은 입력에 같은 결과"를 못박는 회귀 테스트를 흔든다.
- **기본값을 고를 때 ``or``를 쓰지 않는다.** 환산 1돈 ``0``은 유효하게 읽힌 값이고, ``or``는
  그것을 조용히 기본값으로 바꾼다. 비었는지는 ``None`` 검사로만 본다.
- **경고는 예외가 아니라 반환값**이다. 숫자로 읽을 수 없는 입력이 들어와도 500을 내지 않고
  그 값을 0으로 취급한 뒤 경고 문구를 담아 돌려준다 — 진료 중에 화면이 죽으면 안 된다.
- **첩수 자동 산정은 이식하지 않았다**(원장님 결정 2026-09-02). 목표 총량 구간이 한 원장의
  임상 습관이라 보편 규칙이 아니다. 약종은 첩수·용량·포수를 고정값으로 담는 프리셋이다.
"""
from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from yakdong_rx import numfmt, textnorm
from yakdong_rx.settings import MedicineKind, Settings
from yakdong_rx.sheetmap import ITEM_ROW_COUNT

# 폼 필드명 → 경고 문구에 쓸 한글 라벨.
_FIELD_LABELS = {
    "chub_count": "첩수",
    "dose_cc": "용량",
    "po_count": "포수",
    "don_to_gram": "환산 1돈 =",
}

# 자유 입력 칸의 길이 상한(문자 수). 저장 전 검증(`validate_for_save`)이 이 값으로 **막는다**
# — 자르지 않는다. 말없이 잘린 의무기록이 저장되는 것이 이 앱의 최상위 금기다.
MAX_SHORT_TEXT = 40
MAX_LONG_TEXT = 200

# 길이를 보는 단일값 칸 — `(폼 필드명, 화면 라벨, 상한)`. 값은 문구에 담지 않는다(로그·화면
# 경고에 환자 정보가 새지 않게). 차트번호·환자 이름은 여기 없다 — 저장 요청은 환자 번호
# (`patient_id`)만 보내고 이름·차트번호는 서버가 환자 마스터에서 복사한다(ADR-001 §2-3).
_TEXT_LIMITS: tuple[tuple[str, str, int], ...] = (
    ("formula_name", "처방명", MAX_SHORT_TEXT),
    ("formula_source", "처방 출전", MAX_SHORT_TEXT),
    ("reference", "참고", MAX_LONG_TEXT),
    ("etc_caution", "기타주의", MAX_LONG_TEXT),
    ("memo", "메모", MAX_LONG_TEXT),
)


@dataclass
class Computed:
    """재계산 결과 — 표시 문자열과 반올림 전 원값을 함께 담는다.

    ``grams``·``total_*`` 문자열은 표시용이다(:func:`numfmt.format_display`). ``grams``의
    ``None``은 "약재명이 없어서"가 아니라 **계산 결과가 0이라서**다 — 서식의 조건부 서식
    (그램 열이 0이면 흰 글씨)을 화면에 옮긴 것이다.

    **DB에 넣는 것은 ``raw_*`` 쪽이다.** 표시 문자열을 다시 float로 읽으면 소수 첫째 자리에서
    잘린 값이 의무기록에 남는다.
    """

    grams: list[str | None]        # 행별 그램 표시 문자열 (계산값이 0이면 None → 빈칸)
    total_herb_g: str              # 약재총량 표시 문자열
    total_liquid_cc_1: str         # 총물량 첫째 줄 표시 문자열
    total_liquid_cc_2: str         # 총물량 둘째 줄 표시 문자열
    warnings: list[str] = field(default_factory=list)  # 경고 (예외 대신 반환값)
    raw_grams: list[float] = field(default_factory=list)
    raw_total_herb_g: float = 0.0
    raw_total_liquid_cc_1: float = 0.0
    # 둘째 줄도 원값을 낸다 — 공개판은 둘째 줄에도 DB 컬럼이 있다(ADR-001 §3-4).
    raw_total_liquid_cc_2: float = 0.0


def parse_number(raw) -> float | None:
    """문자열을 실수로 읽는다. 빈 문자열·``None``·비숫자는 ``None``을 돌려준다(예외를 던지지 않는다).

    ``"inf"``·``"nan"``·``"1e400"``처럼 ``float()``는 통과하지만 유한하지 않은 값도 ``None``으로
    취급한다 — 그대로 두면 표시 직전 반올림에서 ``OverflowError``/``ValueError``가 나 500으로
    샌다(진료 중 화면 먹통).
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    return value


# 처방일 입력 형태. 구분자는 `.` 또는 `-` 하나이고 **양쪽이 같아야 한다**(역참조 `\2`) —
# `2026.07-24` 같은 반쪽 입력을 통과시키면 사용자가 오타를 알아챌 기회가 사라진다.
# 연도는 4자리 강제다: `26.7.24`를 받아 세기를 추정하면 1926년과 2026년이 조용히 갈린다.
_PRES_DATE_RE = re.compile(r"^(\d{4})([.\-])(\d{1,2})\2(\d{1,2})$")


def parse_pres_date(raw) -> date | None:
    """처방일 문자열을 ``date``로 읽는다. 읽을 수 없으면 ``None``(예외를 던지지 않는다).

    수용 형태는 세 가지다 — ``2026.7.24``(화면 표기) · ``2026.07.24``(0 패딩) ·
    ``2026-07-24``(ISO). ISO를 받는 이유는 DB에 저장된 값이 ISO이기 때문이다.

    이 함수는 **입력 해석 전용**이다. 저장 값은 언제나 ISO이고, 화면 표기는
    `format_pres_date`가 만든다 — 표시 형식과 저장 값을 한 자리에서 갈라 두는 것이 목적이다.
    """
    if raw is None:
        return None
    if isinstance(raw, date):
        return raw
    match = _PRES_DATE_RE.match(str(raw).strip())
    if match is None:
        return None
    year, _, month, day = match.groups()
    try:
        return date(int(year), int(month), int(day))
    except ValueError:
        # 2026.13.1 · 2026.2.30 처럼 형태는 맞지만 달력에 없는 날짜.
        return None


# 축약 입력 전용 — 구분자는 `.`·`-` 하나이고 양쪽이 같아야 한다(`_PRES_DATE_RE`와 같은
# 역참조 규칙). 연도만 두 자리다.
_PRES_DATE_SHORT_RE = re.compile(r"^(\d{2})([.\-])(\d{1,2})\2(\d{1,2})$")


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        # 달력에 없는 날짜(2월 30일 등) — 형태는 맞지만 값이 없다.
        return None


def parse_pres_date_input(raw) -> date | None:
    """타이핑 중 축약 입력을 관대하게 읽는다. 읽을 수 없으면 ``None``.

    **세기 추정 규칙**: 두 자리 연도는 항상 2000년대로 읽는다(``26`` → ``2026``, ``99`` →
    ``2099``). 진료 기록은 현재·과거 시점을 적는 것이라 1900년대 처방을 칠 일이 없고, 미래로
    넘어간 값은 이 함수가 아니라 ``validate_for_save``의 미래 날짜 차단이 막는다 — 이 함수는
    "어떤 날짜로 읽을지"만 정하고 "그 날짜를 받아도 되는지"는 판정하지 않는다.

    수용 형태는 넷 — 4자리 연도(점·하이픈·ISO)는 `parse_pres_date`에 그대로 위임하고,
    ``26.8.20``·``26-08-20``(두 자리 연도 + 구분자) · ``260820``(YYMMDD 6자리) ·
    ``20260820``(YYYYMMDD 8자리)을 추가로 받는다. 혼합 구분자(``26.8-20``)·슬래시
    (``2026/8/20``)·6·8자리가 아닌 순수 숫자는 해석이 갈리므로 추측하지 않고 거절한다.
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None

    # 4자리 연도(점·하이픈·ISO)는 엄격 파서에 위임한다 — 정본은 하나다.
    delegated = parse_pres_date(text)
    if delegated is not None:
        return delegated

    match = _PRES_DATE_SHORT_RE.match(text)
    if match is not None:
        year2, _, month, day = match.groups()
        return _safe_date(2000 + int(year2), int(month), int(day))

    # `isdecimal()`이지 `isdigit()`이 아니다 — 윗첨자류(`"²²²²²²"`)는 `isdigit()`을
    # 통과시키지만 `int()`가 `ValueError`로 터진다. 저장 도중 500이 난다.
    if text.isdecimal():
        if len(text) == 6:
            return _safe_date(2000 + int(text[0:2]), int(text[2:4]), int(text[4:6]))
        if len(text) == 8:
            return _safe_date(int(text[0:4]), int(text[4:6]), int(text[6:8]))
        # 6·8자리가 아닌 순수 숫자(예: 2026820·2608)는 자릿수 경계가 여러 갈래로
        # 읽혀 추측하면 사고를 부른다.
        return None

    return None


def format_pres_date(value) -> str:
    """처방일을 화면 표기 ``2026.7.24``로 바꾼다. **월·일 앞에 0을 붙이지 않는다.**

    서식 인쇄물이 ``2026.7.24``로 찍히고, 화면과 종이가 같은 표기여야 한다.

    읽을 수 없는 입력은 **원문을 그대로 돌려준다.** 사용자가 친 글자를 말없이 지우면 저장 전
    검증(`validate_for_save`)이 무엇을 지적하는지 화면에서 사라진다. ``None``만 빈 문자열이다.
    """
    if value is None:
        return ""
    parsed = parse_pres_date(value)
    if parsed is None:
        return str(value)
    return f"{parsed.year}.{parsed.month}.{parsed.day}"


# 결제 금액 상한(원). 한 장의 처방에 1조 원이 올 수 없다.
#
# 상한이 **방어이지 취향이 아닌** 이유: `Decimal`의 기본 컨텍스트 정밀도가 28자리라 정수부가
# 29자리를 넘으면 `quantize`가 `InvalidOperation`을 던진다. `parse_number`의 유한성 검사는
# `1e29`를 통과시킨다 — 유한하지만 자릿수가 넘친다. 그대로 두면 저장은 되고 **되읽을 때**
# 터져 그 처방을 화면에서 영영 열 수 없다. 1e23~1e28 구간도 예외는 없지만 부동소수 잡음이
# 그대로 찍힌다(`1e23` → `"99,999,999,999,999,991,611,392"`).
_MAX_AMOUNT = 1e12


def _amount_text(raw) -> str:
    """금액 입력에서 표시용 콤마·공백을 걷어낸 원문. `parse_amount`와 경고 판정이 공유한다."""
    return "" if raw is None else re.sub(r"[,\s]", "", str(raw))


def parse_amount(raw) -> float | None:
    """결제 금액 입력을 **원 단위 정수**(float)로 읽는다. 읽을 수 없으면 ``None``.

    이 함수가 금액의 **유일한 관문**이다. 저장 전 입력도, 이미 DB에 있는 값도(`format_amount`가
    이 함수를 지난다) 여기서 함께 걸러진다.

    1. **콤마·공백 제거** — 화면이 ``200,000``으로 표시한 값을 사용자가 그대로 되돌려 보낸다.
       벗기지 않으면 저장 때마다 금액이 조용히 사라진다.
    2. **유한성·자릿수 검사** — ``inf``·``nan``은 `parse_number`가, 1조 원 이상은
       ``_MAX_AMOUNT``가 막는다. 여기를 통과한 값은 13자리 미만이라 아래 `quantize`가
       예외를 던질 수 없다. **이 함수가 예외를 내지 않는다는 보장의 근거가 그 순서다.**
    3. **원 단위 반올림(사사오입)** — 원화에 소수점이 없다. 읽는 순간 정수로 확정해야
       표시 값과 저장 값이 갈리지 않는다. 이게 없으면 DB ``1234.5`` → 화면 ``"1,235"`` →
       재저장 ``1235.0``으로, 금액칸을 건드리지 않아도 재저장만으로 값이 변한다.
    """
    value = parse_number(_amount_text(raw))
    if value is None or abs(value) >= _MAX_AMOUNT:
        return None
    # 상한을 지난 뒤라 정수부가 12자리 이하 — 기본 정밀도 28자리 안이라 예외가 나지 않는다.
    rounded = float(Decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    # 상한을 **반올림 뒤에 한 번 더** 본다. 앞의 검사만으로는 `999999999999.6`이 통과한 뒤
    # `1e12`로 올라가 저장되고, 되읽을 때 이 함수가 그 값을 거절해 화면이 빈칸이 된다.
    # **앞**은 `quantize`가 예외를 내지 않게 하는 방어, **뒤**는 저장 값과 표시 값이
    # 갈리지 않게 하는 계약이다.
    if abs(rounded) >= _MAX_AMOUNT:
        return None
    return rounded


def format_amount(value) -> str:
    """결제 금액을 서식 표시형식 ``#,##0``으로 바꾼다. ``200000.0`` → ``"200,000"``.

    - ``None``·빈 문자열·숫자로 읽을 수 없는 값 → ``""``. 저장 안 된 칸은 빈칸이다.
    - ``0`` → ``"0"``. 빈칸으로 바꾸지 않는다 — 서식의 ``#,##0``은 0을 ``0``으로 찍고, 결제
      칸에는 그램 열과 달리 "0이면 숨김" 조건부 서식이 없다. 명시적으로 0을 적은 것과 아무것도
      안 적은 것을 화면에서 구분해야 한다.
    - **상한을 넘는 값 → ``""``. 예외를 던지지 않는다.** 그 처방을 열 수 있어야 한다.
    """
    number = parse_amount(value)
    if number is None:
        return ""
    return f"{int(number):,}"


def split_payment(raw) -> tuple[float | None, str | None]:
    """결제 칸 입력 하나를 ``(금액, 글자)``로 가른다. **이 함수는 한 쪽만 채운다.**

    결제 칸은 금액 전용이 아니다. ``건보``·``자보``·``350000 (1/2)``처럼 보험 종류나 분납
    표기가 그대로 적힌다 — 보험에 따라 무료이거나 금액이 정해져 있지 않은 경우가 있다.

    가르는 기준은 `parse_amount` 하나다. 읽히면 금액이고, 안 읽히면 **원문 그대로** 글자다.
    음수는 금액으로 남긴다(글자로 새지 않는다) — `validate_for_save`가 경고로 알리는 대상이고,
    그 판정이 글자 칸으로 도망가면 경고가 사라진다.

    **문자열이 아닌 폼 값은 받지 않는다.** 이 칸이 글자를 저장하는 이상 `str(raw)`는 파이썬
    객체의 repr를 의무기록에 남길 수 있다 — multipart로 이 이름을 파일 파트로 보내면 서버
    프레임워크가 업로드 파일 객체를 준다. 숫자·`None`은 `parse_amount`가 다루므로 걸러도
    잃는 경로가 없다.
    """
    if raw is not None and not isinstance(raw, str):
        return parse_amount(raw), None
    text = "" if raw is None else raw.strip()
    if not text:
        return None, None
    amount = parse_amount(text)
    if amount is not None:
        return amount, None
    return None, text


def format_payment(amount, text) -> str:
    """저장된 두 칸(`payment_amount`·`payment_text`)을 화면 문자열 하나로 되돌린다.

    글자가 이긴다 — 두 칸은 `split_payment`가 동시에 채우지 않으므로 승부가 날 일 자체가
    없지만, 둘 다 차 있는 행이 있으면 **사람이 적은 원문**이 정본이다.
    """
    value = "" if text is None else str(text).strip()
    return value or format_amount(amount)


def gram_for_item(don, chub_count: float, don_to_gram: float) -> float:
    """행 하나의 그램 = 돈 × 첩수 × 환산 1돈.

    돈이 비었거나 숫자로 읽을 수 없으면 0으로 취급한다(엑셀이 빈 셀을 0으로 참조하는 것과
    같은 규칙). 경고 여부는 호출자(`compute`)가 원본 입력을 보고 판단한다.
    """
    don_value = parse_number(don)
    if don_value is None:
        don_value = 0.0
    return don_value * chub_count * don_to_gram


def _read_number(
    form_data: Mapping[str, str], key: str, warnings: list[str], default: float
) -> float:
    """폼 필드 하나를 실수로 읽는다. 비어 있으면 조용히 기본값, 값이 있는데 숫자가 아니면
    경고를 남기고 기본값을 쓴다(500 대신 계속 진행).

    ``0``은 숫자로 읽힌 값이라 기본값으로 바뀌지 않는다 — `parse_number`가 ``None``일 때만
    기본값이다.
    """
    raw = form_data.get(key)
    value = parse_number(raw)
    if value is not None:
        return value
    if raw is not None and str(raw).strip() != "":
        label = _FIELD_LABELS.get(key, key)
        warnings.append(f"{label} 값을 숫자로 읽을 수 없습니다.")
    return default


def compute(form_data: Mapping[str, str], settings: Settings) -> Computed:
    """약재 30행의 돈 값과 첩수·용량·포수로 그램·약재총량·총물량을 계산한다.

    ``form_data``는 폼 전체(전부 문자열 값)다. 숫자로 읽을 수 없는 입력이 있어도 예외를
    던지지 않고 해당 값을 0으로 취급한 뒤 경고를 반환값에 담는다.

    ``settings``는 요청 단위 스냅샷이다. 쓰는 것은 셋이다.

    - 환산 1돈 — 폼 칸이 **비었을 때만** 설정값을 쓴다. 저장된 처방은 자기 환산 1돈을 갖고
      있고 그것이 정본이다(설정은 새 처방의 기본값이지 소급하지 않는다).
    - 총물량 두 식의 계수·상수.
    - 둘째 식 사용 여부 — 끄면 둘째 줄은 ``0``이다. 서식에 남은 캐시값이 종이로 새지 않게
      발행이 ``0``을 쓰고(ADR-001 §3-5), 저장값도 같은 ``0``이라 화면·저장·종이가 어긋나지
      않는다.
    """
    warnings: list[str] = []

    chub_count = _read_number(form_data, "chub_count", warnings, 0.0)
    dose_cc = _read_number(form_data, "dose_cc", warnings, 0.0)
    po_count = _read_number(form_data, "po_count", warnings, 0.0)
    don_to_gram = _read_number(form_data, "don_to_gram", warnings, settings.don_to_gram)

    raw_grams: list[float] = []
    for i in range(1, ITEM_ROW_COUNT + 1):
        don_raw = form_data.get(f"don_{i}")
        raw_grams.append(gram_for_item(don_raw, chub_count, don_to_gram))

        parsed = parse_number(don_raw)
        if parsed is None and don_raw is not None and str(don_raw).strip() != "":
            warnings.append(f"{i}번째 약재의 돈 값을 숫자로 읽을 수 없습니다.")

    total_herb_g = sum(raw_grams)  # 반올림 없이 그램 합계 — 표시 직전에만 반올림한다
    # 두 식은 구조가 같지만 **항의 순서를 서식 식 그대로 둔다.** 부동소수 덧셈은 순서에 따라
    # 마지막 자리가 갈리고(용량이 소수일 때 실측), 그 원값이 DB에 저장된다. 한 함수로 합쳐
    # 순서를 맞추면 원본과 다른 값이 의무기록에 남는다.
    total_liquid_cc_1 = (
        total_herb_g * settings.liquid1_coef + dose_cc * po_count + settings.liquid1_const
    )
    if settings.liquid2_enabled:
        total_liquid_cc_2 = (
            total_herb_g * settings.liquid2_coef + settings.liquid2_const + dose_cc * po_count
        )
    else:
        total_liquid_cc_2 = 0.0

    # 입력 하나하나는 유한해도 곱하면 inf가 되고, inf에 0을 곱하면 nan이다. 그 값은 표시
    # 직전 반올림에서 예외를 내고 DB에도 넣을 수 없다 — 계산 전체를 0으로 두고 알린다.
    raw_all = [*raw_grams, total_herb_g, total_liquid_cc_1, total_liquid_cc_2]
    if not all(math.isfinite(value) for value in raw_all):
        warnings.append("숫자가 너무 커서 계산할 수 없습니다 — 입력값을 확인해 주세요.")
        raw_grams = [0.0] * len(raw_grams)
        total_herb_g = total_liquid_cc_1 = total_liquid_cc_2 = 0.0

    return Computed(
        grams=[None if gram == 0 else numfmt.format_display(gram) for gram in raw_grams],
        total_herb_g=numfmt.format_display(total_herb_g),
        total_liquid_cc_1=numfmt.format_display(total_liquid_cc_1),
        total_liquid_cc_2=numfmt.format_display(total_liquid_cc_2),
        warnings=warnings,
        raw_grams=raw_grams,
        raw_total_herb_g=total_herb_g,
        raw_total_liquid_cc_1=total_liquid_cc_1,
        raw_total_liquid_cc_2=total_liquid_cc_2,
    )


def _herb_rows(form_data: Mapping[str, str]) -> list[tuple[int, str, str]]:
    """약재명이 적힌 행만 `(행번호, 약재명, 수치)`로 추린다. 약재명·수치는 저장 형태
    (:func:`textnorm.clean`)로 바꿔 둔다 — 맥 입력기가 흘린 NFD가 같은 약재로 인식되지 않아
    중복 경고가 조용히 새는 것을 막는다."""
    rows: list[tuple[int, str, str]] = []
    for i in range(1, ITEM_ROW_COUNT + 1):
        name = textnorm.clean(form_data.get(f"herb_name_{i}"))
        if not name:
            continue
        processing = textnorm.clean(form_data.get(f"processing_{i}"))
        rows.append((i, name, processing))
    return rows


def find_kind(kinds: Sequence[MedicineKind], slot) -> MedicineKind | None:
    """폼이 보낸 약종 슬롯 번호로 약종을 찾는다. **이름이 빈 슬롯은 없는 약종이다.**

    이름이 빈 슬롯은 화면 약종 목록에 나타나지 않으므로, 그 번호가 왔다면 화면과 설정이
    어긋났거나 위조된 요청이다. 숫자가 아니거나 슬롯이 없어도 ``None``(예외를 던지지 않는다).
    """
    value = parse_number(slot)
    if value is None or value != int(value):
        return None
    for kind in kinds:
        if kind.slot == int(value) and textnorm.clean(kind.name):
            return kind
    return None


def validate_for_save(
    form_data: Mapping[str, str],
    computed: Computed,
    kinds: Sequence[MedicineKind],
    today: date | None = None,
) -> tuple[list[str], list[str]]:
    """저장 전 검증 — `(blocking, warnings)` 두 목록을 돌려주는 순수 함수.

    예외를 던지지 않는다(모듈 규약: 경고는 반환값). `blocking`이 비어 있지 않으면 저장하지
    않는다. `warnings`만 있으면 사용자가 확인한 뒤 저장한다.

    **환자 확정은 여기서 보지 않는다.** 저장 요청은 환자 번호(`patient_id`)만 보내고, 그
    번호가 실제 환자인지는 저장 경로가 마스터에서 확인한다(ADR-001 §2-3).

    **총량 이상 경고는 두지 않는다.** 첩수가 처방마다 다르므로 한 기준을 대면 정상 처방
    상당수에 경고가 떠 경고 자체가 무의미해진다.
    """
    blocking: list[str] = []
    warnings: list[str] = list(computed.warnings)

    raw_date = str(form_data.get("pres_date") or "").strip()
    if not raw_date:
        blocking.append("처방일이 비어 있습니다.")
    else:
        # 관대 파서라 축약(`260820` 등)도 받는다 — **미래 날짜 차단은 그대로 둔다.** 표기가
        # 관대해졌다고 방어가 헐거워지면 안 된다.
        parsed_date = parse_pres_date_input(raw_date)
        if parsed_date is None:
            blocking.append("처방일을 2026.7.24 형식으로 읽을 수 없습니다.")
        elif parsed_date > (today or date.today()):
            blocking.append("처방일이 미래입니다.")

    # 결제 금액은 **차단하지 않는다.** 서식 인쇄물에도 비어 있는 칸이고, 종이에 적으려는
    # 기록값일 뿐 이 앱이 정산·대사하는 값이 아니다. 글자(`자보`·`건보`)도 정상 사용이다.
    raw_amount = str(form_data.get("payment_amount") or "").strip()
    if raw_amount:
        amount = parse_amount(raw_amount)
        if amount is None:
            # 숫자로 읽히는 모양인데 상한(1조 원)을 넘은 경우만 남긴다 — 자릿수를 잘못 친
            # 사고다. 값이 사라지지는 않지만 금액이 아니라 글자로 남는다는 것을 알린다.
            if parse_number(_amount_text(raw_amount)) is not None:
                warnings.append("결제 금액이 너무 큽니다 — 금액이 아니라 적은 그대로 저장됩니다.")
        elif amount < 0:
            warnings.append("결제 금액이 음수입니다.")

    rows = _herb_rows(form_data)
    if not rows:
        blocking.append("약재가 한 줄도 없습니다.")

    seen: dict[str, tuple[int, str]] = {}
    for row_no, name, processing in rows:
        if name not in seen:
            seen[name] = (row_no, processing)
            continue
        first_row, first_processing = seen[name]
        if first_processing == processing:
            warnings.append(
                f"{first_row}번과 {row_no}번이 같은 약재입니다 — 수치도 같습니다: {name}"
            )
        else:
            warnings.append(f"{first_row}번과 {row_no}번에 같은 약재가 있습니다: {name}")

    # 약종을 고르지 않은 처방은 이 검사를 건드리지 않는다 — 약종은 NULL 허용 컬럼이다.
    kind_raw = form_data.get("medicine_kind_slot")
    if not _is_blank(kind_raw) and find_kind(kinds, kind_raw) is None:
        blocking.append("약종을 알 수 없습니다.")

    # 길이 초과는 **자르지 않고 막는다.** 문구의 숫자는 상수에서 만든다 — 손으로 박으면
    # 상한을 바꿨을 때 안내만 옛 값을 말한다. 문구에 값을 담지 않는다.
    for field_name, label, limit in _TEXT_LIMITS:
        if len(textnorm.clean(form_data.get(field_name))) > limit:
            blocking.append(f"{label} 칸이 너무 깁니다 — {limit}자 이내로 줄여 주세요.")
    for row_no, name, processing in rows:
        if len(name) > MAX_SHORT_TEXT:
            blocking.append(
                f"{row_no}번 줄의 약재명 칸이 너무 깁니다 — {MAX_SHORT_TEXT}자 이내로 줄여 주세요."
            )
        if len(processing) > MAX_SHORT_TEXT:
            blocking.append(
                f"{row_no}번 줄의 수치 칸이 너무 깁니다 — {MAX_SHORT_TEXT}자 이내로 줄여 주세요."
            )

    return blocking, warnings


def remove_item(items: list[dict], index: int) -> list[dict]:
    """``index``(1-based) 행을 지우고 뒤 행을 한 칸씩 위로 당긴다. 목록 끝에는 빈 행을 채워
    원래 길이를 유지한다(엑셀에서 행을 지울 때의 동작과 같다).

    범위 밖 ``index``(0·목록 길이 초과·정수가 아님)는 500 대신 원본을 그대로 돌려준다.
    """
    count = len(items)
    if not isinstance(index, int) or isinstance(index, bool) or index < 1 or index > count:
        return list(items)

    result = items[: index - 1] + items[index:]
    result.append(_blank_item())
    return result


# ====================================================================== 약종 프리셋
#
# 약종을 고르면 첩수·용량·포수가 프리셋 값으로 들어가고, 자동 추가 약재가 있으면 약재 목록에
# 넣는다. 첩수를 계산하지 않는다 — 프리셋 값 그대로다.
#
# **약종을 다시 고를 때 앞 약종이 넣은 약재를 빼고 새 약종의 것을 넣어야 한다.** 서버가
# 무상태라 "앱이 직전에 어느 행에 무엇을 넣었는가"를 폼 hidden 칸이 기억한다. 이것을 빠뜨리면
# 앱이 자기가 넣은 행과 사람이 넣은 행을 구분하지 못해, 약종을 다시 고를 때마다 자동 추가
# 약재가 쌓인다.

#: 약종 추적 상태 — 화면이 hidden 칸으로 들고 다니다가 약종을 다시 고를 때 그대로 돌려보낸다.
#: **저장 대상이 아니다.** 처방의 사실이 아니라 편집 중의 기억이다(ADR-001 §2-4).
#:
#: 원본의 4종 중 첩수·포수 제안값 둘은 첩수 자동 산정과 함께 사라졌다 — 프리셋은 사람이 고친
#: 첩수를 보존할지 판정하지 않고 그대로 덮는다(약종을 고르는 것 자체가 사람의 선택이다).
#: 대신 **돈수가 늘었다.** 원본은 자동 추가 돈수가 1로 고정이라 이름만 기억하면 됐지만,
#: 공개판은 약종마다 돈수가 다르다. 행 번호·이름·돈수 셋 중 하나라도 빠지면 "사람이 손댄 행"과
#: "앱이 넣은 그대로인 행"을 가를 수 없다(테스트가 셋 각각을 못박는다).
KIND_STATE_FIELDS: tuple[str, ...] = ("auto_herb_row", "auto_herb_name", "auto_herb_don")


@dataclass
class KindApplied:
    """`apply_medicine_kind`의 반환값.

    ``chub_count``·``dose_cc``·``po_count``와 약재 목록의 ``don``은 **입력칸으로 들어가는
    문자열**이라 :func:`numfmt.format_exact`를 지난다 — 표시용 반올림을 쓰면 반재 8.75첩이
    ``"8.8"``로 굳어 저장된다. ``None``은 "그 칸을 바꾸지 않는다"(약종을 알 수 없을 때)다.
    ``auto_herb_*``는 다음 라운드의 hidden 칸이다.
    """

    items: list[dict]
    chub_count: str | None
    dose_cc: str | None
    po_count: str | None
    auto_herb_row: str
    auto_herb_name: str
    auto_herb_don: str
    warnings: list[str] = field(default_factory=list)


def _is_blank(value) -> bool:
    """``None``·빈 문자열·공백만 있는 문자열을 "빈 칸"으로 취급한다."""
    return value is None or str(value).strip() == ""


def _blank_item() -> dict:
    return {"herb_name": "", "processing": "", "don": "", "gram": ""}


def _parse_row_index(raw, max_index: int) -> int | None:
    """1-based 행 번호 문자열을 읽는다. 정수가 아니거나 ``[1, max_index]`` 밖이면 ``None``
    (예외를 던지지 않는다)."""
    value = parse_number(raw)
    if value is None:
        return None
    index = int(value)
    if index != value or index < 1 or index > max_index:
        return None
    return index


def _match_auto_row(items: list[dict], prev: Mapping) -> int | None:
    """``prev``가 가리키는 행이 앱이 넣은 값 **그대로**인지 본다.

    **이름과 돈수 둘 다** 본다 — 이름만 보면 사람이 돈수를 고친 것을 앱이 되돌린다. 일치하면
    그 1-based 행 번호를, 아니면(추적 없음·범위 밖·사람이 손댐) ``None``을 돌려준다.
    """
    index = _parse_row_index(prev.get("auto_herb_row"), len(items))
    if index is None:
        return None
    auto_name = textnorm.clean(prev.get("auto_herb_name"))
    auto_don = parse_number(prev.get("auto_herb_don"))
    if not auto_name or auto_don is None:
        return None
    item = items[index - 1]
    if textnorm.clean(item.get("herb_name")) == auto_name and parse_number(item.get("don")) == auto_don:
        return index
    return None


def apply_medicine_kind(
    items: list[dict],
    slot,
    kinds: Sequence[MedicineKind],
    prev: Mapping,
) -> KindApplied:
    """약종을 고를 때의 판정을 전부 끝낸다. 예외를 던지지 않는다(모듈 규약).

    ``slot``은 폼이 보낸 약종 슬롯 번호, ``kinds``는 요청 단위 스냅샷의 약종 5칸,
    ``prev``는 :data:`KIND_STATE_FIELDS` hidden 칸이다.

    1. **첩수·용량·포수** — 프리셋 값을 그대로 넣는다.
    2. **자동 추가 약재** — 판정은 다섯 갈래다.

       - 직전에 넣은 행이 그대로 있다 → 새 약종의 약재로 바꾸거나(이름·돈수), 새 약종에
         자동 추가 약재가 없으면 그 행을 비운다. **뒤 행을 당기지 않는다** — 당기면 행 번호로
         짚는 추적이 다음 라운드에서 어긋난다.
       - 추적은 있는데 그 행이 바뀌었다(사람이 지우거나 고침) → 손대지 않고, 새 약종에 약재가
         있으면 직접 넣으라고 안내한다. 추적값도 그대로 잇는다.
       - 추적이 없고, 어느 약종의 자동 추가 약재든 이미 목록에 있다 → 사람이 넣은 것이므로
         입양하지 않고 안내만 한다.
       - 추적이 없고 목록에 없다 → 마지막 약재 다음 행에 넣고 추적을 시작한다.
       - 30행이 가득 찼다 → 넣지 못했다고 안내한다(차단하지 않는다).

    슬롯이 없거나 이름이 빈 슬롯이면 아무것도 바꾸지 않고 안내만 한다 — 첩수·용량·포수는
    ``None``(= 그 칸을 바꾸지 않는다)이다. 빈 문자열로 돌려주면 화면이 사람이 넣은 값을
    지운다.
    """
    items = [dict(item) for item in items]
    warnings: list[str] = []
    prev_row = str(prev.get("auto_herb_row") or "")
    prev_name = str(prev.get("auto_herb_name") or "")
    prev_don = str(prev.get("auto_herb_don") or "")

    kind = find_kind(kinds, slot)
    if kind is None:
        return KindApplied(
            items=items, chub_count=None, dose_cc=None, po_count=None,
            auto_herb_row=prev_row, auto_herb_name=prev_name, auto_herb_don=prev_don,
            warnings=["약종을 알 수 없습니다."],
        )

    # ── 1. 첩수·용량·포수 — 프리셋 그대로 ───────────────────────────────────────
    chub_text = numfmt.format_exact(kind.chub_count)
    dose_text = numfmt.format_exact(kind.dose_cc)
    po_text = numfmt.format_exact(kind.po_count)

    # ── 2. 자동 추가 약재 ────────────────────────────────────────────────────────
    required_name = textnorm.clean(kind.auto_herb_name)
    required_don = numfmt.format_exact(kind.auto_herb_don)
    matched_index = _match_auto_row(items, prev)
    tracked_index = _parse_row_index(prev.get("auto_herb_row"), len(items))
    new_row, new_name, new_don = prev_row, prev_name, prev_don

    if matched_index is not None:
        # 직전에 넣은 행이 그대로다.
        if required_name:
            items[matched_index - 1] = dict(
                items[matched_index - 1], herb_name=required_name, don=required_don
            )
            new_name, new_don = required_name, required_don
        else:
            items[matched_index - 1] = _blank_item()
            new_row, new_name, new_don = "", "", ""
    elif tracked_index is not None:
        # 추적은 있으나 그 행이 바뀌었다 — 사람이 손댄 행을 앱이 건드리지 않는다.
        if required_name:
            warnings.append(
                f"자동으로 넣었던 약재 행이 바뀌어 {required_name}을(를) 넣지 않았습니다 "
                "— 필요하면 직접 넣어 주세요."
            )
    elif required_name:
        auto_names = {
            textnorm.clean(other.auto_herb_name)
            for other in kinds
            if textnorm.clean(other.name) and textnorm.clean(other.auto_herb_name)
        }
        present = [
            name for name in (textnorm.clean(item.get("herb_name")) for item in items)
            if name in auto_names
        ]
        if present:
            warnings.append(f"{present[0]}이(가) 이미 있어 자동으로 넣지 않았습니다.")
        else:
            last_row = 0
            for i, item in enumerate(items, start=1):
                if textnorm.clean(item.get("herb_name")):
                    last_row = i
            target = last_row + 1
            if target > len(items):
                warnings.append(
                    f"약재 행이 가득 차 {required_name}을(를) 넣지 못했습니다 — 한 줄을 비워 주세요."
                )
            else:
                items[target - 1] = dict(_blank_item(), herb_name=required_name, don=required_don)
                new_row, new_name, new_don = str(target), required_name, required_don

    return KindApplied(
        items=items,
        chub_count=chub_text,
        dose_cc=dose_text,
        po_count=po_text,
        auto_herb_row=new_row,
        auto_herb_name=new_name,
        auto_herb_don=new_don,
        warnings=warnings,
    )
