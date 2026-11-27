"""확장 창구 — 본체 밖 확장이 쓰는 **유일한** 모듈(ADR-004 결정 1-3·1-4).

확장은 이 모듈이 내보내는 이름만 쓴다. 본체의 다른 모듈(``db``·``patients``·``prescriptions``·
``userformula``·``app`` 등)을 확장이 직접 가져오지 않는다 — 런타임에 막을 수 없으므로 비공개
확장 저장소의 시험이 지킨다.

본체는 확장을 찾지 않는다. 확장 목록은 실행 진입점이 ``desktop.main(extensions=...)``으로 건넨다.
이 모듈은 이름도 기능도 없는 틀이다 — 확장 고유의 이름·문구는 여기에 없다.

확장과 본체 사이의 계약은 **보안 경계가 아니라 책임 경계다.** 확장은 본체 프로세스 안에서 돈다
(ADR-004 「위협 모형의 변화」). 아래 상한은 확장 코드가 지킬 약속이다.
"""
from __future__ import annotations

import asyncio
import dataclasses
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Annotated, Callable, Literal, Mapping, Sequence, Union

from pydantic import BaseModel, ConfigDict, Field as PField, model_validator

# 확장이 자기 자료의 찾기 열쇠를 본체와 같은 정규화로 만들도록 그대로 다시 내보낸다(결정 11-1).
from yakdong_rx.formulary import normalize_query

#: 창구의 호환 판. 하위 호환이 깨지는 변경에만 올린다. 이름·칸·서술 어휘를 더하는 것은 올리지 않는다.
API_VERSION = 1

#: 확장·단추 아이디 형식.
ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,30}$")

#: 화면 글자 상한(결정 1-4·3-5).
MAX_EXT_TITLE = 40
MAX_ACTION_LABEL = 12
MAX_TITLE = 80
MAX_TEXT = 2_000
MAX_FIELDS = 40
MAX_OPTIONS = 200
MAX_REF = 64
#: 표 칸(결정 14-3).
MAX_TABLE_COLUMNS = 6
MAX_TABLE_ROWS = 30
#: 고를 수 없는 줄의 사유 딱지(결정 14-4) — 딱지와 같은 길이.
MAX_BADGE = 20

Needs = Literal["none", "patient", "prescription"]
Intent = Literal["start", "next", "back", "change", "lookup", "confirm"]
ListState = Literal["ok", "connecting", "offline"]


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


# ── 목록 자리(결정 4-2·5-1) ─────────────────────────────────────────────────────


class Row(_Strict):
    """목록 자리의 줄 하나. 화면은 칸을 문자열로만 그린다. ``ref``는 확장이 정한 불투명 문자열이다."""

    ref: str = PField(min_length=1, max_length=MAX_REF)
    title: str = PField(max_length=MAX_TITLE)
    subtitle: str = PField(default="", max_length=MAX_TITLE)
    badges: tuple[Annotated[str, PField(max_length=MAX_BADGE)], ...] = PField(default=(), max_length=10)
    group: str = PField(default="", max_length=MAX_EXT_TITLE)
    #: 비지 않으면 화면이 그 줄을 누를 수 없게 그리고 이 글자를 사유 딱지로 붙인다. 뜻은 확장이 정한다(결정 14-4).
    disabled_reason: str = PField(default="", max_length=MAX_BADGE)


class Rows(_Strict):
    """``ListSlot.rows()``가 돌려주는 것. 상태가 ``ok``가 아니면 화면은 줄을 비운다."""

    state: ListState
    rows: tuple[Row, ...] = ()


@dataclass(frozen=True)
class Candidate:
    """``resolve``가 찾은 줄의 환자 후보. ``same_number_names``는 지금 명단에서 같은 차트번호를
    가진 줄들의 이름 집합이다(가족 번호 판정, 결정 5-2)."""

    chart_no: str
    name: str
    same_number_names: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Gone:
    """목록이 바뀌었거나 연결이 끊겨 그 줄이 없다."""


