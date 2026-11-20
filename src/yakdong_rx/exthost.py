"""확장 받기 — 등록 검증·상태·상주 작업 수명·확장 전용 일꾼(ADR-004 결정 1-5~1-8·3-4-1).

본체는 확장을 찾지 않는다. ``create_app(extensions=...)``이 받은 목록만 여기서 검증해 쥔다.
확장 하나의 등록 실패가 본체 기동을 막지 않는다 — 어긋난 확장(또는 그 부분)만 빼고 상태로 남긴다.

확장 호출은 **확장마다 따로 둔 일꾼 넷**에서만 돈다. 본체 라우트의 공용 스레드 풀에 확장 호출이
들어가지 않으므로, 매달린 확장이 처방 저장·미리보기·발행을 멈추지 못한다. 일꾼은 데몬 스레드라
매달린 호출이 종료 백업·프로세스 종료를 붙잡지 않는다.
"""
from __future__ import annotations

import asyncio
import logging
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Sequence

from pydantic import BaseModel

from yakdong_rx import extension as ext
from yakdong_rx import numfmt, patients, textnorm

logger = logging.getLogger(__name__)

#: 앱 전체의 커스텀 단추 칸 수(사양서 4절).
MAX_ACTIONS = 3

#: 확장마다 동시에 도는 호출 수(결정 3-4-1).
WORKERS = 4

#: 종료 때 상주 작업을 기다리는 상한(초, 결정 1-8).
STOP_WAIT_SECONDS = 3.0

State = Literal["ok", "partial", "rejected", "version", "stopped"]

MESSAGES: dict[str, str] = {
    "ok": "정상",
    "rejected": "등록되지 않음",
    "version": "판이 맞지 않음",
    "stopped": "멈춤 — 앱을 다시 시작하세요",
}


class Busy(Exception):
    """그 확장의 일꾼이 모두 일하는 중이다 — 기다리지 않고 돌려보낸다."""


class _Pool:
    """확장 하나의 일꾼. 일꾼 수만큼만 동시에 돌고, 다 차면 :class:`Busy`."""

    def __init__(self, name: str, size: int = WORKERS) -> None:
        self._name = name
        self._slots = threading.BoundedSemaphore(size)

    def submit(self, fn: Callable[..., Any], *args: Any) -> asyncio.Future:
        if not self._slots.acquire(blocking=False):
            raise Busy
        loop = asyncio.get_running_loop()
        future: asyncio.Future = loop.create_future()
        # 결과를 아무도 기다리지 않게 된 미래(상한을 넘긴 호출)의 예외를 거둬 경고를 막는다.
        future.add_done_callback(lambda f: f.cancelled() or f.exception())

        def settle(ok: bool, value: Any) -> None:
            if future.done():
                return
            if ok:
                future.set_result(value)
            else:
                future.set_exception(value)

        def work() -> None:
            try:
                value, ok = fn(*args), True
            except BaseException as exc:  # noqa: BLE001 - 확장 예외는 무엇이든 본체가 받는다
                value, ok = exc, False
            finally:
                self._slots.release()
            try:
                loop.call_soon_threadsafe(settle, ok, value)
            except RuntimeError:
                pass  # 이벤트 고리가 이미 닫혔다(앱 종료 뒤 늦게 끝난 호출)

        threading.Thread(target=work, name=f"ext-{self._name}", daemon=True).start()
        return future


@dataclass
class Registered:
    """등록된 확장 하나."""

    extension: ext.Extension
    pool: _Pool
    list_slot: ext.ListSlot | None
    actions: dict[str, ext.Action]
    state: State = "ok"
    notes: list[str] = field(default_factory=list)
    formula_source: ext.FormulaSource | None = None
    place: ext.PublishPlace | None = None


@dataclass(frozen=True)
class Status:
    ext_id: str
    title: str
    state: State
    message: str


#: 지목 기록·단계 세션을 쓰지 않고 두는 상한(초, 결정 4-3·5-2-1).
IDLE_TTL = 12 * 3600


@dataclass
class Pick:
    """지목 기록 하나 — ``new`` 응답 때 남긴 (정본 차트번호, 대기실 시스템이 준 이름, 확장)."""

    chart_no: str
    name: str
    ext_id: str
    touched: float


