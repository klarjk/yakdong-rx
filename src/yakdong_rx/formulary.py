"""기본 처방 서식(``formula_template``) 찾기와 「현재 처방전에 얹기」 변환.

원본 ``formulary``에서 찾기와 얹기만 옮겼다. 원본의 폴더 xlsx 적재(``sync_templates``)는 옮기지
않는다 — 공개판에는 그 폴더가 없다. 이 테이블은 기동 때 ``builtinformula.sync``가 자료 파일로 채운다(ADR-008).

얹기 결과(:class:`Applied`)는 화면 계약 ``AppliedFormula``(ADR-002 2-6 #13)의 모양이다.

- **숫자는 전부 ``format_exact`` 문자열이다**(ADR-002 3-4). 표시용 반올림을 쓰면 1돈 3.75g
  서식이 3.8로 굳는다.
- ``None``은 "화면의 현재 값을 건드리지 않는다"이다. 서식의 빈 첩수·빈 출전이 화면에 이미 적힌
  값을 지우지 않는다(원본 ``merge_into_form``의 규칙).
- 약재는 **통째로 갈아끼운다.** 앞부분만 덮으면 직전 처방의 약재가 뒤에 남아 섞인다.
- 복용주의: 이 테이블의 ``NULL``은 "모름"이라 ``None``(건드리지 않음)이고, ``''``은 "봤고 강조
  없음"이라 ``()``(전부 해제)다. ``user_formula``와 뜻이 정반대인 것을 여기서 흡수한다 — 화면은
  한 가지 뜻만 안다. **truthy 검사로 가르지 않는다** — ``''``이 "건드리지 않음"으로 접힌다.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from yakdong_rx import numfmt, rules, sheetmap, textnorm

# 질의어 길이 상한 — 처방명 칸 상한보다 긴 이름은 저장되지 않는다.
_MAX_QUERY_LEN = rules.MAX_SHORT_TEXT
_DEFAULT_LIMIT = 20

_CAUTION_KEYS = tuple(key for key, _ in sheetmap.CAUTION_ITEMS)


@dataclass(frozen=True)
class Suggestion:
    """찾기 후보 1건. 약재는 얹을 때 읽는다."""

    id: int
    formula_name: str
    formula_source: str | None
    #: 내 서식이 얹을 때 복용주의를 건드리지 않는가(ADR-007 6-5). 기본 서식은 언제나 거짓.
    caution_kept: bool = False


@dataclass(frozen=True)
class AppliedItem:
    herb_name: str
    processing: str
    don: str | None


@dataclass(frozen=True)
class Applied:
    """서식 → 처방전. 화면 계약 ``AppliedFormula``와 같은 모양이다."""

    formula_name: str
    formula_source: str | None
    chub_count: str | None
    dose_cc: str | None
    po_count: str | None
    don_to_gram: str | None
    caution_tags: tuple[str, ...] | None
    items: tuple[AppliedItem, ...]


def escape_like(value: str) -> str:
    """SQLite ``LIKE`` 패턴 이스케이프(``ESCAPE '\\'`` 절과 짝). 빠뜨리면 ``%`` 한 글자로 전량이
    반환된다. 이스케이프 문자 자체를 먼저 처리해야 순서가 꼬이지 않는다."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def normalize_query(query: str | None) -> str:
    """찾기 질의어 → 저장 형태(:func:`textnorm.clean`)와 같은 꼴. 빈 문자열이면 찾지 않는다.

    정규화 전에 한 번 잘라 큰 입력을 정규화하지 않는다 — NFD 한글 한 글자가 코드포인트 셋까지
    늘어나므로 넉넉히 네 배를 남기고, 정규화 뒤 상한으로 다시 자른다(``herbs.search_herbs``와 같다).
    """
    if not query:
        return ""
    return textnorm.clean(str(query)[: _MAX_QUERY_LEN * 4])[:_MAX_QUERY_LEN].strip()


_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def _ascii_lower(value: str) -> str:
    """SQLite ``LIKE``처럼 영문 A~Z만 소문자로. ``str.lower``는 영문 밖 문자까지 바꿔 찾기와 어긋난다."""
    return value.translate(_ASCII_LOWER)