@dataclass(frozen=True)
class ListSlot:
    """목록 자리 서술. 앱 전체에 하나뿐이다. ``rows``·``resolve``는 아무것도 쓰지 않는다."""

    poll_seconds: int
    rows: Callable[[], Rows]
    resolve: Callable[[str], Union[Candidate, Gone]]


# ── 단추에 건네는 값(결정 2) ────────────────────────────────────────────────────


@dataclass(frozen=True)
class Patient:
    """등록부에서 다시 읽은 환자. 화면이 보낸 값이 아니다."""

    patient_id: int
    chart_no: str
    name: str


@dataclass(frozen=True)
class UnverifiedCandidate:
    """등록 전(채워 둔 상태)의 후보. 등록부를 지나지 않았다 — 신원 확정에 쓰지 않는다(결정 2-2)."""

    chart_no: str
    name: str
    unverified: bool = True


@dataclass(frozen=True)
class PrescriptionItem:
    herb_name: str
    processing: str
    don: str
    gram: str


@dataclass(frozen=True)
class Prescription:
    """저장된 처방 하나의 서버 저장값(결정 2-3). 숫자는 ``format_exact`` 문자열이다."""

    prescription_id: int
    formula_name: str
    source: str
    date: str
    packs: str
    volume: str
    doses: str
    gram_per_don: str
    items: tuple[PrescriptionItem, ...]
    cautions: tuple[str, ...]


@dataclass(frozen=True)
class Context:
    """단추를 누른 순간 본체가 확장에 건네는 값. 세션은 시작 때의 값을 고정해 쥔다."""

    patient: Patient | None = None
    candidate: UnverifiedCandidate | None = None
    _prescription: Callable[[], Prescription | None] = field(default=lambda: None, repr=False)

    def prescription(self) -> Prescription | None:
        """``needs="prescription"`` 단추의 그 처방을 서버 저장값으로 읽는다. 없으면 ``None``."""
        return self._prescription()


# ── 화면 서술(결정 4-3) ─────────────────────────────────────────────────────────


class Option(_Strict):
    value: str = PField(max_length=MAX_TEXT)
    label: str = PField(max_length=MAX_TITLE)


class TableColumn(_Strict):
    """표 칸의 열 하나(결정 14-3)."""

    name: str = PField(pattern=ID_PATTERN.pattern)
    label: str = PField(max_length=MAX_TITLE)
    readonly: bool = False


class TableRow(_Strict):
    """표 칸의 줄 하나. ``key``는 확장이 정한 불투명 문자열이고, ``cells``는 열 순서대로다."""

    key: str = PField(min_length=1, max_length=MAX_REF)
    cells: tuple[Annotated[str, PField(max_length=MAX_TEXT)], ...] = PField(max_length=MAX_TABLE_COLUMNS)
    removed: bool = False


class Field(_Strict):
    """폼의 칸 하나. 값은 전부 문자열이다 — 검증은 확장이 하고 화면은 하지 않는다.

    ``checkbox``는 켜짐 ``"true"``·꺼짐 ``""``이다. ``button``은 확인 한 번 뒤 ``change``(``field`` = 단추
    이름)를 보내고 값을 싣지 않는다. ``table``의 값은 ``inputs``가 아니라 ``Step.tables``로 온다(결정 14-2·14-3).
    """

    name: str = PField(pattern=ID_PATTERN.pattern)
    kind: Literal["text", "textarea", "date", "select", "radio", "checkbox", "readonly", "button", "table"]
    label: str = PField(max_length=MAX_TITLE)
    value: str = PField(default="", max_length=MAX_TEXT)
    options: tuple[Option, ...] = PField(default=(), max_length=MAX_OPTIONS)
    #: ``select`` 칸에서 참이면 칠 때마다 ``lookup``으로 후보를 받는다.
    lookup: bool = False
    #: 값이 바뀌면 ``change``를 보낸다.
    live: bool = False
    help: str = PField(default="", max_length=MAX_TEXT)
    error: str = PField(default="", max_length=MAX_TEXT)
    width: Literal["full", "half"] = "full"
    #: ``date`` 칸 옆에 「오늘」 단추. 오늘 값은 본체 서버가 단계 응답에 싣는다(결정 14-1).
    today: bool = False
    #: ``button`` 칸의 확인 문구. 비면 본체 기본 문구(결정 14-2).
    confirm_text: str = PField(default="", max_length=MAX_TEXT)
    #: ``table`` 칸의 열·줄(결정 14-3).
    columns: tuple[TableColumn, ...] = PField(default=(), max_length=MAX_TABLE_COLUMNS)
    rows: tuple[TableRow, ...] = PField(default=(), max_length=MAX_TABLE_ROWS)

    @model_validator(mode="after")
    def _table_shape(self) -> "Field":
        if self.kind == "table":
            if not self.columns:
                raise ValueError("표 칸에는 열이 하나 이상 있어야 합니다")
            if len({column.name for column in self.columns}) != len(self.columns):
                raise ValueError("표 열 이름이 겹칩니다")
            if len({row.key for row in self.rows}) != len(self.rows):
                raise ValueError("표 줄 열쇠가 겹칩니다")
            for row in self.rows:
                if len(row.cells) != len(self.columns):
                    raise ValueError("표 줄의 칸 수가 열 수와 다릅니다")
        return self