class PickBook:
    """지목 기록. 메모리에만 있고 앱을 다시 켜면 사라진다. 화면은 ``pick_id``만 쥔다(결정 5-2-1)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._lock = threading.Lock()
        self._picks: dict[str, Pick] = {}
        self._clock = clock

    def _sweep(self, now: float) -> None:
        for key in [k for k, p in self._picks.items() if now - p.touched > IDLE_TTL]:
            del self._picks[key]

    def record(self, chart_no: str, name: str, ext_id: str) -> str:
        pick_id = secrets.token_urlsafe(18)
        with self._lock:
            now = self._clock()
            self._sweep(now)
            self._picks[pick_id] = Pick(chart_no, name, ext_id, now)
        return pick_id

    def get(self, pick_id: str) -> Pick | None:
        with self._lock:
            now = self._clock()
            self._sweep(now)
            pick = self._picks.get(pick_id)
            if pick is not None:
                pick.touched = now
            return pick

    def forget_chart(self, chart_no: str) -> None:
        """그 번호가 등록됐다 — 그 번호의 지목 기록을 모두 지운다."""
        with self._lock:
            for key in [k for k, p in self._picks.items() if p.chart_no == chart_no]:
                del self._picks[key]


PickStatus = Literal["invalid", "ambiguous", "found", "mismatch", "pending_cleanup", "new"]


@dataclass(frozen=True)
class Judged:
    """지목 판정(결정 5-2). ``chart_no``는 정본, ``patient``는 등록부 행(있을 때)."""

    status: PickStatus
    chart_no: str = ""
    name: str = ""
    patient: patients.Patient | None = None


def judge_pick(conn: sqlite3.Connection, candidate: ext.Candidate) -> Judged:
    """확장이 찾은 후보를 등록부와 대조한다. 아무것도 쓰지 않는다.

    차트번호는 ``textnorm.chart_no`` 하나로 정본을 만들고, 이름은 모두 ``textnorm.clean``을 지난 뒤
    센다 — 공백·분해형 한글 차이만으로 한 사람이 두 이름으로 세어지지 않게. 가족 번호 판정은
    "같은 번호 줄이 둘 이상"이 아니라 "같은 번호 줄의 이름이 둘 이상"이다.
    """
    key = textnorm.chart_no(candidate.chart_no)
    name = textnorm.clean(candidate.name)
    if not key:
        return Judged("invalid")
    names = {textnorm.clean(n) for n in candidate.same_number_names} | {name}
    names.discard("")
    registered = patients.lookup_by_chart_no(conn, key).patient
    if len(names) > 1:
        return Judged("ambiguous", key, name, registered)
    if registered is not None:
        same = textnorm.clean(registered.name) == name
        return Judged("found" if same else "mismatch", key, name, registered)
    if patients.has_pending_conflict(conn, key):
        return Judged("pending_cleanup", key, name)
    return Judged("new", key, name)


def read_prescription(
    conn: sqlite3.Connection, prescription_id: int, patient_id: int
) -> ext.Prescription | None:
    """``needs="prescription"`` 단추에 건네는 저장값. 그 환자의 지우지 않은 처방만(결정 2-3)."""
    row = conn.execute(
        "SELECT id, formula_name, formula_source, date, chub_count, dose_cc, po_count, don_to_gram, "
        "caution_tags FROM prescription WHERE id = ? AND patient_id = ? AND deleted_at IS NULL",
        (prescription_id, patient_id),
    ).fetchone()
    if row is None:
        return None
    items = conn.execute(
        "SELECT herb_name, processing, don, gram FROM prescription_item "
        "WHERE prescription_id = ? ORDER BY item_no, id",
        (prescription_id,),
    ).fetchall()

    def exact(value: Any) -> str:
        return "" if value is None else numfmt.format_exact(value)

    return ext.Prescription(
        prescription_id=row["id"],
        formula_name=row["formula_name"] or "",
        source=row["formula_source"] or "",
        date=row["date"] or "",
        packs=exact(row["chub_count"]),
        volume=exact(row["dose_cc"]),
        doses=exact(row["po_count"]),
        gram_per_don=exact(row["don_to_gram"]),
        items=tuple(
            ext.PrescriptionItem(
                herb_name=item["herb_name"],
                processing=item["processing"] or "",
                don=exact(item["don"]),
                gram=exact(item["gram"]),
            )
            for item in items
        ),
        cautions=tuple(k.strip() for k in (row["caution_tags"] or "").split(",") if k.strip()),
    )


#: 확장마다 쥐는 단계 세션 수(결정 4-3).
MAX_SESSIONS = 20


@dataclass
class Session:
    """단계 세션 하나. 시작 때의 ``Context``를 고정해 쥔다 — 도중에 환자가 바뀌지 않는다."""

    ext_id: str
    action_id: str
    context: ext.Context
    #: 판정 불가 기록의 열쇠(확장, 단추, 환자). 환자가 없는 단추면 ``None``.
    key: tuple[str, str, str] | None
    subject: tuple[str, str] | None
    state: dict = field(default_factory=dict)
    last_kind: str = ""
    touched: float = 0.0
    #: 이 세션의 마지막 확장 호출. 끝나기 전에는 다음 호출을 내지 않는다 — 같은 ``state``에 두 호출이
    #: 겹치지 않게(상한을 넘긴 호출도 일꾼에서 끝까지 돈다).
    inflight: asyncio.Future | None = None


Prior = Literal["running", "unknown"]


class SessionBook:
    """단계 세션과 판정 불가 기록. 메모리에만 있다 — 앱을 다시 켜면 사라진다(결정 4-3·4-3-1)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, Session] = {}
        self._prior: dict[tuple[str, str, str], Prior] = {}
        self._clock = clock

    def _sweep(self, now: float) -> None:
        for key in [k for k, s in self._sessions.items() if now - s.touched > IDLE_TTL]:
            del self._sessions[key]

    def open(self, session: Session) -> str:
        """새 세션을 연다. 그 확장의 세션이 넘치면 가장 오래 쓰지 않은 것을 지운다."""
        session_id = secrets.token_urlsafe(18)
        with self._lock:
            now = self._clock()
            self._sweep(now)
            session.touched = now
            mine = sorted(
                ((k, s) for k, s in self._sessions.items() if s.ext_id == session.ext_id),
                key=lambda pair: pair[1].touched,
            )
            for key, _old in mine[: max(0, len(mine) - MAX_SESSIONS + 1)]:
                del self._sessions[key]
            self._sessions[session_id] = session
        return session_id

    def get(self, session_id: str, ext_id: str, action_id: str) -> Session | None:
        with self._lock:
            now = self._clock()
            self._sweep(now)
            session = self._sessions.get(session_id)
            if session is None or session.ext_id != ext_id or session.action_id != action_id:
                return None
            session.touched = now
            return session

    def take(self, session_id: str) -> Session | None:
        """세션을 지우고 돌려준다 — ``confirm``은 확장을 부르기 **전에** 이것으로 1회용을 보장한다."""
        with self._lock:
            return self._sessions.pop(session_id, None)

    def put_back(self, session_id: str, session: Session) -> None:
        with self._lock:
            self._sessions[session_id] = session

    def drop(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)

    def prior(self, key: tuple[str, str, str] | None) -> Prior | None:
        if key is None:
            return None
        with self._lock:
            return self._prior.get(key)

    def mark(self, key: tuple[str, str, str] | None, value: Prior | None) -> None:
        if key is None:
            return
        with self._lock:
            if value is None:
                self._prior.pop(key, None)
            else:
                self._prior[key] = value

    def confirming(self) -> bool:
        """확인이 진행 중인 기록이 하나라도 있는가 — 창 닫기 확인에 쓴다."""
        with self._lock:
            return any(v == "running" for v in self._prior.values())