def rank(rows: list[sqlite3.Row], normalized: str, limit: int) -> list[Suggestion]:
    """접두 일치 우선 · 이름순으로 ``limit``개. 접두 판정은 찾기(``LIKE``)와 같이 영문 대소문자를 무시한다."""
    prefix = _ascii_lower(normalized)
    ranked = sorted(
        rows,
        key=lambda row: (
            not _ascii_lower(str(row["formula_name"])).startswith(prefix),
            str(row["formula_name"]),
        ),
    )
    return [
        Suggestion(
            id=row["id"],
            formula_name=row["formula_name"],
            formula_source=row["formula_source"],
            caution_kept="caution_kept" in row.keys() and bool(row["caution_kept"]),
        )
        for row in ranked[: max(0, limit)]
    ]


def exact_or_none(value) -> str | None:
    return None if value is None else numfmt.format_exact(float(value))


def append_memo(current: str, note: str) -> str | None:
    """얹을 서식의 덧붙일 글을 지금 메모 뒤에 붙인다(ADR-004 11-6). ``None``은 "메모를 건드리지 않음".

    덮지 않고 덧붙인다 — 사람이 적은 메모를 지우지 않는다. 같은 글이 이미 들어 있으면 다시 붙이지 않는다.
    """
    memo = textnorm.clean(current)
    extra = textnorm.clean(note)
    if not extra or extra in memo:
        return None
    if not memo:
        return extra
    return f"{memo}\n{extra}"


def caution_keys(raw: str) -> tuple[str, ...]:
    """저장된 태그 문자열 → 화이트리스트를 지난 키 목록(서식 목록 순서)."""
    chosen = {textnorm.clean(key) for key in raw.split(",")}
    return tuple(key for key in _CAUTION_KEYS if key in chosen)


def to_applied(row: sqlite3.Row, items: list[sqlite3.Row], caution_tags: tuple[str, ...] | None) -> Applied:
    """서식 행 + 약재 행 → :class:`Applied`. 두 테이블이 같이 쓴다(복용주의만 호출자가 정한다)."""
    return Applied(
        formula_name=row["formula_name"] or "",
        formula_source=row["formula_source"] or None,
        chub_count=exact_or_none(row["chub_count"]),
        dose_cc=exact_or_none(row["dose_cc"]),
        po_count=exact_or_none(row["po_count"]),
        don_to_gram=exact_or_none(row["don_to_gram"]),
        caution_tags=caution_tags,
        # 저장된 그램은 읽지 않는다 — 그램은 얹은 뒤 서버 미리보기가 다시 계산한다.
        items=tuple(
            AppliedItem(
                herb_name=item["herb_name"],
                processing=item["processing"] or "",
                don=exact_or_none(item["don"]),
            )
            for item in items
        ),
    )


def search_templates(
    conn: sqlite3.Connection, query: str | None, limit: int = _DEFAULT_LIMIT
) -> list[Suggestion]:
    """처방명에 ``query``가 들어 있는 기본 서식. 빈 질의는 빈 목록이다(전체를 쏟지 않는다)."""
    normalized = normalize_query(query)
    if not normalized:
        return []
    # 정렬·자르기를 SQL에서 한다(ADR-008 결정 8). 순서가 ``rank``와 같다 — LIKE는 영문 A~Z만 대소문자를
    # 무시하고, BINARY 정렬은 코드 포인트 순이다. 끝 키 id가 동명 처방을 자료 파일 순서로 고정한다.
    escaped = escape_like(normalized)
    rows = conn.execute(
        "SELECT id, formula_name, formula_source FROM formula_template "
        "WHERE formula_name LIKE :contains ESCAPE '\\' "
        "ORDER BY NOT (formula_name LIKE :prefix ESCAPE '\\'), formula_name, id "
        "LIMIT :limit",
        {"contains": f"%{escaped}%", "prefix": f"{escaped}%", "limit": max(0, limit)},
    ).fetchall()
    return rank(rows, normalized, limit)


def applied_template(conn: sqlite3.Connection, template_id: int) -> Applied | None:
    """기본 서식 1건을 얹기 모양으로 읽는다. 없는 번호는 ``None``."""
    row = conn.execute("SELECT * FROM formula_template WHERE id = ?", (template_id,)).fetchone()
    if row is None:
        return None
    items = conn.execute(
        "SELECT herb_name, processing, don FROM formula_template_item "
        "WHERE template_id = ? ORDER BY item_no, id",
        (template_id,),
    ).fetchall()
    raw = row["caution_tags"]
    return to_applied(row, items, None if raw is None else caution_keys(raw))