class Buttons(_Strict):
    """단추 글자. 빈 글자면 화면 기본값(「다음」·「이전」·「그만두기」)을 쓴다. ``back``이 거짓이면 이전 단추가 없다."""

    next: str = PField(default="", max_length=MAX_ACTION_LABEL)
    back: bool = False
    back_label: str = PField(default="", max_length=MAX_ACTION_LABEL)
    cancel: str = PField(default="", max_length=MAX_ACTION_LABEL)


class Form(_Strict):
    kind: Literal["form"] = "form"
    title: str = PField(max_length=MAX_TITLE)
    intro: str = PField(default="", max_length=MAX_TEXT)
    blocking: tuple[Annotated[str, PField(max_length=MAX_TEXT)], ...] = PField(default=(), max_length=MAX_FIELDS)
    fields: tuple[Field, ...] = PField(default=(), max_length=MAX_FIELDS)
    buttons: Buttons = Buttons()


class Pair(_Strict):
    name: str = PField(max_length=MAX_TITLE)
    value: str = PField(max_length=MAX_TEXT)


class Confirm(_Strict):
    """확인 단계. 쓰기 없이 보이기만 한다. 그 다음 ``confirm`` 의도에서만 바깥 쓰기를 한다."""

    kind: Literal["confirm"] = "confirm"
    title: str = PField(max_length=MAX_TITLE)
    summary: tuple[Pair, ...] = PField(default=(), max_length=MAX_FIELDS)
    warning: str = PField(default="", max_length=MAX_TEXT)
    confirm_label: str = PField(min_length=1, max_length=MAX_ACTION_LABEL)


class Result(_Strict):
    kind: Literal["result"] = "result"
    title: str = PField(default="", max_length=MAX_TITLE)
    tone: Literal["ok", "blocked", "unknown", "error"]
    message: str = PField(default="", max_length=MAX_TEXT)
    locked: bool = False


Screen = Annotated[Union[Form, Confirm, Result], PField(discriminator="kind")]


@dataclass(frozen=True)
class TableValue:
    """화면이 돌려준 표 줄 하나. ``cells``는 열 이름 → 문자열이다(결정 14-3).

    본체는 직전 폼의 표·열과 맞춰 거르지 않는다 — ``inputs``와 같이 확장이 다시 검증한다.
    """

    key: str
    cells: Mapping[str, str]
    removed: bool = False


@dataclass
class Step:
    """단계 요청 하나. ``state``는 그 세션 동안 확장이 쓰는 자기 상태 그릇이다(본체는 읽지 않는다).

    ``confirm`` 밖의 다섯 의도는 쓰기 없음이 계약이다(결정 4-3).
    """

    intent: Intent
    inputs: Mapping[str, str]
    context: Context
    state: dict
    field: str | None = None
    query: str | None = None
    #: 표 칸 이름 → 줄 값. 표가 없는 폼이면 빈 사전이다(결정 14-3).
    tables: Mapping[str, tuple[TableValue, ...]] = dataclasses.field(default_factory=dict)