def revalidate(model: Any, value: Any) -> Any:
    """확장이 돌려준 모델을 엄격 모델로 다시 만든다. 모델이 아니거나 지나지 못하면 예외."""
    if not isinstance(value, BaseModel):
        raise TypeError("확장 응답이 서술 모델이 아니다")
    from pydantic import TypeAdapter

    return TypeAdapter(model).validate_json(value.model_dump_json())


class Registry:
    """``create_app``이 받은 확장을 검증해 쥔다. 앱마다 하나(``app.state.ext``)."""

    def __init__(self, extensions: Sequence[Any] = ()) -> None:
        self._registered: dict[str, Registered] = {}
        self._status: list[Status] = []
        self._rejected: list[Status] = []
        self._list_owner: str | None = None
        self._source_owner: str | None = None
        self._place_owner: str | None = None
        self._tasks: dict[str, asyncio.Task] = {}
        self._stop: asyncio.Event | None = None
        self.picks = PickBook()
        self.sessions = SessionBook()
        action_count = 0
        for item in extensions:
            try:
                action_count += self._register(item, action_count)
            except Exception as exc:  # noqa: BLE001 - 등록 실패가 기동을 막지 않는다(결정 1-6)
                logger.warning("확장 등록 실패 (kind=%s)", type(exc).__name__)
                self._registered.pop(str(getattr(item, "id", "")), None)
                self._reject(item, "rejected", "확장 서술을 읽지 못했습니다")

    # ── 등록 검증(결정 1-5·1-6) ───────────────────────────────────────────────

    def _reject(self, item: Any, state: State, reason: str = "") -> int:
        ext_id = str(getattr(item, "id", ""))[: ext.MAX_EXT_TITLE]
        title = str(getattr(item, "title", ""))[: ext.MAX_EXT_TITLE]
        message = MESSAGES[state] + (f" — {reason}" if reason else "")
        self._rejected.append(Status(ext_id, title, state, message))
        return 0

    def _register(self, item: Any, action_count: int) -> int:
        if not isinstance(item, ext.Extension):
            return self._reject(item, "rejected", "확장 서술이 아닙니다")
        if not isinstance(item.id, str) or not ext.ID_PATTERN.fullmatch(item.id):
            return self._reject(item, "rejected", "아이디 형식이 아닙니다")
        if item.id in self._registered:
            return self._reject(item, "rejected", "아이디가 겹칩니다")
        if not isinstance(item.title, str) or not 0 < len(item.title) <= ext.MAX_EXT_TITLE:
            return self._reject(item, "rejected", "이름 글자 수가 맞지 않습니다")
        if item.api_version != ext.API_VERSION:
            return self._reject(item, "version")
        if item.run is not None and not asyncio.iscoroutinefunction(item.run):
            return self._reject(item, "rejected", "상주 작업이 비동기 함수가 아닙니다")

        notes: list[str] = []
        list_slot = self._checked_list_slot(item, notes)
        actions: dict[str, ext.Action] = {}
        for action in item.actions:
            reason = self._action_problem(action, actions)
            if reason is None and action_count + len(actions) >= MAX_ACTIONS:
                reason = "단추 칸이 모자랍니다"
            if reason is not None:
                notes.append(f"단추 {getattr(action, 'id', '?')}: {reason}")
                continue
            actions[action.id] = action
        formula_source = self._checked_formula_source(item, notes)
        place = self._checked_place(item, notes)
        if list_slot is not None:
            self._list_owner = item.id
        if formula_source is not None:
            self._source_owner = item.id
        if place is not None:
            self._place_owner = item.id
        self._registered[item.id] = Registered(
            extension=item,
            pool=_Pool(item.id),
            list_slot=list_slot,
            actions=actions,
            state="partial" if notes else "ok",
            notes=notes,
            formula_source=formula_source,
            place=place,
        )
        return len(actions)

    def _checked_place(self, item: ext.Extension, notes: list[str]) -> ext.PublishPlace | None:
        place = item.place
        if place is None:
            return None
        if not isinstance(place, ext.PublishPlace) or not callable(place.place):
            notes.append("발행 위치 서술이 아닙니다")
            return None
        if self._place_owner is not None:
            notes.append("발행 위치는 앱 전체에 하나뿐입니다")
            return None
        return place

    def _checked_formula_source(self, item: ext.Extension, notes: list[str]) -> ext.FormulaSource | None:
        source = item.formula_source
        if source is None:
            return None
        if not isinstance(source, ext.FormulaSource) or not callable(source.search) or not callable(source.get):
            notes.append("서식 출처 서술이 아닙니다")
            return None
        if not isinstance(source.label, str) or not 0 < len(source.label) <= ext.MAX_SOURCE_LABEL:
            notes.append("서식 출처 이름 글자 수가 맞지 않습니다")
            return None
        if self._source_owner is not None:
            notes.append("서식 출처는 앱 전체에 하나뿐입니다")
            return None
        return source

    def _checked_list_slot(self, item: ext.Extension, notes: list[str]) -> ext.ListSlot | None:
        slot = item.list_slot
        if slot is None:
            return None
        if not isinstance(slot, ext.ListSlot) or not callable(slot.rows) or not callable(slot.resolve):
            notes.append("목록 자리 서술이 아닙니다")
            return None
        if not isinstance(slot.poll_seconds, int) or not 1 <= slot.poll_seconds <= 10:
            notes.append("목록 조회 간격이 1~10초가 아닙니다")
            return None
        if self._list_owner is not None:
            notes.append("목록 자리는 앱 전체에 하나뿐입니다")
            return None
        return slot

    @staticmethod
    def _action_problem(action: Any, taken: dict[str, ext.Action]) -> str | None:
        if not isinstance(action, ext.Action):
            return "단추 서술이 아닙니다"
        if not isinstance(action.id, str) or not ext.ID_PATTERN.fullmatch(action.id):
            return "아이디 형식이 아닙니다"
        if action.id in taken:
            return "아이디가 겹칩니다"
        if not isinstance(action.label, str) or not 0 < len(action.label) <= ext.MAX_ACTION_LABEL:
            return "글자 수가 맞지 않습니다"
        if action.needs not in ("none", "patient", "prescription"):
            return "필요한 값 종류가 아닙니다"
        if not callable(action.step):
            return "단계 함수가 없습니다"
        return None

    # ── 조회 ───────────────────────────────────────────────────────────────

    def get(self, ext_id: str) -> Registered | None:
        return self._registered.get(ext_id)

    @property
    def list_owner(self) -> Registered | None:
        return self._registered.get(self._list_owner) if self._list_owner else None

    @property
    def source_owner(self) -> Registered | None:
        return self._registered.get(self._source_owner) if self._source_owner else None

    @property
    def place_owner(self) -> Registered | None:
        return self._registered.get(self._place_owner) if self._place_owner else None

    def actions(self) -> list[tuple[Registered, ext.Action]]:
        return [(reg, action) for reg in self._registered.values() for action in reg.actions.values()]

    def status(self) -> list[Status]:
        live = []
        for reg in self._registered.values():
            message = MESSAGES.get(reg.state, "")
            if reg.state == "partial":
                message = "일부가 등록되지 않았습니다 — " + " · ".join(reg.notes)
            live.append(Status(reg.extension.id, reg.extension.title, reg.state, message))
        return live + self._rejected

    # ── 호출(결정 3-4·3-4-1) ────────────────────────────────────────────────

    async def call(
        self, reg: Registered, fn: Callable[..., Any], *args: Any, timeout: float
    ) -> Any:
        """확장 함수를 그 확장의 일꾼에서 부르고 ``timeout``초까지 기다린다.

        :class:`Busy`·:class:`TimeoutError`·확장 예외가 그대로 올라간다. 상한을 넘겨도 확장 호출은
        그 스레드에서 끝까지 돈다 — 늦게 나온 결과가 필요하면 :meth:`call_future`를 쓴다.
        """
        future = reg.pool.submit(fn, *args)
        return await asyncio.wait_for(asyncio.shield(future), timeout)

    def call_future(self, reg: Registered, fn: Callable[..., Any], *args: Any) -> asyncio.Future:
        return reg.pool.submit(fn, *args)

    @staticmethod
    def log_failure(reg: Registered, what: str, exc: BaseException) -> None:
        """확장 실패는 종류만 남긴다(결정 2-6). 메시지에는 값이 실린다."""
        logger.warning("확장 호출 실패 (ext=%s, call=%s, kind=%s)", reg.extension.id, what, type(exc).__name__)

    # ── 상주 작업(결정 1-8) ─────────────────────────────────────────────────

    def start(self) -> None:
        """기동 게이트·기동 백업 뒤에 부른다. 기다리지 않는다."""
        self._stop = asyncio.Event()
        for reg in self._registered.values():
            run = reg.extension.run
            if run is None:
                continue
            try:
                coro = run(self._stop)
            except Exception as exc:  # noqa: BLE001 - 확장 하나가 기동을 막지 않는다(결정 1-6)
                reg.state = "stopped"
                self.log_failure(reg, "run", exc)
                continue
            task = asyncio.get_running_loop().create_task(coro)
            task.add_done_callback(lambda t, r=reg: self._ended(r, t))
            self._tasks[reg.extension.id] = task

    def _ended(self, reg: Registered, task: asyncio.Task) -> None:
        if self._stop is not None and self._stop.is_set():
            return
        # 끝나지 말아야 할 작업이 끝났다. 본체는 다시 띄우지 않는다(버그가 고리를 만들지 않게).
        reg.state = "stopped"
        if task.cancelled():
            logger.warning("확장 상주 작업 취소 (ext=%s)", reg.extension.id)
        elif task.exception() is not None:
            self.log_failure(reg, "run", task.exception())
        else:
            logger.warning("확장 상주 작업이 일찍 끝남 (ext=%s)", reg.extension.id)

    async def stop(self) -> None:
        """``stop``을 켜고 최대 3초 기다린 뒤 취소한다. 확장이 멈추지 않아도 돌아온다."""
        if self._stop is None:
            return
        self._stop.set()
        tasks = [t for t in self._tasks.values() if not t.done()]
        if tasks:
            _done, pending = await asyncio.wait(tasks, timeout=STOP_WAIT_SECONDS)
            for task in pending:
                task.cancel()
                logger.warning("확장 상주 작업이 멈추지 않아 취소함")
        self._tasks.clear()
