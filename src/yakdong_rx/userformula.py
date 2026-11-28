"""내 서식(``user_formula``) — 처방전 화면에서 저장하고, 찾고, 얹고, 지운다.

**이 모듈이 ``user_formula``·``user_formula_item``의 유일한 쓰기 경로다.** 다른 모듈이 두 테이블에
직접 INSERT·UPDATE·DELETE하지 않는다.

지키는 규약(원본 ``userformula``에서 옮김).

1. **그램은 화면에서 받지 않는다.** 저장 요청에 그램 칸이 없고, ``rules.compute``의 서버 재계산분만
   저장한다. 얹기 경로는 저장된 그램을 읽지 않는다.
2. **사람이 친 글자는 ``textnorm.clean``만 지난다.** 저장·이름 대조·찾기가 같은 함수를 지난다 —
   ``UNIQUE(formula_name)``은 바이트 비교라, 분해형(NFD) 이름을 그대로 넣으면 눈에 같은 이름이 두
   행이 되고 덮어쓰기가 조용히 실패한다.
3. **UPSERT를 쓰지 않는다.** 덮어쓰기는 지우고 다시 넣는다 — 약재가 줄어든 서식을 덮을 때 옛 약재
   행이 남는 경로를 없앤다. 약재 행은 ``ON DELETE CASCADE``로 함께 사라진다.
4. **환자 관련 검증을 두지 않는다.** ``rules.validate_for_save``를 부르지 않는다 — 차트번호·처방일을
   막아 "환자 없는 빈 처방전에서도 서식은 저장된다"를 깬다. 저장 입력에 환자 칸 자체가 없다.
5. 복용주의 ``''``은 "전부 해제"라는 값이다(컬럼이 ``NOT NULL``) — 얹을 때 목록(빈 목록 포함)이다.
   단 ``caution_kept``가 참인 서식(가져올 때 복용주의를 못 읽음, ADR-007 6-5)은 얹을 때 ``None``
   — 복용주의를 건드리지 않는다. 그때 ``caution_tags``는 언제나 ``''``이다.
   찾기 결과 줄에서 가져온 원본 처방을 서식으로 옮길 때도 참이다(:func:`from_prescription`, ADR-009 8-3).
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass

from yakdong_rx import formulary, rules, sheetmap, textnorm
from yakdong_rx.prescriptions import DraftItem, Loaded
from yakdong_rx.settings import Settings

# 찾기 한 번에 내 서식이 차지하는 최대 자리. 남는 자리는 기본 서식이 채운다.
USER_LIMIT = 10

#: 이름 칸을 막는 두 문장. 찾기 결과 줄 창구가 이 문장을 알아보고 찾기 전용 문장으로 바꾼다(ADR-009, DECISIONS-010 7·10).
NO_NAME_MESSAGE = "처방명 칸이 비어 있습니다 — 서식 이름이 됩니다."
NAME_TOO_LONG_MESSAGE = f"처방명 칸이 너무 깁니다 — {rules.MAX_SHORT_TEXT}자 이내로 줄여 주세요."


@dataclass(frozen=True)
class Problem:
    """저장을 막는 문제 하나 — 사유 코드와 화면 문장(ADR-007 3-3)."""

    code: str
    message: str


class Blocked(Exception):
    """저장하지 않았다 — 막는 사유 문장 목록과 같은 순서의 사유 코드 목록."""

    def __init__(self, reasons: list[str], codes: list[str] | None = None):
        super().__init__("; ".join(reasons))
        self.reasons = reasons
        self.codes = codes or []


class NameTaken(Exception):
    """같은 이름의 내 서식이 있다 — 덮어쓸지 물어야 한다."""


@dataclass(frozen=True)
class Draft:
    """서식으로 저장할 처방전 칸 — 사람이 친 문자열 그대로."""

    formula_name: str
    formula_source: str
    chub_count: str
    dose_cc: str
    po_count: str
    don_to_gram: str
    items: tuple[DraftItem, ...]
    caution_tags: tuple[str, ...]
    #: 얹을 때 복용주의를 건드리지 않는다(ADR-007 6-5). 참이면 ``caution_tags``는 버린다.
    caution_kept: bool = False


@dataclass(frozen=True)
class Saved:
    id: int
    formula_name: str
    replaced: bool


# --------------------------------------------------------------------------- 저장


def _validate(draft: Draft, computed: rules.Computed) -> list[Problem]:
    reasons: list[Problem] = []
    name = textnorm.clean(draft.formula_name)
    if not name:
        reasons.append(Problem("no_formula_name", NO_NAME_MESSAGE))
    if not any(textnorm.clean(item.herb_name) for item in draft.items):
        reasons.append(Problem("no_herbs", "약재가 한 줄도 없습니다."))
    if len(draft.items) > sheetmap.ITEM_ROW_COUNT:
        reasons.append(
            Problem(
                "too_many_herbs",
                f"약재는 {sheetmap.ITEM_ROW_COUNT}줄까지 넣을 수 있습니다 — 줄을 줄여 주세요.",
            )
        )

    def too_long(value: str) -> bool:
        return len(textnorm.clean(value)) > rules.MAX_SHORT_TEXT

    limit = f"{rules.MAX_SHORT_TEXT}자 이내로 줄여 주세요."
    if too_long(draft.formula_name):
        reasons.append(Problem("too_long", NAME_TOO_LONG_MESSAGE))
    if too_long(draft.formula_source):
        reasons.append(Problem("too_long", f"출전 칸이 너무 깁니다 — {limit}"))
    for row_no, item in enumerate(draft.items[: sheetmap.ITEM_ROW_COUNT], start=1):
        if too_long(item.herb_name):
            reasons.append(Problem("too_long", f"{row_no}번째 약재명 칸이 너무 깁니다 — {limit}"))
        if too_long(item.processing):
            reasons.append(Problem("too_long", f"{row_no}번째 수치 칸이 너무 깁니다 — {limit}"))
    # 숫자로 읽히지 않는 칸은 막는다 — 그대로 두면 빈 값(NULL)으로 조용히 저장된다.
    reasons.extend(Problem("not_number", warning) for warning in computed.warnings)
    return reasons


def _compute(draft: Draft, settings: Settings) -> rules.Computed:
    form: dict[str, str] = {
        "chub_count": draft.chub_count,
        "dose_cc": draft.dose_cc,
        "po_count": draft.po_count,
        "don_to_gram": draft.don_to_gram,
    }
    for row_no, item in enumerate(draft.items[: sheetmap.ITEM_ROW_COUNT], start=1):
        form[f"don_{row_no}"] = item.don
    return rules.compute(form, settings)


def from_prescription(loaded: Loaded, formula_name: str) -> Draft:
    """저장된 처방 1건 → 서식으로 저장할 칸(ADR-009 8-3). 이름은 이름 칸 글자이고 장부 처방명이 아니다.

    그램·총량은 넘기지 않는다 — :func:`save`가 돈수 × 환산으로 다시 계산한다. 가져온 뒤 다시 저장하지 않은
    처방은 복용주의를 읽지 않고 들어왔으므로 ``caution_kept``로 둔다 — 빈 값을 「전부 해제」로 옮기지 않는다.
    """
    draft = loaded.draft
    return Draft(
        formula_name=formula_name,
        formula_source=draft.formula_source,
        chub_count=draft.chub_count,
        dose_cc=draft.dose_cc,
        po_count=draft.po_count,
        don_to_gram=draft.don_to_gram,
        items=draft.items,
        caution_tags=draft.caution_tags,
        caution_kept=loaded.imported_original,
    )


def check(draft: Draft, *, settings: Settings) -> list[Problem]:
    """저장을 막는 문제 목록(빈 목록 = 저장할 수 있음). 저장(:func:`save`)과 가져오기 미리보기가 함께 지난다."""
    return _validate(draft, _compute(draft, settings))


def fingerprint(conn: sqlite3.Connection, formula_id: int) -> str | None:
    """저장된 서식 행·약재 줄의 해시. 없는 번호는 ``None``. 덮어쓰기 대조에 쓴다(ADR-004 6-6)."""
    row = conn.execute("SELECT * FROM user_formula WHERE id = ?", (formula_id,)).fetchone()
    if row is None:
        return None
    items = conn.execute(
        "SELECT * FROM user_formula_item WHERE formula_id = ? ORDER BY item_no, id", (formula_id,)
    ).fetchall()
    payload = json.dumps(
        {"formula": dict(row), "items": [dict(item) for item in items]},
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def save(
    conn: sqlite3.Connection,
    draft: Draft,
    *,
    settings: Settings,
    overwrite: bool,
    expect: tuple[int, str] | None = None,
) -> Saved:
    """처방전 칸을 내 서식으로 저장한다.

    같은 이름이 있고 ``overwrite``가 거짓이면 :class:`NameTaken` — 아무것도 바꾸지 않는다. 막는
    사유가 있으면 :class:`Blocked`. 어떤 예외에도 롤백한다 — 서식 행만 남고 약재가 빈 반쪽 저장을
    만들지 않는다.

    ``expect=(번호, 지문)``이면 **쓰기 잠금을 먼저 잡고**(``BEGIN IMMEDIATE``) 그 이름의 지금 행이 그
    번호·지문일 때만 덮는다. 다르면 :class:`NameTaken` — 돌려준 그 판만 덮인다(ADR-004 6-6). 창 앱과
    확장 입구 두 프로세스 사이에서 대조와 덮기가 끼어들지 않게 하려는 순서다.
    """
    computed = _compute(draft, settings)
    problems = _validate(draft, computed)
    if problems:
        raise Blocked([p.message for p in problems], [p.code for p in problems])

    name = textnorm.clean(draft.formula_name)
    if expect is not None:
        conn.execute("BEGIN IMMEDIATE")
    exists = conn.execute("SELECT id FROM user_formula WHERE formula_name = ?", (name,)).fetchone()
    if exists is not None and expect is not None:
        if exists["id"] != expect[0] or fingerprint(conn, exists["id"]) != expect[1]:
            conn.rollback()
            raise NameTaken()
    elif exists is not None and not overwrite:
        # 예외에 처방명을 싣지 않는다 — 누가 이 예외를 로그로 남겨도 이름이 새지 않게.
        raise NameTaken()

    items = [
        (
            textnorm.clean(item.herb_name),
            textnorm.clean(item.processing) or None,
            rules.parse_number(item.don),
            # 줄 번호는 편집 상태의 원래 줄이다 — 빈 줄을 건너뛴 번호로 읽으면 그램이 어긋난다.
            computed.raw_grams[row_no - 1],
        )
        for row_no, item in enumerate(draft.items, start=1)
        if textnorm.clean(item.herb_name)
    ]
    selected = set() if draft.caution_kept else {textnorm.clean(key) for key in draft.caution_tags}
    caution_tags = ",".join(key for key, _ in sheetmap.CAUTION_ITEMS if key in selected)

    try:
        if exists is not None:
            conn.execute("DELETE FROM user_formula WHERE formula_name = ?", (name,))
        cur = conn.execute(
            "INSERT INTO user_formula "
            "(formula_name, formula_source, chub_count, dose_cc, po_count, don_to_gram, caution_tags, "
            "caution_kept) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                name,
                textnorm.clean(draft.formula_source) or None,
                rules.parse_number(draft.chub_count),
                rules.parse_number(draft.dose_cc),
                rules.parse_number(draft.po_count),
                # 환산 1돈 기본값을 박지 않는다 — 칸이 비었으면 NULL이고, 얹을 때 화면 값을 그대로 둔다.
                rules.parse_number(draft.don_to_gram),
                caution_tags,
                1 if draft.caution_kept else 0,
            ),
        )
        formula_id = int(cur.lastrowid)
        conn.executemany(
            "INSERT INTO user_formula_item (formula_id, item_no, herb_name, processing, don, gram) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [(formula_id, item_no, *item) for item_no, item in enumerate(items, start=1)],
        )
        conn.commit()
    except sqlite3.IntegrityError:
        # 확인과 넣기 사이에 같은 이름이 생겼다 — 덮어쓸지 다시 묻는다.
        conn.rollback()
        raise NameTaken() from None
    except BaseException:
        conn.rollback()
        raise
    return Saved(id=formula_id, formula_name=name, replaced=exists is not None)


# --------------------------------------------------------------------------- 찾기·얹기·지우기


def list_all(
    conn: sqlite3.Connection, offset: int = 0, limit: int = 50
) -> tuple[list[formulary.Suggestion], int]:
    """내 서식을 이름순으로 ``offset``부터 ``limit``개와 전체 개수. 읽기만 한다."""
    total = int(conn.execute("SELECT COUNT(*) FROM user_formula").fetchone()[0])
    rows = conn.execute(
        "SELECT id, formula_name, formula_source FROM user_formula ORDER BY formula_name, id "
        "LIMIT ? OFFSET ?",
        (limit, offset),
    ).fetchall()
    return [formulary.Suggestion(r["id"], r["formula_name"], r["formula_source"]) for r in rows], total


def search(conn: sqlite3.Connection, query: str | None, limit: int = USER_LIMIT) -> list[formulary.Suggestion]:
    """처방명에 ``query``가 들어 있는 내 서식. 질의어 정규화·정렬은 기본 서식 찾기와 같다."""
    normalized = formulary.normalize_query(query)
    if not normalized:
        return []
    rows = conn.execute(
        "SELECT id, formula_name, formula_source, caution_kept FROM user_formula "
        "WHERE formula_name LIKE ? ESCAPE '\\'",
        (f"%{formulary.escape_like(normalized)}%",),
    ).fetchall()
    return formulary.rank(rows, normalized, limit)


def applied(conn: sqlite3.Connection, formula_id: int) -> formulary.Applied | None:
    """내 서식 1건을 얹기 모양으로 읽는다. 없는 번호는 ``None``."""
    row = conn.execute("SELECT * FROM user_formula WHERE id = ?", (formula_id,)).fetchone()
    if row is None:
        return None
    items = conn.execute(
        "SELECT herb_name, processing, don FROM user_formula_item "
        "WHERE formula_id = ? ORDER BY item_no, id",
        (formula_id,),
    ).fetchall()
    cautions = None if row["caution_kept"] else formulary.caution_keys(row["caution_tags"] or "")
    return formulary.to_applied(row, items, cautions)


def delete(conn: sqlite3.Connection, formula_id: int) -> str | None:
    """내 서식을 지우고 그 이름을 돌려준다. 없으면 ``None``(아무것도 바꾸지 않는다).

    처방 장부가 아니라 사용자가 만든 서식이라 행을 지운다 — 「물리 삭제 금지」는 처방 장부의 규칙이다.
    """
    row = conn.execute("SELECT formula_name FROM user_formula WHERE id = ?", (formula_id,)).fetchone()
    if row is None:
        return None
    conn.execute("DELETE FROM user_formula WHERE id = ?", (formula_id,))
    conn.commit()
    return row["formula_name"]