@dataclass(frozen=True)
class Action:
    """커스텀 단추 서술."""

    id: str
    label: str
    needs: Needs
    step: Callable[[Step], Union[Form, Confirm, Result]]


# ── 서식 출처 자리(결정 11) ─────────────────────────────────────────────────────

#: 서식 출처 글자 상한(결정 11-1).
MAX_SOURCE_LABEL = 12
MAX_SOURCE_TEXT = 80
MAX_SOURCE_HERBS = 30


class FormulaSourceNotReady(Exception):
    """확장이 아직 자기 자료를 다 읽지 못했다. ``search``·``get``이 던진다. 본체는 로그에 남기지 않는다."""


@dataclass(frozen=True)
class SourceHit:
    """서식 찾기 결과 줄 하나. ``ref``는 확장이 정한 불투명 문자열이다(결정 11-3).

    만들 때 검증하지 않는다 — 글자 수·타입은 본체가 받은 뒤에 보고, 어긋난 줄만 뺀다(결정 11-4).
    """

    ref: str
    name: str
    source: str = ""
    #: 줄의 짧은 표시. 비면 ``FormulaSource.label``.
    badge: str = ""


@dataclass(frozen=True)
class SourceHerb:
    herb_name: str
    processing: str = ""
    don: str = ""


@dataclass(frozen=True)
class SourceFormula:
    """얹을 서식. 첩수·용량·포수·환산·복용주의 칸이 없다 — 얹기는 그 칸을 건드리지 않는다(결정 11-1)."""

    name: str
    source: str = ""
    items: Sequence[SourceHerb] = ()
    #: 메모에 덧붙일 글.
    memo_note: str = ""


@dataclass(frozen=True)
class FormulaSource:
    """서식 출처 자리 서술. 앱 전체에 하나뿐이다. ``search``·``get``은 아무것도 쓰지 않고,
    파일·망 입출력을 하지 않는다 — 자료는 상주 작업이 미리 읽어 쥔다(결정 11-2).

    ``search(질의어, 상한)``의 질의어는 본체가 :func:`normalize_query`로 정규화한 것이다.
    """

    label: str
    search: Callable[[str, int], Sequence[SourceHit]]
    get: Callable[[str], SourceFormula | None]


# ── 발행 위치 자리(결정 12) ─────────────────────────────────────────────────────

#: ``PlaceRefused.message`` 글자 상한(결정 12-1).
MAX_PLACE_MESSAGE = 80


@dataclass(frozen=True)
class PlaceRequest:
    """발행할 처방 행에 **저장된** 차트번호(본체 정본)·이름·처방일. 등록부를 다시 읽은 값이 아니다(결정 12-1).

    ``existing_folders()``는 저장 폴더 바로 아래의 폴더 이름만 준다(파일·점 이름 제외, NFC, 이름순).
    읽지 못하면 빈 목록이 아니라 예외를 올린다 — 확장은 그 예외를 그대로 올리면 된다(결정 12-3).
    """

    chart_no: str
    name: str
    pres_date: date
    existing_folders: Callable[[], tuple[str, ...]]


@dataclass(frozen=True)
class Placement:
    """놓을 자리. ``folder``는 저장 폴더 바로 아래 하위 폴더 이름 **하나**, ``stem``은 확장자 없는 파일 이름.

    겹침 번호의 모양(``{stem}.xlsx`` 다음 ``{stem}-{k}.xlsx``)은 본체가 쥐고, 확장은
    ``1 ≤ suffix_from ≤ suffix_max ≤ 999`` 안에서 시작·끝만 고른다(결정 12-2). 이름은 본체가
    검사해 고치지 않고 거절한다(결정 12-5).
    """

    folder: str
    stem: str
    suffix_from: int = 2
    suffix_max: int = 99


@dataclass(frozen=True)
class PlaceRefused:
    """확장이 자리를 정하지 못했다. ``message``는 사람에게 보일 문장이며 환자 이름·번호를 싣지 않는다."""

    message: str


