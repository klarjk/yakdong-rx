"""시트 대응 정본 — 화면과 발행이 함께 읽는 서식 좌표·문구.

순수 자료(상수)만 담는다. 계산·서식 조립·XML 조작은 여기 두지 않는다 — 그래야 import
순환이 원천적으로 안 생기고, 001-N4(화면)·001-N5(발행)·001-N7(폼)이 읽기만 한다.

담는 것은 네 묶음뿐이다.
① 태그 문구 12개 — 도형에 이름이 없어 이 한글 문구가 곧 발행 쪽 판독 키다.
② 우측 계산 영역 행 번호 8개.
③ 약재 행 범위와 거기서 유도한 행 수.
④ 35행 결제 라벨 문자열과 표기 폭.

단일 셀 좌표(17개)는 여기 두지 않는다 — `export.py`(001-N5)에 남는다.
복약주의 문구에 대응하는 설정 항목도 두지 않는다 — 설정 화면에 노출하지 않기로 확정됐다.
"""

# ① 태그 문구 12개 — 복용주의 9 + 참고 3. 도형에 이름이 없어 이 한글 문구가 발행 쪽 판독
# 키다. 한 글자만 달라도 서식 사본의 도형을 못 찾고, 찾을 것이 없으면 발행은 조용히
# 아무것도 안 바꾸고 끝난다(오류가 안 난다). 이식 원본 `form.py`의 문구를 그대로 옮긴다.
CAUTION_ITEMS: list[tuple[str, str]] = [
    ("alcohol", "술"),
    ("coffee", "커피"),
    ("chicken", "닭고기"),
    ("pork", "돼지고기"),
    ("flour", "밀가루 음식"),
    ("spicy_salty", "자극성 음식(매운음식,짠음식)"),
    ("raw_radish", "생무우"),
    ("tobacco", "담배"),
    ("cold_food", "찬음식(빙과류,청량음료)"),
]

REFERENCE_ITEMS: list[tuple[str, str]] = [
    ("emergency", "응급"),
    ("delivery", "택배"),
    ("call", "CALL"),
]

# 태그 12개를 손으로 다시 적지 않고 위 두 목록에서 유도한다.
TAG_LABEL_BY_KEY: dict[str, str] = dict(CAUTION_ITEMS) | dict(REFERENCE_ITEMS)


# ② 우측 계산 영역 행 번호(시트 H열) 8개.
# H27은 화면에 대응 입력칸이 없는 숨김 곱수 칸이다(배열수식이 참조하는 곱수, 흰 글씨로 숨김).
CALC_AREA_ROWS: tuple[int, ...] = (24, 25, 26, 27, 28, 30, 31, 34)


# ③ 약재 행 범위. 행 수 30은 여기서 유도한다 — 따로 적으면 한쪽만 늘렸을 때 마지막
# 약재가 조용히 사라진다.
ITEM_ROW_START = 5
ITEM_ROW_END = 34
ITEM_ROW_COUNT = ITEM_ROW_END - ITEM_ROW_START + 1


# ④ 35행 결제 라벨. 서식 원문 문자열과 표기 폭이다.
#
# `PAYMENT_DATE_BLANK_TEXT`(B35)의 공백은 눈에 보이지 않아 리터럴로 그대로 적으면 편집기·
# 붙여넣기에서 조용히 줄어든다. 공백 개수를 숫자 상수로 드러내고 문자열은 그 숫자로 조립한다.
# 값을 채울 때(예: "9 월   2 일")의 조립 함수는 여기 두지 않는다 — 001-N5 담당이다.

PAYMENT_DATE_LABEL_TEXT = "결제일 :"  # A35
PAYMENT_AMOUNT_LABEL_TEXT = "결제: "  # E35

# B35 서식 원문의 "월"과 "일" 사이 공백 칸 수.
PAYMENT_DATE_BLANK_GAP = 8
PAYMENT_DATE_BLANK_TEXT = "월" + (" " * PAYMENT_DATE_BLANK_GAP) + "일"  # B35(값 미지정)

# 값이 있을 때 B35 표기("9 월   2 일" 꼴)의 공백 폭 3종.
PAYMENT_DATE_MONTH_LEAD_GAP = 1  # 숫자(월)와 "월" 사이
PAYMENT_DATE_MONTH_TRAIL_GAP = 3  # "월"과 숫자(일) 사이
PAYMENT_DATE_DAY_TRAIL_GAP = 1  # 숫자(일)와 "일" 사이

# H35 결제수단 3상태.
PAYMENT_METHOD_UNSET_TEXT = "현금 / 카드"  # H35 서식 원문(미지정)
PAYMENT_METHOD_CASH_TEXT = "현금"
PAYMENT_METHOD_CARD_TEXT = "카드"
