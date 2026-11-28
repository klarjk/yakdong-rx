"""처방 장부 — 미리보기·저장·열기·지우기·되살리기.

화면이 보낸 **편집 상태**(사람이 친 문자열 그대로, :class:`Draft`)를 받아 기존 ``rules`` 입력
모양으로 옮기고, 계산·검증은 ``rules``를 그대로 지난다(ADR-002 3-5). JSON용 계산·검증 경로를
따로 두지 않는다.

규칙 넷이 이 모듈의 존재 이유다.

1. **클라이언트 계산값을 저장하지 않는다.** 그램·약재총량·총물량은 저장 시점에 서버가 다시
   계산한 값이다. 편집 상태에는 그 칸이 아예 없다. 총물량을 사람이 직접 넣은 경우만 예외인데,
   그것은 계산값이 아니라 사람의 입력이고 출처(``manual``)는 화면이 보낸 토글에서 나온다 —
   값을 대조해 출처를 되추정하지 않는다(ADR-001 §3-3-1).
2. **입력칸으로 돌아가는 숫자는 ``numfmt.format_exact``를 지난다.** 저장된 처방을 다시 열 때,
   자동 → 직접 입력으로 바꿀 때 표시용 반올림이 끼면 ``3.75``가 ``3.8``로 굳는다.
3. **물리 삭제가 없다.** 지우기는 ``deleted_at`` 묘비와 ``prescription_deletion`` 장부뿐이다.
4. **이름·차트번호는 서버가 환자 마스터에서 복사한다.** 화면은 환자 번호만 보낸다(ADR-001 §2-3).

예외 메시지·경고는 화면에 그대로 나가는 문자열이고 환자 정보·값을 담지 않는다.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime

from yakdong_rx import formulary, numfmt, patients, rules, sheetmap, textnorm
from yakdong_rx.settings import MedicineKind, Settings

#: ``prescription_history.snapshot_json``의 포맷 버전. 스냅샷 구조를 바꾸면 올린다.
HISTORY_SCHEMA_VERSION = 1

#: 직접 넣은 총물량의 상한(cc). 탕약 한 제가 100리터를 넘을 수 없다 — 자릿수를 잘못 친 사고를
#: 막는다(ADR-001 「확정하지 않은 것」 — 001-N7이 정한다).
MAX_MANUAL_LIQUID_CC = 100_000

#: 되돌리기 화면 목록의 상한. 잘렸다는 사실은 화면이 총 건수로 알린다.
MAX_DELETED = 200

#: 환자별 처방 목록의 상한. 잘렸다는 사실은 화면이 총 건수로 알린다.
MAX_PATIENT_ENTRIES = 200

LIQUID_AUTO = "auto"
LIQUID_MANUAL = "manual"

_CAUTION_KEYS = tuple(key for key, _ in sheetmap.CAUTION_ITEMS)
_REFERENCE_KEYS = tuple(key for key, _ in sheetmap.REFERENCE_ITEMS)

# 저장이 채우는 ``prescription`` 컬럼. INSERT·UPDATE 문 조립에 그대로 쓰이므로 **리터럴
# 고정**이다(외부 입력이 컬럼명 자리에 닿는 경로를 두지 않는다).
_RECORD_COLUMNS: tuple[str, ...] = (
    "patient_id",
    "patient_no",
    "patient_name",
    "date",
    "formula_name",
    "formula_source",
    "chub_count",
    "dose_cc",
    "po_count",
    "don_to_gram",
    "total_herb_g",
    "total_liquid_cc",
    "total_liquid2_cc",
    "total_liquid_source",
    "medicine_kind_slot",
    "reference",
    "etc_caution",
    "memo",
    "caution_tags",
    "reference_tags",
    "payment_amount",
    "payment_text",
    "payment_date",
    "payment_method",
)


# --------------------------------------------------------------------------- 편집 상태


@dataclass(frozen=True)
class DraftItem:
    herb_name: str
    processing: str
    don: str


@dataclass(frozen=True)
class Draft:
    """화면의 편집 상태. **사람이 친 문자열 그대로**이고 계산 결과 칸이 없다.

    ``liquid_manual``은 ``liquid_source``가 ``manual``일 때만 뜻을 갖는다(두 줄).
    """

    pres_date: str
    formula_name: str
    formula_source: str
    medicine_kind_slot: int | None
    chub_count: str
    dose_cc: str
    po_count: str
    don_to_gram: str
    items: tuple[DraftItem, ...]
    liquid_source: str
    liquid_manual: tuple[str, str] | None
    caution_tags: tuple[str, ...]
    reference_tags: tuple[str, ...]
    reference: str
    etc_caution: str
    memo: str
    payment_amount: str
    payment_date: str
    payment_method: str | None


def _form_data(draft: Draft) -> dict[str, str]:
    """편집 상태 → ``rules``가 받는 폼 모양. 약재는 30줄까지만 옮긴다(넘침은 검증이 막는다)."""
    data = {
        "pres_date": draft.pres_date,
        "formula_name": draft.formula_name,
        "formula_source": draft.formula_source,
        "chub_count": draft.chub_count,
        "dose_cc": draft.dose_cc,
        "po_count": draft.po_count,
        "don_to_gram": draft.don_to_gram,
        "medicine_kind_slot": "" if draft.medicine_kind_slot is None else str(draft.medicine_kind_slot),
        "reference": draft.reference,
        "etc_caution": draft.etc_caution,
        "memo": draft.memo,
        "payment_amount": draft.payment_amount,
    }
    for row_no, item in enumerate(draft.items[: sheetmap.ITEM_ROW_COUNT], start=1):
        data[f"herb_name_{row_no}"] = item.herb_name
        data[f"processing_{row_no}"] = item.processing
        data[f"don_{row_no}"] = item.don
    return data


def _is_blank(value: str | None) -> bool:
    return value is None or value.strip() == ""


# --------------------------------------------------------------------------- 미리보기


@dataclass(frozen=True)
class Preview:
    """미리보기 결과. **저장되지 않는다.**

    표시 문자열(``format_display``)과, 직접 입력으로 바꿀 때 입력칸에 들어갈 폼 복귀 문자열
    (``liquid_exact``, ``format_exact``)을 함께 낸다. 입력에 숫자로 읽히지 않는 칸이 있으면
    계산값이 0으로 대체된 것이므로 ``liquid_exact``를 ``None``으로 둔다 — 그 0이 직접 입력
    칸에 들어가 저장되는 길을 막는다(ADR-002 실패 모드 ⑭).
    """

    grams: list[str | None]
    don_sum: str | None
    total_herb_g: str
    total_liquid_cc_1: str
    total_liquid_cc_2: str
    liquid_exact: tuple[str, str] | None
    warnings: list[str]


def preview(draft: Draft, settings: Settings) -> Preview:
    computed = rules.compute(_form_data(draft), settings)
    warnings = list(computed.warnings)
    if len(draft.items) > sheetmap.ITEM_ROW_COUNT:
        warnings.append(too_many_items_message())

    dons = [rules.parse_number(item.don) for item in draft.items[: sheetmap.ITEM_ROW_COUNT]]
    parsed = [value for value in dons if value is not None]
    count = min(len(draft.items), sheetmap.ITEM_ROW_COUNT)
    return Preview(
        grams=computed.grams[:count],
        don_sum=numfmt.format_display(sum(parsed)) if parsed else None,
        total_herb_g=computed.total_herb_g,
        total_liquid_cc_1=computed.total_liquid_cc_1,
        total_liquid_cc_2=computed.total_liquid_cc_2,
        liquid_exact=(
            None
            if computed.warnings
            else (
                numfmt.format_exact(computed.raw_total_liquid_cc_1),
                numfmt.format_exact(computed.raw_total_liquid_cc_2),
            )
        ),
        warnings=warnings,
    )


def too_many_items_message() -> str:
    return f"약재는 {sheetmap.ITEM_ROW_COUNT}줄까지 넣을 수 있습니다 — 줄을 줄여 주세요."


# --------------------------------------------------------------------------- 저장


class SaveBlocked(Exception):
    """막는 사유가 있다 — 저장하지 않았다(422)."""

    def __init__(self, blocking: list[str], warnings: list[str]) -> None:
        super().__init__("blocked")
        self.blocking = blocking
        self.warnings = warnings


class NeedsConfirm(Exception):
    """경고만 있고 사람이 아직 확인하지 않았다 — 저장하지 않았다(409)."""

    def __init__(self, warnings: list[str]) -> None:
        super().__init__("needs confirm")
        self.warnings = warnings


class Rejected(Exception):
    """대상이 없거나 다른 환자의 것이다. 메시지는 화면 표시 전용이며 값을 담지 않는다."""


@dataclass(frozen=True)
class SaveOutcome:
    prescription_id: int
    revision: int
    created: bool
    saved_at: str


@dataclass(frozen=True)
class NewPatient:
    """저장 때 등록할 환자(ADR-004 §5-3). ``chart_no``는 서버의 지목 기록에서 꺼낸 값이다 —
    화면이 보낸 번호가 아니다. ``name``은 사람이 고쳤을 수 있다."""

    chart_no: str
    name: str


#: 지목 뒤 저장 전에 같은 번호가 다른 이름으로 등록됐을 때(ADR-004 §5-3의 4).
TAKEN_BY_OTHER_NAME = "이 차트번호는 다른 이름으로 이미 등록돼 있습니다 — 환자를 다시 골라 주세요."


def _patient_for_save(conn: sqlite3.Connection, new: NewPatient, stamp: str) -> patients.Patient:
    """저장 트랜잭션 안에서 환자를 등록한다. **커밋하지 않는다.**

    그 사이 같은 번호가 등록됐으면 이름이 같을 때만 그 환자를 쓴다(같은 사람을 두 번 누른 정상
    경우). 거절은 :class:`patients.PatientRejected`(빈 이름·길이·정리 대기 충돌) 또는 :class:`Rejected`.
    """
    found = patients.lookup_by_chart_no(conn, new.chart_no)
    if found.patient is not None:
        if textnorm.clean(found.patient.name) == textnorm.clean(new.name):
            return found.patient
        raise Rejected(TAKEN_BY_OTHER_NAME)
    return patients.add(conn, new.chart_no, new.name, stamp)


def _manual_liquid(
    raw: str, label: str, *, required: bool, blocking: list[str]
) -> float | None:
    """직접 넣은 총물량 한 줄을 검증한다 — 숫자인가·음수 아닌가·상한(ADR-001 §3-3)."""
    if _is_blank(raw):
        if required:
            blocking.append(f"총물량 {label}이 비어 있습니다.")
        return None
    value = rules.parse_number(raw)
    if value is None:
        blocking.append(f"총물량 {label}을 숫자로 읽을 수 없습니다.")
        return None
    if value < 0:
        blocking.append(f"총물량 {label}이 음수입니다.")
        return None
    if value > MAX_MANUAL_LIQUID_CC:
        blocking.append(f"총물량 {label}이 너무 큽니다 — {MAX_MANUAL_LIQUID_CC:,}cc 이하로 넣어 주세요.")
        return None
    return value


def _validate(
    draft: Draft,
    settings: Settings,
    kinds: Sequence[MedicineKind],
    today: date | None,
) -> tuple[list[str], list[str], rules.Computed, tuple[float | None, float | None]]:
    """``rules.validate_for_save``에 이 경로가 새로 연 칸의 검증을 더한다."""
    form_data = _form_data(draft)
    computed = rules.compute(form_data, settings)
    blocking, warnings = rules.validate_for_save(form_data, computed, kinds, today)

    if len(draft.items) > sheetmap.ITEM_ROW_COUNT:
        blocking.append(too_many_items_message())
    # 이름 없는 줄의 돈수도 그램 합계(약재총량)에 들어가는데 약재 행으로는 저장되지 않는다 —
    # 종이의 약재 목록과 총량이 어긋난다. 수치만 친 줄도 저장 없이 사라진다. 막는다.
    for row_no, item in enumerate(draft.items[: sheetmap.ITEM_ROW_COUNT], start=1):
        if _is_blank(item.herb_name) and not (_is_blank(item.don) and _is_blank(item.processing)):
            blocking.append(f"{row_no}번 줄에 약재 이름이 없습니다.")

    # 환산 1돈은 처방마다 저장되는 값이다. 빈 칸을 설정값으로 조용히 채우지 않고, 0은 범위
    # 검증으로 막는다 — 두 실패를 다른 문장으로 가른다(ADR-001 §1-3).
    if _is_blank(draft.don_to_gram):
        blocking.append("환산 1돈이 비어 있습니다.")
    else:
        don_to_gram = rules.parse_number(draft.don_to_gram)
        if don_to_gram is None:
            blocking.append("환산 1돈을 숫자로 읽을 수 없습니다.")
        elif don_to_gram <= 0:
            blocking.append("환산 1돈은 0보다 커야 합니다.")

    if not _is_blank(draft.payment_date) and rules.parse_pres_date(draft.payment_date) is None:
        blocking.append("결제일을 2026-10-02 형식으로 읽을 수 없습니다.")

    manual: tuple[float | None, float | None] = (None, None)
    if draft.liquid_source == LIQUID_MANUAL:
        first, second = draft.liquid_manual or ("", "")
        # 둘째 식을 끈 동안 둘째 줄은 화면에 없다 — 편집 상태에 남은 값을 검증·저장하지 않는다.
        # 저장값이 없으니 발행도 끈 자동 계산과 같이 0을 찍는다(원장님 결정 2026-10-05).
        manual = (
            _manual_liquid(first, "첫째 줄", required=True, blocking=blocking),
            _manual_liquid(second, "둘째 줄", required=True, blocking=blocking)
            if settings.liquid2_enabled
            else None,
        )
    return blocking, warnings, computed, manual


def _pres_date_value(raw: str) -> date | None:
    """처방일 칸 글자 → 저장할 날짜. 저장과 정리 문자열(:func:`tidy`)이 함께 지난다."""
    return rules.parse_pres_date_input(textnorm.clean(raw))


@dataclass(frozen=True)
class Tidy:
    """칸을 벗어날 때 그 칸에 넣을 문자열. ``None``은 "바꾸지 않음"이다(ADR-004 결정 17-3)."""

    pres_date: str | None
    payment_amount: str | None


def tidy(draft: Draft) -> Tidy:
    """처방일·금액 칸의 정리 문자열 — **저장한 뒤 열면 그 칸에 돌아올 문자열**과 같다.

    새 정규화를 두지 않는다. 저장(:func:`_normalized_fields`)이 쓰는 해석 함수로 읽고 열기
    (:func:`load`)가 쓰는 표기 함수로 되돌린다. 읽을 수 없거나 비었거나 이미 같으면 ``None``.
    """
    parsed = _pres_date_value(draft.pres_date)
    pres_date = None if parsed is None else rules.format_pres_date(parsed.isoformat())
    payment = rules.format_payment(*rules.split_payment(draft.payment_amount))
    return Tidy(
        pres_date=None if pres_date == draft.pres_date else pres_date,
        payment_amount=None if not payment or payment == draft.payment_amount else payment,
    )


def _tags(selected: Sequence[str], allowed: tuple[str, ...]) -> str:
    """태그 키를 화이트리스트로 거르고 **서식 목록 순서로** 잇는다(누른 순서가 아니다)."""
    chosen = {textnorm.clean(key) for key in selected}
    return ",".join(key for key in allowed if key in chosen)


def _normalized_fields(draft: Draft) -> dict[str, object]:
    """편집 상태의 **계산값이 아닌 칸**을 저장 모양으로 바꾼다. 화면 저장과 가져오기가 함께 지난다.

    환자 세 칸·그램·약재총량·총물량·출처는 여기 없다 — 부르는 쪽이 채운다(ADR-003 §6-1).
    """
    pres_date = _pres_date_value(draft.pres_date)
    payment_date = rules.parse_pres_date(textnorm.clean(draft.payment_date))
    payment_amount, payment_text = rules.split_payment(draft.payment_amount)
    return {
        # 검증을 통과한 뒤에만 오므로 읽히지 않는 날짜는 오지 않는다. 그래도 빈 문자열로 바꾸지
        # 않는다 — `date`는 NOT NULL이라 빈 문자열이 통과해 조용한 소실이 된다.
        "date": pres_date.isoformat() if pres_date is not None else textnorm.clean(draft.pres_date),
        "formula_name": textnorm.clean(draft.formula_name) or None,
        "formula_source": textnorm.clean(draft.formula_source) or None,
        "chub_count": rules.parse_number(draft.chub_count),
        "dose_cc": rules.parse_number(draft.dose_cc),
        "po_count": rules.parse_number(draft.po_count),
        "don_to_gram": rules.parse_number(draft.don_to_gram),
        "medicine_kind_slot": draft.medicine_kind_slot,
        "reference": textnorm.clean(draft.reference) or None,
        "etc_caution": textnorm.clean(draft.etc_caution) or None,
        "memo": textnorm.clean(draft.memo) or None,
        "caution_tags": _tags(draft.caution_tags, _CAUTION_KEYS),
        "reference_tags": _tags(draft.reference_tags, _REFERENCE_KEYS),
        "payment_amount": payment_amount,
        "payment_text": payment_text,
        "payment_date": payment_date.isoformat() if payment_date is not None else None,
        "payment_method": draft.payment_method,
    }


def _normalized_items(draft: Draft) -> list[tuple[int, dict[str, object]]]:
    """이름 있는 약재 줄을 ``(편집 줄 번호, 저장 모양)``으로. 그램은 부르는 쪽이 더한다."""
    items: list[tuple[int, dict[str, object]]] = []
    for row_no, item in enumerate(draft.items[: sheetmap.ITEM_ROW_COUNT], start=1):
        herb_name = textnorm.clean(item.herb_name)
        if not herb_name:
            continue
        items.append(
            (
                row_no,
                {
                    "item_no": len(items) + 1,
                    "herb_name": herb_name,
                    "processing": textnorm.clean(item.processing) or None,
                    "don": rules.parse_number(item.don),
                },
            )
        )
    return items


def _patient_fields(patient: patients.Patient) -> dict[str, object]:
    """이름·차트번호는 마스터에서 복사한다(ADR-001 §2-3)."""
    return {
        "patient_id": patient.id,
        "patient_no": patient.chart_no,
        "patient_name": patient.name,
    }


def _record(
    draft: Draft,
    patient: patients.Patient,
    computed: rules.Computed,
    manual: tuple[float | None, float | None],
) -> tuple[dict[str, object], list[dict[str, object]]]:
    """편집 상태 + 서버 계산 결과 → ``prescription`` 1행 + 약재 N행."""
    items = [
        {**item, "gram": computed.raw_grams[row_no - 1]} for row_no, item in _normalized_items(draft)
    ]

    if draft.liquid_source == LIQUID_MANUAL:
        liquid1, liquid2 = manual
        source = LIQUID_MANUAL
    else:
        liquid1, liquid2 = computed.raw_total_liquid_cc_1, computed.raw_total_liquid_cc_2
        source = LIQUID_AUTO

    record: dict[str, object] = {
        **_patient_fields(patient),
        **_normalized_fields(draft),
        "total_herb_g": computed.raw_total_herb_g,
        "total_liquid_cc": liquid1,
        "total_liquid2_cc": liquid2,
        "total_liquid_source": source,
    }
    return record, items


def _insert_items(conn: sqlite3.Connection, prescription_id: int, items: list[dict]) -> None:
    conn.executemany(
        "INSERT INTO prescription_item (prescription_id, item_no, herb_name, processing, don, gram) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        [
            (prescription_id, it["item_no"], it["herb_name"], it["processing"], it["don"], it["gram"])
            for it in items
        ],
    )


def _insert_new(
    conn: sqlite3.Connection,
    record: dict[str, object],
    items: list[dict[str, object]],
    stamp: str,
    *,
    import_batch: str | None = None,
) -> int:
    """처방 1행 + 약재 N행을 넣는다. **커밋하지 않는다** — 화면 저장과 가져오기가 함께 쓴다.

    ``import_batch``는 주어질 때만 칸 목록에 더한다. :data:`_RECORD_COLUMNS`에 넣지 않는다 —
    재저장 UPDATE가 그 목록만 쓰므로 가져온 처방을 다시 저장해도 묶음 번호가 남는다.
    """
    columns = list(_RECORD_COLUMNS)
    values = [record[column] for column in columns]
    if import_batch is not None:
        columns.append("import_batch")
        values.append(import_batch)
    placeholders = ", ".join("?" for _ in columns)
    cur = conn.execute(
        f"INSERT INTO prescription ({', '.join(columns)}, revision, created_at, updated_at) "
        f"VALUES ({placeholders}, 1, ?, ?)",
        (*values, stamp, stamp),
    )
    new_id = int(cur.lastrowid)
    _insert_items(conn, new_id, items)
    return new_id


@dataclass(frozen=True)
class ImportedRecord:
    """엑셀 파일에서 읽은 처방 1건(ADR-003 §6-1).

    ``draft``는 파일 글자로 채운 편집 상태다(가져오지 않는 칸은 빈 값). 나머지는 **파일 값**이고
    저장 때 다시 계산하지 않는다. ``grams``는 ``draft.items``와 같은 줄 순서다.
    """

    draft: Draft
    grams: tuple[float | None, ...]
    total_herb_g: float | None
    total_liquid_cc: float | None
    total_liquid2_cc: float | None


def insert_imported(
    conn: sqlite3.Connection,
    imported: ImportedRecord,
    patient: patients.Patient,
    *,
    batch: str,
    stamp: str,
) -> int:
    """가져온 처방 1건을 넣는다. **계산하지 않고 커밋하지 않는다**(트랜잭션은 부르는 쪽이 쥔다).

    정규화는 화면 저장과 같은 :func:`_normalized_fields`를 지난다. 그램·약재총량·총물량은 파일
    값 그대로, 총물량 출처는 ``manual``(저장값을 그대로 쓴다는 뜻, ADR-003 §6-3). 환산 1돈이
    비었으면 ``NULL`` 그대로 — 설정 기본값으로 채우지 않는다.

    이 입구는 HTTP 요청 모양(``DraftIn``)에서 닿지 않는다 — 가져오기 라우트는 파일 번호만 받는다.
    화면 저장 API에 그램 칸이 생기는 길은 열리지 않는다.
    """
    draft = imported.draft
    items = [
        {**item, "gram": imported.grams[row_no - 1] if row_no <= len(imported.grams) else None}
        for row_no, item in _normalized_items(draft)
    ]
    record: dict[str, object] = {
        **_patient_fields(patient),
        **_normalized_fields(draft),
        "total_herb_g": imported.total_herb_g,
        "total_liquid_cc": imported.total_liquid_cc,
        "total_liquid2_cc": imported.total_liquid2_cc,
        "total_liquid_source": LIQUID_MANUAL,
    }
    return _insert_new(conn, record, items, stamp, import_batch=batch)


def _snapshot_json(conn: sqlite3.Connection, prescription_id: int) -> str:
    """갱신 **직전** 상태 전체(처방 행 + 약재 행). ``SELECT *``는 의도다 — 컬럼이 늘어도
    스냅샷이 조용히 일부만 남지 않는다."""
    row = conn.execute("SELECT * FROM prescription WHERE id = ?", (prescription_id,)).fetchone()
    items = conn.execute(
        "SELECT * FROM prescription_item WHERE prescription_id = ? ORDER BY item_no, id",
        (prescription_id,),
    ).fetchall()
    return json.dumps(
        {"prescription": dict(row), "items": [dict(item) for item in items]}, ensure_ascii=False
    )


def _now(now: str | None) -> str:
    return now or datetime.now().isoformat(timespec="seconds")


def save(
    conn: sqlite3.Connection,
    draft: Draft,
    *,
    patient_id: int | None,
    prescription_id: int | None,
    settings: Settings,
    kinds: Sequence[MedicineKind],
    confirm_warnings: bool,
    new_patient: NewPatient | None = None,
    today: date | None = None,
    now: str | None = None,
) -> SaveOutcome:
    """처방 1건을 저장한다. ``prescription_id``가 없으면 새 행, 있으면 재저장.

    순서: 환자 확인 → 검증(막는 사유면 :class:`SaveBlocked`, 확인 안 한 경고면
    :class:`NeedsConfirm`) → 트랜잭션 1개. 재저장은 직전 상태를 ``prescription_history``에 남기고
    ``revision``을 올린다. 어떤 예외에도 롤백한다 — 처방 행만 남고 약재가 사라진 반쪽
    의무기록을 만들지 않는다.

    ``new_patient``이면(``patient_id`` 대신, 새 처방만) 검증을 지난 뒤 **같은 트랜잭션에서** 환자를
    등록하고 처방을 넣는다(ADR-004 §5-3). 검증에 막히면 환자도 등록하지 않는다.
    """
    if (patient_id is None) == (new_patient is None):
        raise Rejected("환자를 다시 골라 주세요.")
    if new_patient is not None and prescription_id is not None:
        raise Rejected("새 처방에서만 환자를 새로 등록합니다 — 환자를 다시 골라 주세요.")
    patient = None
    if patient_id is not None:
        patient = patients.get(conn, patient_id)
        if patient is None:
            raise Rejected("환자를 찾지 못했습니다 — 환자를 다시 골라 주세요.")

    blocking, warnings, computed, manual = _validate(draft, settings, kinds, today)
    if blocking:
        raise SaveBlocked(blocking, warnings)
    if warnings and not confirm_warnings:
        raise NeedsConfirm(warnings)

    stamp = _now(now)
    try:
        if patient is None:
            patient = _patient_for_save(conn, new_patient, stamp)
        record, items = _record(draft, patient, computed, manual)
        columns = list(_RECORD_COLUMNS)
        values = [record[column] for column in columns]

        if prescription_id is None:
            new_id = _insert_new(conn, record, items, stamp)
            conn.commit()
            return SaveOutcome(prescription_id=new_id, revision=1, created=True, saved_at=stamp)

        target = conn.execute(
            "SELECT patient_id, revision, deleted_at FROM prescription WHERE id = ?",
            (prescription_id,),
        ).fetchone()
        if target is None:
            raise Rejected("저장할 처방을 찾지 못했습니다 — 새 처방으로 다시 써 주세요.")
        if target["deleted_at"] is not None:
            raise Rejected("지운 처방입니다 — 되돌리기 화면에서 되살린 뒤 저장해 주세요.")
        # 이 대조가 없으면 화면에서 환자만 바꿔 저장했을 때 남의 처방이 통째로 덮인다.
        if target["patient_id"] != patient.id:
            raise Rejected("다른 환자의 처방을 덮어쓰려 했습니다 — 새 처방으로 다시 써 주세요.")

        current_revision = int(target["revision"])
        conn.execute(
            "INSERT INTO prescription_history "
            "(prescription_id, revision, schema_version, snapshot_json, saved_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                prescription_id,
                current_revision,
                HISTORY_SCHEMA_VERSION,
                _snapshot_json(conn, prescription_id),
                stamp,
            ),
        )
        assignments = ", ".join(f"{column} = ?" for column in columns)
        conn.execute(
            f"UPDATE prescription SET {assignments}, revision = revision + 1, updated_at = ? "
            "WHERE id = ?",
            (*values, stamp, prescription_id),
        )
        # 약재 줄은 통째로 갈아끼운다. 처방 행이 아니라 그 내용이고, 직전 줄들은 바로 위 이력
        # 스냅샷에 같은 트랜잭션으로 남았다 — 「처방 장부에 물리 삭제를 두지 않는다」의 대상이 아니다.
        conn.execute("DELETE FROM prescription_item WHERE prescription_id = ?", (prescription_id,))
        _insert_items(conn, prescription_id, items)
        conn.commit()
        return SaveOutcome(
            prescription_id=prescription_id,
            revision=current_revision + 1,
            created=False,
            saved_at=stamp,
        )
    except BaseException:
        conn.rollback()
        raise


# --------------------------------------------------------------------------- 열기


@dataclass(frozen=True)
class Loaded:
    """저장된 처방 1건. ``draft``의 숫자는 전부 ``format_exact`` 문자열이다.

    ``patient``는 마스터의 현재 값이고, ``patient_no``·``patient_name``은 그 처방 행의 값(종이에
    찍힌 사실)이다. 둘이 다르면 화면이 "등록된 이름이 바뀌었습니다"를 **표시만** 한다.
    """

    id: int
    revision: int
    updated_at: str | None
    deleted: bool
    patient: patients.Patient
    patient_no: str
    patient_name: str
    name_changed: bool
    draft: Draft
    #: 엑셀에서 가져온 뒤 한 번도 다시 저장하지 않았다 — 저장값이 파일 원본이라 화면의 계산값과
    #: 다를 수 있다. 서버가 계산하고 화면은 경고 띠만 띄운다(ADR-003 §6-7).
    imported_original: bool = False
    #: 발행물이 없고 가져온 처방도 아니다(ADR-004 결정 17-2). 가져온 처방은 종이가 이미 있다.
    unexported: bool = False


def _exact(value) -> str:
    return "" if value is None else numfmt.format_exact(value)


def _tag_keys(raw: str | None, allowed: tuple[str, ...]) -> tuple[str, ...]:
    chosen = {key.strip() for key in (raw or "").split(",")}
    return tuple(key for key in allowed if key in chosen)


def load(conn: sqlite3.Connection, prescription_id: int) -> Loaded | None:
    """처방 1건을 읽는다. 없으면 ``None``. 묘비 행도 읽는다(``deleted``로 알린다)."""
    row = conn.execute("SELECT * FROM prescription WHERE id = ?", (prescription_id,)).fetchone()
    if row is None:
        return None
    patient = patients.get(conn, row["patient_id"])
    item_rows = conn.execute(
        "SELECT herb_name, processing, don FROM prescription_item "
        "WHERE prescription_id = ? ORDER BY item_no, id",
        (prescription_id,),
    ).fetchall()

    manual = row["total_liquid_source"] == LIQUID_MANUAL
    draft = Draft(
        pres_date=rules.format_pres_date(row["date"]),
        formula_name=row["formula_name"] or "",
        formula_source=row["formula_source"] or "",
        medicine_kind_slot=row["medicine_kind_slot"],
        chub_count=_exact(row["chub_count"]),
        dose_cc=_exact(row["dose_cc"]),
        po_count=_exact(row["po_count"]),
        don_to_gram=_exact(row["don_to_gram"]),
        items=tuple(
            DraftItem(
                herb_name=item["herb_name"],
                processing=item["processing"] or "",
                don=_exact(item["don"]),
            )
            for item in item_rows
        ),
        liquid_source=LIQUID_MANUAL if manual else LIQUID_AUTO,
        liquid_manual=(
            (_exact(row["total_liquid_cc"]), _exact(row["total_liquid2_cc"])) if manual else None
        ),
        caution_tags=_tag_keys(row["caution_tags"], _CAUTION_KEYS),
        reference_tags=_tag_keys(row["reference_tags"], _REFERENCE_KEYS),
        reference=row["reference"] or "",
        etc_caution=row["etc_caution"] or "",
        memo=row["memo"] or "",
        payment_amount=rules.format_payment(row["payment_amount"], row["payment_text"]),
        payment_date=row["payment_date"] or "",
        payment_method=row["payment_method"],
    )
    return Loaded(
        id=row["id"],
        revision=row["revision"],
        updated_at=row["updated_at"],
        deleted=row["deleted_at"] is not None,
        patient=patient,
        patient_no=row["patient_no"],
        patient_name=row["patient_name"],
        name_changed=(
            textnorm.clean(row["patient_name"]) != textnorm.clean(patient.name)
            or row["patient_no"] != patient.chart_no
        ),
        draft=draft,
        imported_original=row["import_batch"] is not None and row["revision"] == 1,
        unexported=_unexported(row),
    )


def _unexported(row: sqlite3.Row) -> bool:
    """미발행 판정 — 열기와 환자별 목록이 함께 쓴다(ADR-004 결정 17-2)."""
    return not row["exported_file"] and row["import_batch"] is None


def _today_pres_date(today: date | None) -> str:
    """새 처방의 처방일. 새 초안과 복사 초안이 함께 쓴다."""
    return rules.format_pres_date(today or date.today())


def copy_draft(
    conn: sqlite3.Connection, prescription_id: int, *, patient_id: int, today: date | None = None
) -> tuple[patients.Patient, Draft] | None:
    """과거 처방을 복사한 새 초안 — 열기와 같은 변환에서 **처방일만 오늘**이다(ADR-004 결정 17-1).

    그 처방이 ``patient_id``의 것이고 지우지 않은 것일 때만 준다. 아니면 ``None`` — 남의 처방이
    지금 환자의 종이로 복사되는 길을 막는다. 아무것도 쓰지 않는다.
    """
    loaded = load(conn, prescription_id)
    if loaded is None or loaded.deleted or loaded.patient.id != patient_id:
        return None
    return loaded.patient, replace(loaded.draft, pres_date=_today_pres_date(today))


def applied_from(conn: sqlite3.Connection, prescription_id: int) -> formulary.Applied | None:
    """과거 처방을 서식 얹기 모양으로 — 처방명·출전·약재 줄만(ADR-005 결정 4-4).

    다른 환자의 처방을 얹는 길이다. 첩수·용량·포수·환산·복용주의는 ``None``(화면 값을 건드리지 않음)이고
    결제·메모·환자 칸은 모양에 없다 — 그 환자의 고유 내용이 지금 환자의 종이로 넘어가지 않는다.
    없거나 지운 처방은 ``None``. 아무것도 쓰지 않는다.
    """
    loaded = load(conn, prescription_id)
    if loaded is None or loaded.deleted:
        return None
    draft = loaded.draft
    return formulary.Applied(
        formula_name=draft.formula_name,
        formula_source=draft.formula_source or None,
        chub_count=None,
        dose_cc=None,
        po_count=None,
        don_to_gram=None,
        caution_tags=None,
        items=tuple(
            formulary.AppliedItem(herb_name=item.herb_name, processing=item.processing, don=item.don or None)
            for item in draft.items
            if textnorm.clean(item.herb_name)
        ),
    )


def new_draft(settings: Settings, today: date | None = None) -> Draft:
    """새 처방의 처음 편집 상태 — 설정은 새 처방의 기본값이다(ADR-001 §1-5)."""
    return Draft(
        pres_date=_today_pres_date(today),
        formula_name="",
        formula_source="",
        medicine_kind_slot=None,
        chub_count="",
        dose_cc="",
        po_count="",
        don_to_gram=numfmt.format_exact(settings.don_to_gram),
        items=(),
        liquid_source=LIQUID_AUTO if settings.auto_calc_default else LIQUID_MANUAL,
        liquid_manual=None if settings.auto_calc_default else ("", ""),
        caution_tags=(),
        reference_tags=(),
        reference="",
        etc_caution="",
        memo="",
        payment_amount="",
        payment_date="",
        payment_method=None,
    )


# --------------------------------------------------------------------------- 지우기·되살리기


def delete(
    conn: sqlite3.Connection, prescription_id: int, *, patient_id: int, now: str | None = None
) -> None:
    """처방 1건을 묘비로 만든다. **행을 지우지 않는다.**

    환자 번호를 함께 받아 대조한다 — 화면이 다른 환자의 처방 번호를 실어 보내도 지워지지
    않는다. 이미 묘비면 멱등하게 성공하고 장부를 겹쳐 쌓지 않는다.

    ``revision``을 올리지 않고 이력 스냅샷도 남기지 않는다 — 내용이 바뀌지 않는다. 조작
    사실은 ``prescription_deletion``이 받는다.
    """
    target = conn.execute(
        "SELECT patient_id FROM prescription WHERE id = ?", (prescription_id,)
    ).fetchone()
    if target is None:
        raise Rejected("지울 처방을 찾지 못했습니다.")
    if target["patient_id"] != patient_id:
        raise Rejected("다른 환자의 처방을 지우려 했습니다 — 화면을 다시 열어 주세요.")
    _set_tombstone(conn, prescription_id, deleted=True, now=now)


def restore(conn: sqlite3.Connection, prescription_id: int, *, now: str | None = None) -> None:
    """묘비를 되돌린다. 이미 살아 있으면 멱등하게 성공한다.

    환자 대조를 걸지 않는다 — 되돌리기 화면은 모든 환자의 묘비를 보여 주므로 대조할 값을
    화면 스스로 대게 되어 실효가 없다. 되살리기는 자료를 지우지 않는 방향이다.
    """
    exists = conn.execute(
        "SELECT 1 FROM prescription WHERE id = ?", (prescription_id,)
    ).fetchone()
    if exists is None:
        raise Rejected("되살릴 처방을 찾지 못했습니다.")
    _set_tombstone(conn, prescription_id, deleted=False, now=now)


def _set_tombstone(
    conn: sqlite3.Connection, prescription_id: int, *, deleted: bool, now: str | None
) -> None:
    stamp = _now(now)
    try:
        if deleted:
            changed = conn.execute(
                "UPDATE prescription SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL",
                (stamp, prescription_id),
            ).rowcount
        else:
            changed = conn.execute(
                "UPDATE prescription SET deleted_at = NULL WHERE id = ? AND deleted_at IS NOT NULL",
                (prescription_id,),
            ).rowcount
        if changed:
            conn.execute(
                "INSERT INTO prescription_deletion (prescription_id, action, acted_at) "
                "VALUES (?, ?, ?)",
                (prescription_id, "delete" if deleted else "restore", stamp),
            )
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


@dataclass(frozen=True)
class DeletedEntry:
    id: int
    deleted_at: str
    date: str
    patient_no: str
    patient_name: str
    formula_name: str


def deleted_entries(conn: sqlite3.Connection, limit: int = MAX_DELETED) -> tuple[list[DeletedEntry], int]:
    """묘비 목록(최근 지운 것이 위)과 총 건수. 같은 초에 지운 둘의 순서는 ``id``로 정한다."""
    rows = conn.execute(
        "SELECT id, deleted_at, date, patient_no, patient_name, formula_name "
        "FROM prescription WHERE deleted_at IS NOT NULL "
        "ORDER BY deleted_at DESC, id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    total = conn.execute(
        "SELECT COUNT(*) FROM prescription WHERE deleted_at IS NOT NULL"
    ).fetchone()[0]
    return (
        [
            DeletedEntry(
                id=row["id"],
                deleted_at=row["deleted_at"],
                date=rules.format_pres_date(row["date"]),
                patient_no=row["patient_no"],
                patient_name=row["patient_name"],
                formula_name=row["formula_name"] or "",
            )
            for row in rows
        ],
        int(total),
    )


@dataclass(frozen=True)
class PatientEntry:
    id: int
    date: str
    formula_name: str
    unexported: bool = False


def patient_entries(
    conn: sqlite3.Connection, patient_id: int, limit: int = MAX_PATIENT_ENTRIES
) -> tuple[list[PatientEntry], int]:
    """한 환자의 지우지 않은 처방(처방일이 늦은 것이 위)과 총 건수. 같은 날 둘은 ``id``로 정한다."""
    rows = conn.execute(
        "SELECT id, date, formula_name, exported_file, import_batch FROM prescription "
        "WHERE patient_id = ? AND deleted_at IS NULL "
        "ORDER BY date DESC, id DESC LIMIT ?",
        (patient_id, limit),
    ).fetchall()
    total = conn.execute(
        "SELECT COUNT(*) FROM prescription WHERE patient_id = ? AND deleted_at IS NULL",
        (patient_id,),
    ).fetchone()[0]
    return (
        [
            PatientEntry(
                id=row["id"],
                date=rules.format_pres_date(row["date"]),
                formula_name=row["formula_name"] or "",
                unexported=_unexported(row),
            )
            for row in rows
        ],
        int(total),
    )


# --------------------------------------------------------------------------- 처방 찾기 (ADR-009)

#: 처방 찾기 한 번에 돌려주는 최대 줄 수. 넘치면 ``PrescriptionsFound.more``가 참이다(결정 4).
FIND_LIMIT = 50

# 읽힌 처방일은 ISO로 저장된다. 읽지 못한 원문 행은 기간 판정에서 뺀다(결정 3-2, ``patients.search``와 같은 꼴).
_ISO_DATE_GLOB = "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]"


class PeriodInvalid(Exception):
    """기간 칸을 읽지 못했거나 시작이 끝보다 늦다 — 고치지 않고 거절한다(결정 3-3).

    메시지에 친 글자를 싣지 않는다(결정 10).
    """

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class FoundEntry:
    """처방 찾기 한 줄. 환자는 마스터의 지금 값이다(결정 1-2)."""

    id: int
    date: str
    formula_name: str
    formula_source: str | None
    chub_count: str | None
    patient: patients.Patient
    #: 엑셀에서 가져온 뒤 한 번도 다시 저장하지 않았다(``Loaded.imported_original``와 같은 뜻).
    imported_original: bool


@dataclass(frozen=True)
class PrescriptionsFound:
    rows: list[FoundEntry]
    more: bool
    start: date | None
    end: date | None


def _period_bound(raw: str, label: str) -> date | None:
    if not textnorm.clean(raw):
        return None
    parsed = _pres_date_value(raw)
    if parsed is None:
        raise PeriodInvalid(f"기간의 {label}을 날짜로 읽지 못했습니다 — 2026.7.24처럼 써 주세요.")
    return parsed


def find_words(query: str) -> list[str]:
    """검색칸 글자 → 찾을 낱말(정규화·중복 제거, 처음 나온 순서). 처방명 상한은 낱말 하나에 건다(결정 2)."""
    words: list[str] = []
    for raw in textnorm.clean(query).split():
        word = formulary.normalize_query(raw)
        if word and word not in words:
            words.append(word)
    return words


def find(
    conn: sqlite3.Connection, query: str, start: str, end: str, limit: int = FIND_LIMIT
) -> PrescriptionsFound:
    """처방명·약재명 부분 일치와 기간으로 지우지 않은 처방을 찾는다. 아무것도 쓰지 않는다.

    낱말마다 처방명이나 약재 줄 하나에 들어야 한다(그리고 조건). 기간은 처방일 입력과 같은 해석 함수를
    지나고 시작일·끝일 당일을 포함한다. 검색칸·기간이 모두 비면 SQL을 돌리지 않는다(결정 3-4).
    질의어는 언제나 바인드 인자로 넘긴다(결정 10).
    """
    start_date = _period_bound(start, "시작일")
    end_date = _period_bound(end, "끝일")
    if start_date and end_date and start_date > end_date:
        raise PeriodInvalid("기간의 시작일이 끝일보다 늦습니다.")
    words = find_words(query)
    if not words and start_date is None and end_date is None:
        return PrescriptionsFound(rows=[], more=False, start=None, end=None)

    where = ["p.deleted_at IS NULL"]
    params: list[object] = []
    for word in words:
        pattern = f"%{formulary.escape_like(word)}%"
        where.append(
            # 상관 부분 질의 — 낱말이 늘어도 처방 한 행에서 맞는 약재 줄을 찾으면 멈춘다(010-N3 실측).
            "(p.formula_name LIKE ? ESCAPE '\\' OR EXISTS (SELECT 1 FROM prescription_item i "
            "WHERE i.prescription_id = p.id AND i.herb_name LIKE ? ESCAPE '\\'))"
        )
        params += [pattern, pattern]
    if start_date is not None or end_date is not None:
        where.append(f"p.date GLOB '{_ISO_DATE_GLOB}'")
    if start_date is not None:
        where.append("p.date >= ?")
        params.append(start_date.isoformat())
    if end_date is not None:
        where.append("p.date <= ?")
        params.append(end_date.isoformat())
    params.append(limit + 1)
    rows = conn.execute(
        "SELECT p.id, p.date, p.formula_name, p.formula_source, p.chub_count, p.import_batch, p.revision, "
        "pt.id AS pid, pt.chart_no, pt.name FROM prescription p JOIN patient pt ON pt.id = p.patient_id "
        f"WHERE {' AND '.join(where)} "
        f"ORDER BY (p.date GLOB '{_ISO_DATE_GLOB}') DESC, p.date DESC, p.id DESC LIMIT ?",
        params,
    ).fetchall()
    return PrescriptionsFound(
        rows=[
            FoundEntry(
                id=row["id"],
                date=rules.format_pres_date(row["date"]),
                formula_name=row["formula_name"] or "",
                formula_source=row["formula_source"] or None,
                chub_count=_exact(row["chub_count"]) or None,
                patient=patients.Patient(id=row["pid"], chart_no=row["chart_no"], name=row["name"]),
                imported_original=row["import_batch"] is not None and row["revision"] == 1,
            )
            for row in rows[:limit]
        ],
        more=len(rows) > limit,
        start=start_date,
        end=end_date,
    )