@dataclass(frozen=True)
class PublishPlace:
    """발행 위치 자리 서술. 앱 전체에 하나뿐이다. 확장이 정하는 것은 이름뿐이고, 검사·폴더 만들기·
    놓기·장부는 본체가 한다. 위치를 정하지 못하면 본체는 발행하지 않는다(결정 12-6)."""

    place: Callable[[PlaceRequest], Union[Placement, PlaceRefused]]


@dataclass(frozen=True)
class Extension:
    """확장 하나의 서술. ``run``은 ``async def run(stop: asyncio.Event)`` — 본체 ``lifespan``이 띄운다."""

    id: str
    title: str
    api_version: int
    list_slot: ListSlot | None = None
    actions: Sequence[Action] = ()
    run: Callable[[asyncio.Event], object] | None = None
    formula_source: FormulaSource | None = None
    place: PublishPlace | None = None


# ── 내 서식(결정 6) ─────────────────────────────────────────────────────────────


class FormulaRefused(Exception):
    """DB를 열 수 없거나 판이 맞지 않는다. 메시지는 사람에게 보일 문장이다."""


@dataclass(frozen=True)
class FormulaBrief:
    id: int
    name: str
    source: str


@dataclass(frozen=True)
class FormulaPage:
    items: tuple[FormulaBrief, ...]
    total: int


@dataclass(frozen=True)
class FormulaHerb:
    herb_name: str
    processing: str
    don: str


@dataclass(frozen=True)
class FormulaFull:
    """서식 전문. ``fingerprint``를 ``save(replace=(id, fingerprint))``에 실어 그 판만 덮는다."""

    id: int
    name: str
    source: str
    packs: str
    volume: str
    doses: str
    gram_per_don: str
    items: tuple[FormulaHerb, ...]
    cautions: tuple[str, ...]
    fingerprint: str
    #: 참이면 얹을 때 복용주의를 건드리지 않는 서식이다 — 그때 ``cautions``는 ``()``(ADR-007 6-5).
    cautions_kept: bool = False


@dataclass(frozen=True)
class FormulaSaved:
    id: int
    name: str
    replaced: bool
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class FormulaBlocked:
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class FormulaNameTaken:
    """같은 이름이 있다 — 아무것도 바꾸지 않았다. 덮으려면 이 전문의 번호·지문을 싣고 다시 보낸다."""

    existing: FormulaFull


_DRAFT_KEYS = frozenset({"name", "source", "packs", "volume", "doses", "gram_per_don", "items", "cautions"})
_HERB_KEYS = frozenset({"herb_name", "processing", "don", "gram"})
_MAX_HERBS = 30
GRAM_DROPPED = "그램은 받지 않고 돈으로 다시 계산했습니다."


