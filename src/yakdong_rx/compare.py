"""처방 비교의 줄 맞춤과 차이 판정 — 순수 함수(ADR-005 결정 2-3).

입출력이 없다. 읽어 온 약재 줄만 받는다. 이름은 ``textnorm.clean``을 지난 글자로만 맞추고 이명을 잇지
않는다. 수치(법제)는 판정에 넣지 않는다. 용량은 돈으로 견준다 — 그램으로 견주면 첩수 차이가 모든 줄을
"다름"으로 만든다.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from yakdong_rx import numfmt, rules, textnorm

#: 담은 칸의 표시. ``None``은 작성 중과 같음.
EXTRA, MORE, LESS, DIFF = "extra", "more", "less", "diff"


@dataclass(frozen=True)
class Herb:
    """칸의 약재 한 줄. ``no``는 그 처방 안의 원래 번호(1부터), ``don``은 읽은 글자 그대로다."""

    no: int
    herb_name: str
    don: str
    gram: str


@dataclass(frozen=True)
class Counts:
    same: int
    diff: int
    extra: int
    missing: int


@dataclass(frozen=True)
class Aligned:
    #: 담은 칸마다 약재 줄의 표시(칸이 ``None``이면 빈 목록). 작성 중이 없으면 모두 ``None``.
    marks: list[list[str | None]]
    #: 담은 칸마다 요약 숫자. 작성 중이 없거나 칸이 ``None``이면 ``None``.
    counts: list[Counts | None]
    #: 「같은 약재 같은 줄」 — (작성 중 칸의 no, 담은 칸들의 no…), 모두 같은지.
    rows: list[tuple[list[int | None], bool]]
    same_rows: int


def herbs(items: Sequence[tuple[str, str | None]], grams: Sequence[str | None]) -> list[Herb]:
    """(약재명, 돈) 줄과 미리보기 그램 → 이름 있는 줄만. 번호는 원래 자리다."""
    found: list[Herb] = []
    for index, (name, don) in enumerate(items):
        herb_name = textnorm.clean(name)
        if not herb_name:
            continue
        gram = grams[index] if index < len(grams) else None
        found.append(Herb(no=index + 1, herb_name=herb_name, don=textnorm.clean(don or ""), gram=gram or ""))
    return found


def display_number(text: str) -> str:
    """돈·첩수 표시 — 숫자로 읽히면 ``format_exact``(사람이 친 자릿수 그대로, ``"1.50"``→``"1.5"``), 안 읽히면 원문.

    ``format_display``(그램 표시용 소수 첫째 자리 반올림)를 쓰지 않는다 — 0.75돈이 0.8로 보이면 다른 용량으로 읽힌다.
    """
    number = rules.parse_number(text)
    return text if number is None else numfmt.format_exact(number)


def don_mark(base: str, other: str) -> str | None:
    """작성 중 돈(``base``)과 담은 칸 돈(``other``)의 차이. 같으면 ``None``."""
    a, b = rules.parse_number(base), rules.parse_number(other)
    if a is not None and b is not None:
        if b > a:
            return MORE
        if b < a:
            return LESS
        return None
    return None if textnorm.clean(base) == textnorm.clean(other) else DIFF


def _keys(column: Sequence[Herb]) -> dict[tuple[str, int], int]:
    """(이름, 같은 이름 안의 k번째) → 칸 안 자리. 한 처방에 같은 이름이 여럿이면 k번째끼리 같은 줄이다."""
    seen: dict[str, int] = {}
    keys: dict[tuple[str, int], int] = {}
    for position, herb in enumerate(column):
        k = seen.get(herb.herb_name, 0)
        seen[herb.herb_name] = k + 1
        keys[(herb.herb_name, k)] = position
    return keys


def align(draft: Sequence[Herb] | None, columns: Sequence[Sequence[Herb] | None]) -> Aligned:
    """작성 중 칸(없으면 ``None``)과 담은 칸들(읽지 못한 칸은 ``None``)을 맞춘다."""
    draft_keys = _keys(draft) if draft else None
    column_keys = [None if column is None else _keys(column) for column in columns]

    marks: list[list[str | None]] = []
    counts: list[Counts | None] = []
    for column, keys in zip(columns, column_keys):
        if column is None or keys is None:
            marks.append([])
            counts.append(None)
            continue
        if draft_keys is None:
            marks.append([None] * len(column))
            counts.append(None)
            continue
        row_marks: list[str | None] = [None] * len(column)
        for key, position in keys.items():
            base = draft_keys.get(key)
            row_marks[position] = EXTRA if base is None else don_mark(draft[base].don, column[position].don)  # type: ignore[index]
        marks.append(row_marks)
        counts.append(
            Counts(
                same=sum(1 for m in row_marks if m is None),
                diff=sum(1 for m in row_marks if m in (MORE, LESS, DIFF)),
                extra=sum(1 for m in row_marks if m == EXTRA),
                missing=sum(1 for key in draft_keys if key not in keys),
            )
        )

    order: list[tuple[str, int]] = list(draft_keys or {})
    placed = set(order)
    for keys in column_keys:
        for key in keys or {}:
            if key not in placed:
                placed.add(key)
                order.append(key)

    shown: list[tuple[Sequence[Herb], dict[tuple[str, int], int]]] = []
    if draft and draft_keys is not None:
        shown.append((draft, draft_keys))
    shown.extend((c, k) for c, k in zip(columns, column_keys) if c is not None and k is not None)

    rows: list[tuple[list[int | None], bool]] = []
    for key in order:
        cells: list[int | None] = [None if draft_keys is None or key not in draft_keys else draft[draft_keys[key]].no]  # type: ignore[index]
        for column, keys in zip(columns, column_keys):
            position = None if keys is None else keys.get(key)
            cells.append(None if position is None else column[position].no)  # type: ignore[index]
        rows.append((cells, _all_same(key, shown)))
    return Aligned(marks=marks, counts=counts, rows=rows, same_rows=sum(1 for _, same in rows if same))


def _all_same(key: tuple[str, int], shown: Sequence[tuple[Sequence[Herb], dict[tuple[str, int], int]]]) -> bool:
    """보이는 칸이 둘 이상이고, 모든 칸에 그 약재가 있고, 돈이 모두 같은가."""
    if len(shown) < 2 or any(key not in keys for _, keys in shown):
        return False
    first = shown[0][0][shown[0][1][key]].don
    return all(don_mark(first, column[keys[key]].don) is None for column, keys in shown[1:])