class _Formulas:
    """창구의 내 서식 함수 넷 — 목록·찾기·읽기·넣기. 그 밖(발행·삭제·환자·처방)은 열지 않는다.

    호출마다 ``db.connect(create=False)``로 짧게 열고 닫는다. DB가 없으면 만들지 않고, 스키마 판이
    이 판과 다르면 거절한다 — 이관은 본체 창만 한다(결정 6-3).
    """

    @staticmethod
    def _open():
        from contextlib import contextmanager

        from yakdong_rx import db

        @contextmanager
        def opened():
            import sqlite3

            try:
                manager = db.connect(create=False)
                conn = manager.__enter__()
            except sqlite3.OperationalError:
                raise FormulaRefused("앱을 한 번 켜 주세요.") from None
            try:
                version = int(conn.execute("PRAGMA user_version").fetchone()[0])
                if version > db.SCHEMA_VERSION:
                    raise FormulaRefused("AI 비서를 다시 켜 주세요.")
                if version < db.SCHEMA_VERSION:
                    raise FormulaRefused("앱을 한 번 켜 주세요.")
                yield conn
            finally:
                manager.__exit__(None, None, None)

        return opened()

    @staticmethod
    def _brief(s) -> FormulaBrief:
        return FormulaBrief(id=s.id, name=s.formula_name, source=s.formula_source or "")

    def list(self, offset: int = 0, limit: int = 50) -> FormulaPage:
        from yakdong_rx import userformula

        offset = max(0, int(offset))
        limit = max(1, min(50, int(limit)))
        with self._open() as conn:
            rows, total = userformula.list_all(conn, offset, limit)
        return FormulaPage(items=tuple(self._brief(s) for s in rows), total=total)

    def search(self, query: str, limit: int = 20) -> tuple[FormulaBrief, ...]:
        from yakdong_rx import userformula

        limit = max(1, min(20, int(limit)))
        with self._open() as conn:
            return tuple(self._brief(s) for s in userformula.search(conn, query, limit))

    @staticmethod
    def _full(conn, formula_id: int) -> FormulaFull | None:
        from yakdong_rx import userformula

        applied = userformula.applied(conn, formula_id)
        print_ = userformula.fingerprint(conn, formula_id)
        if applied is None or print_ is None:
            return None
        return FormulaFull(
            id=formula_id,
            name=applied.formula_name,
            source=applied.formula_source or "",
            packs=applied.chub_count or "",
            volume=applied.dose_cc or "",
            doses=applied.po_count or "",
            gram_per_don=applied.don_to_gram or "",
            items=tuple(FormulaHerb(i.herb_name, i.processing, i.don or "") for i in applied.items),
            cautions=tuple(applied.caution_tags or ()),
            fingerprint=print_,
            cautions_kept=applied.caution_tags is None,
        )

    def get(self, formula_id: int) -> FormulaFull | None:
        with self._open() as conn:
            return self._full(conn, int(formula_id))

    @staticmethod
    def _text(value: object, where: str) -> str:
        """문자열은 그대로, JSON 숫자는 ``str()``. 불리언·NaN·무한은 거절한다(결정 6-5)."""
        import math

        if isinstance(value, str):
            return value
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{where} 칸의 값이 글자도 숫자도 아닙니다.")
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f"{where} 칸의 숫자를 읽을 수 없습니다.")
        return str(value)

    def _draft(self, draft: Mapping[str, object]) -> tuple[object, list[str]]:
        from yakdong_rx import userformula
        from yakdong_rx.prescriptions import DraftItem

        unknown = sorted(set(draft) - _DRAFT_KEYS)
        if unknown:
            raise ValueError("모르는 칸이 있습니다: " + ", ".join(unknown))
        herbs = draft.get("items", ())
        if not isinstance(herbs, (list, tuple)):
            raise ValueError("약재 줄은 목록이어야 합니다.")
        if len(herbs) > _MAX_HERBS:
            raise ValueError(f"약재는 {_MAX_HERBS}줄까지 넣을 수 있습니다.")
        notes: list[str] = []
        items = []
        for row_no, herb in enumerate(herbs, start=1):
            if not isinstance(herb, Mapping):
                raise ValueError(f"{row_no}번째 약재 줄의 모양이 아닙니다.")
            unknown = sorted(set(herb) - _HERB_KEYS)
            if unknown:
                raise ValueError(f"{row_no}번째 약재 줄에 모르는 칸이 있습니다: " + ", ".join(unknown))
            if "gram" in herb and GRAM_DROPPED not in notes:
                notes.append(GRAM_DROPPED)
            items.append(
                DraftItem(
                    herb_name=self._text(herb.get("herb_name", ""), "약재"),
                    processing=self._text(herb.get("processing", ""), "포제"),
                    don=self._text(herb.get("don", ""), "돈"),
                )
            )
        cautions = draft.get("cautions", ())
        if not isinstance(cautions, (list, tuple)) or not all(isinstance(c, str) for c in cautions):
            raise ValueError("복용주의는 글자 목록이어야 합니다.")
        return (
            userformula.Draft(
                formula_name=self._text(draft.get("name", ""), "처방명"),
                formula_source=self._text(draft.get("source", ""), "출전"),
                chub_count=self._text(draft.get("packs", ""), "첩수"),
                dose_cc=self._text(draft.get("volume", ""), "용량"),
                po_count=self._text(draft.get("doses", ""), "포수"),
                don_to_gram=self._text(draft.get("gram_per_don", ""), "환산"),
                items=tuple(items),
                caution_tags=tuple(cautions),
            ),
            notes,
        )

    def save(
        self, draft: Mapping[str, object], replace: tuple[int, str] | None = None
    ) -> Union[FormulaSaved, FormulaBlocked, FormulaNameTaken]:
        """내 서식을 넣는다. 그램은 받지 않는다 — 본체가 돈과 환산으로 계산한다.

        같은 이름이면 ``replace`` 없이는 바꾸지 않고 :class:`FormulaNameTaken`. 맹목 덮어쓰기는 없다.
        """
        import logging

        from yakdong_rx import settings, textnorm, userformula

        try:
            parsed, notes = self._draft(draft)
        except ValueError as exc:
            return FormulaBlocked(reasons=(str(exc),))
        expect = None
        if replace is not None:
            formula_id, print_ = replace
            if not isinstance(formula_id, int) or not isinstance(print_, str):
                return FormulaBlocked(reasons=("덮을 서식의 번호·지문 모양이 아닙니다.",))
            expect = (formula_id, print_)
        with self._open() as conn:
            try:
                saved = userformula.save(
                    conn, parsed, settings=settings.load_snapshot(conn), overwrite=False, expect=expect
                )
            except userformula.Blocked as exc:
                return FormulaBlocked(reasons=tuple(exc.reasons))
            except userformula.NameTaken:
                row = conn.execute(
                    "SELECT id FROM user_formula WHERE formula_name = ?",
                    (textnorm.clean(parsed.formula_name),),
                ).fetchone()
                full = self._full(conn, row["id"]) if row is not None else None
                if full is None:
                    return FormulaBlocked(reasons=("서식이 그 사이 바뀌었습니다 — 다시 보내 주세요.",))
                return FormulaNameTaken(existing=full)
        if saved.replaced:
            logging.getLogger(__name__).info("내 서식 덮어쓰기 (id=%s)", saved.id)
        return FormulaSaved(id=saved.id, name=saved.formula_name, replaced=saved.replaced, notes=tuple(notes))


#: 창구의 내 서식 함수 넷(``formulas.list``·``search``·``get``·``save``).
formulas = _Formulas()


# ── 자리·열기 ───────────────────────────────────────────────────────────────────


def data_dir(ext_id: str) -> Path:
    """확장 자기 자료 자리 ``APP_DIR/extensions/<id>/``. 부를 때만 만든다."""
    from yakdong_rx import config

    if not ID_PATTERN.fullmatch(ext_id):
        raise ValueError("확장 아이디 형식이 아닙니다")
    path = config.APP_DIR / "extensions" / ext_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def open_path(path: Path) -> None:
    """확장이 만든 파일을 연다. 운영체제 명령은 ``opener`` 하나뿐이다(결정 2-7)."""
    from yakdong_rx import opener

    opener.open_path(path)


__all__ = [
    "API_VERSION",
    "Action",
    "Buttons",
    "Candidate",
    "Confirm",
    "Context",
    "Extension",
    "Field",
    "Form",
    "FormulaBlocked",
    "FormulaBrief",
    "FormulaFull",
    "FormulaHerb",
    "FormulaNameTaken",
    "FormulaPage",
    "FormulaRefused",
    "FormulaSaved",
    "FormulaSource",
    "FormulaSourceNotReady",
    "GRAM_DROPPED",
    "Gone",
    "ListSlot",
    "Option",
    "Pair",
    "Patient",
    "PlaceRefused",
    "PlaceRequest",
    "Placement",
    "Prescription",
    "PrescriptionItem",
    "PublishPlace",
    "Result",
    "Row",
    "Rows",
    "Screen",
    "SourceFormula",
    "SourceHerb",
    "SourceHit",
    "Step",
    "TableColumn",
    "TableRow",
    "TableValue",
    "UnverifiedCandidate",
    "data_dir",
    "formulas",
    "normalize_query",
    "open_path",
]
