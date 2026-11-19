"""확장 단계 요청·세션·1회용 확인·판정 불가 기록 시험 — 003-N7 묶음 3. ADR-004 결정 2-1~2-3·3-4-1·4-3·4-3-1.

흉내 확장만 쓴다. 이름·번호·아이디는 명백한 가짜 값이다.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from yakdong_rx import app as app_module
from yakdong_rx import exthost, routes_ext
from yakdong_rx import extension as ext

TOKEN = "test-token-0123456789"
HEADERS = {"x-yakdong-token": TOKEN, "sec-fetch-site": "same-origin"}

NEED_PATIENT = "환자를 고른 뒤 쓸 수 있습니다."
RETRY_PATIENT = "환자를 다시 골라 주세요."
NEED_SAVE = "저장한 뒤 쓸 수 있습니다."
REOPEN = "처방을 다시 열어 주세요."
REPICK = "대기실 목록에서 환자를 다시 골라 주세요."
ALREADY = "이미 처리한 요청입니다."
ENDED = "작업이 끝났습니다 — 처음부터 다시 해 주세요."
ONLY_CONFIRM = "확인 단계에서만 실행합니다."


# ── 흉내 확장 ───────────────────────────────────────────────────────────────────


class Script:
    """단추 세 개(none·patient·prescription)가 함께 쓰는 단계 함수. 받은 Step을 기록한다."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.on: dict[str, object] = {}
        self.resolved: dict[str, object] = {}
        self._lock = threading.Lock()

    def count(self, intent: str) -> int:
        return sum(1 for c in self.calls if c["intent"] == intent)

    def resolve(self, ref: str):
        return self.resolved.get(ref, ext.Gone())

    def step(self, step: ext.Step):
        seen = step.state.get("n", 0)
        step.state["n"] = seen + 1
        with self._lock:
            self.calls.append(
                {
                    "intent": step.intent,
                    "inputs": dict(step.inputs),
                    "field": step.field,
                    "query": step.query,
                    "seen_state": seen,
                    "context": step.context,
                    "prescription": step.context.prescription(),
                }
            )
        handler = self.on.get(step.intent)
        if handler is not None:
            return handler(step) if callable(handler) else handler
        return {
            "confirm": ext.Result(tone="ok", message="완료"),
            "next": ext.Confirm(title="확인", confirm_label="실행"),
        }.get(step.intent, ext.Form(title="입력"))


def _blocked_gate(gate: threading.Event, then):
    def handler(step: ext.Step):
        gate.wait(5)
        if isinstance(then, BaseException):
            raise then
        return then

    return handler


class Rig:
    def __init__(self, client: TestClient, script: Script) -> None:
        self.client = client
        self.script = script

    @property
    def book(self) -> exthost.SessionBook:
        return self.client.app.state.ext.sessions

    @property
    def reg(self) -> exthost.Registered:
        return self.client.app.state.ext.get("sample")

    def post(self, intent: str, action: str = "free", status: int = 200, **body) -> dict:
        res = self.client.post(
            f"/api/ext/sample/actions/{action}/step", json={"intent": intent, **body}, headers=HEADERS
        )
        assert res.status_code == status, res.text
        return res.json()

    def start(self, action: str = "free", **body) -> dict:
        return self.post("start", action, **body)

    def to_confirm(self, action: str = "free", **body) -> str:
        """start → next까지 가서 확인 단계의 세션 번호를 돌려준다."""
        sid = self.start(action, **body)["session"]
        out = self.post("next", action, session=sid)
        assert out["screen"]["kind"] == "confirm", out
        return out["session"]

    def register(self, chart_no="0001", name="홍길동") -> int:
        res = self.client.post("/api/patients", json={"chart_no": chart_no, "name": name}, headers=HEADERS)
        assert res.status_code == 201, res.text
        return res.json()["id"]

    def save_rx(self, patient_id: int) -> int:
        draft = {
            "pres_date": "2026.1.5",
            "chub_count": "2",
            "dose_cc": "100",
            "po_count": "3",
            "don_to_gram": "4",
            "items": [
                {"herb_name": "황기", "processing": "", "don": "3.75"},
                {"herb_name": "감초", "processing": "", "don": "1"},
            ],
            "liquid": {"liquid_source": "auto"},
        }
        res = self.client.post("/api/prescription", json={"patient_id": patient_id, "draft": draft}, headers=HEADERS)
        assert res.status_code == 200, res.text
        return res.json()["prescription"]["id"]

    def wait_prior_settled(self, key) -> None:
        deadline = time.monotonic() + 3
        while self.book.prior(key) == "running" and time.monotonic() < deadline:
            time.sleep(0.01)
        assert self.book.prior(key) != "running", "늦게 끝난 확인이 기록을 정리하지 않았다"


@pytest.fixture
def script() -> Script:
    return Script()


@pytest.fixture
def rig(tmp_path: Path, boot_settings, script: Script):
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    boot_settings({"db_path": str(tmp_path / "rx.db"), "backup_dir": str(backup_dir)})
    sample = ext.Extension(
        id="sample",
        title="예시 확장",
        api_version=ext.API_VERSION,
        list_slot=ext.ListSlot(poll_seconds=2, rows=lambda: ext.Rows(state="ok"), resolve=script.resolve),
        actions=(
            ext.Action(id="free", label="예시 단추", needs="none", step=script.step),
            ext.Action(id="pat", label="환자 단추", needs="patient", step=script.step),
            ext.Action(id="rx", label="처방 단추", needs="prescription", step=script.step),
        ),
        run=None,
    )
    application = app_module.create_app(web_dir=None, extensions=[sample])
    application.state.api_token = TOKEN
    with TestClient(application, base_url="http://127.0.0.1") as client:
        yield Rig(client, script)


class Ticking:
    """부를 때마다 1초 가는 시계 — 세션 사용 순서를 가른다."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        self.now += 1
        return self.now


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


# ── 1. 정상 경로 ────────────────────────────────────────────────────────────────


def test_start_with_patient_issues_session_and_form_with_subject(rig):
    pid = rig.register("0001", "홍길동")

    out = rig.start("pat", patient_id=pid, revision=7)

    assert out["session"]
    assert out["screen"]["kind"] == "form"
    assert out["subject"] == {"name": "홍길동", "chart_no": "1"}
    assert out["revision"] == 7
    assert out["prior"] is None


def test_next_then_confirm_runs_to_ok_result_with_empty_session_and_echoes_revision(rig):
    sid = rig.start("free", revision=3)["session"]

    nxt = rig.post("next", session=sid, revision=4)
    done = rig.post("confirm", session=nxt["session"], revision=5)

    assert nxt["screen"]["kind"] == "confirm"
    assert nxt["session"] == sid and nxt["revision"] == 4
    assert done["screen"]["kind"] == "result" and done["screen"]["tone"] == "ok"
    assert done["session"] == ""
    assert done["revision"] == 5


@pytest.mark.parametrize("intent", ["change", "lookup"])
def test_change_and_lookup_keep_the_session_and_hand_the_extension_field_query_and_inputs(rig, intent):
    sid = rig.start("free")["session"]

    out = rig.post(intent, session=sid, field="herb", query="황", inputs={"herb": "황기", "memo": ""})

    assert out["session"] == sid
    assert out["screen"]["kind"] == "form"
    call = rig.script.calls[-1]
    assert call["intent"] == intent
    assert call["field"] == "herb"
    assert call["query"] == "황"
    assert call["inputs"] == {"herb": "황기", "memo": ""}


def test_extension_state_dict_persists_across_steps_of_one_session_and_not_across_sessions(rig):
    first = rig.start("free")["session"]
    rig.post("change", session=first)
    rig.post("lookup", session=first)
    second = rig.start("free")["session"]

    seen = [c["seen_state"] for c in rig.script.calls]

    assert seen == [0, 1, 2, 0]
    assert first != second


def test_session_keeps_the_context_fixed_at_start(rig):
    pid = rig.register("0001", "홍길동")
    sid = rig.start("pat", patient_id=pid)["session"]
    other = rig.register("0002", "김철수")

    rig.post("next", "pat", session=sid, patient_id=other)

    assert rig.script.calls[-1]["context"].patient.patient_id == pid


# ── 2. needs ────────────────────────────────────────────────────────────────────


def test_patient_action_without_patient_is_blocked_and_extension_is_not_called(rig):
    out = rig.start("pat")

    assert out["session"] == ""
    assert out["screen"]["tone"] == "blocked"
    assert NEED_PATIENT in out["screen"]["message"]
    assert rig.script.calls == []


def test_unknown_patient_id_is_blocked_and_extension_is_not_called(rig):
    out = rig.start("pat", patient_id=999999)

    assert out["session"] == ""
    assert out["screen"]["tone"] == "blocked"
    assert out["screen"]["message"] == RETRY_PATIENT
    assert rig.script.calls == []


def test_prescription_action_without_prescription_id_is_blocked(rig):
    pid = rig.register()

    out = rig.start("rx", patient_id=pid)

    assert out["screen"]["tone"] == "blocked"
    assert out["screen"]["message"] == NEED_SAVE
    assert rig.script.calls == []


def test_prescription_of_another_patient_is_blocked(rig):
    mine = rig.register("0001", "홍길동")
    other = rig.register("0002", "김철수")
    others_rx = rig.save_rx(other)

    out = rig.start("rx", patient_id=mine, prescription_id=others_rx)

    assert out["screen"]["tone"] == "blocked"
    assert out["screen"]["message"] == REOPEN
    assert rig.script.calls == []


def test_deleted_prescription_is_blocked(rig):
    pid = rig.register()
    rid = rig.save_rx(pid)
    res = rig.client.post(f"/api/prescription/{rid}/delete", json={"patient_id": pid}, headers=HEADERS)
    assert res.status_code == 200, res.text

    out = rig.start("rx", patient_id=pid, prescription_id=rid)

    assert out["screen"]["tone"] == "blocked"
    assert out["screen"]["message"] == REOPEN
    assert rig.script.calls == []


def test_own_prescription_reaches_the_extension_as_saved_values(rig):
    pid = rig.register()
    rid = rig.save_rx(pid)

    out = rig.start("rx", patient_id=pid, prescription_id=rid)

    assert out["screen"]["kind"] == "form"
    rx = rig.script.calls[-1]["prescription"]
    assert rx.prescription_id == rid
    assert (rx.packs, rx.volume, rx.doses, rx.gram_per_don) == ("2", "100", "3", "4")
    assert [(i.herb_name, i.don, i.gram) for i in rx.items] == [("황기", "3.75", "30"), ("감초", "1", "8")]  # 돈 × 4g × 2첩


def test_context_prescription_is_none_when_the_screen_sent_no_prescription(rig):
    pid = rig.register()

    rig.start("pat", patient_id=pid)

    assert rig.script.calls[-1]["prescription"] is None


def test_pick_id_start_gives_unverified_candidate_and_no_patient(rig):
    rig.script.resolved["r1"] = ext.Candidate(chart_no="0001", name="홍길동")
    picked = rig.client.post("/api/ext/sample/list/pick", json={"ref": "r1"}, headers=HEADERS).json()
    assert picked["status"] == "new"

    out = rig.start("pat", pick_id=picked["pick_id"])

    assert out["screen"]["kind"] == "form"
    assert out["subject"] == {"name": "홍길동", "chart_no": "1"}
    context = rig.script.calls[-1]["context"]
    assert context.patient is None
    assert context.candidate.unverified is True
    assert (context.candidate.chart_no, context.candidate.name) == ("1", "홍길동")


def test_unknown_pick_id_is_blocked_and_prescription_action_refuses_pick_id(rig):
    rig.script.resolved["r1"] = ext.Candidate(chart_no="0001", name="홍길동")
    pick_id = rig.client.post("/api/ext/sample/list/pick", json={"ref": "r1"}, headers=HEADERS).json()["pick_id"]

    bad = rig.start("pat", pick_id="no-such-pick")
    unsaved = rig.start("rx", pick_id=pick_id)

    assert bad["screen"]["message"] == REPICK
    assert unsaved["screen"]["message"] == NEED_SAVE
    assert rig.script.calls == []


# ── 3. 1회용 확인 ───────────────────────────────────────────────────────────────


def test_confirm_on_a_session_whose_last_screen_was_a_form_is_blocked_without_calling_extension(rig):
    sid = rig.start("free")["session"]

    out = rig.post("confirm", session=sid)

    assert out["screen"]["tone"] == "blocked"
    assert out["screen"]["message"] == ONLY_CONFIRM
    assert rig.script.count("confirm") == 0
    assert rig.post("next", session=sid)["screen"]["kind"] == "confirm"  # 세션은 살아 있다


def test_second_confirm_is_already_handled_and_extension_is_called_once(rig):
    sid = rig.to_confirm("free")

    first = rig.post("confirm", session=sid)
    second = rig.post("confirm", session=sid)

    assert first["screen"]["tone"] == "ok"
    assert second["screen"]["tone"] == "blocked"
    assert second["screen"]["message"] == ALREADY
    assert second["session"] == ""
    assert rig.script.count("confirm") == 1


def test_confirm_with_unknown_session_is_already_handled_and_extension_is_not_called(rig):
    out = rig.post("confirm", session="no-such-session")

    assert out["screen"]["message"] == ALREADY
    assert rig.script.calls == []


def test_next_with_unknown_session_says_the_work_ended(rig):
    out = rig.post("next", session="no-such-session")

    assert out["screen"]["tone"] == "blocked"
    assert out["screen"]["message"] == ENDED
    assert rig.script.calls == []


# ── 4. 판정 불가 ────────────────────────────────────────────────────────────────


def _assert_unknown(out: dict) -> None:
    assert out["session"] == ""
    assert out["screen"]["tone"] == "unknown"
    assert out["screen"]["locked"] is True


def test_extension_exception_on_confirm_is_unknown_locked_without_leaking_the_message(rig):
    pid = rig.register()
    rig.script.on["confirm"] = lambda step: (_ for _ in ()).throw(RuntimeError("홍길동 0001 비밀"))
    sid = rig.to_confirm("pat", patient_id=pid)

    out = rig.post("confirm", "pat", session=sid)

    _assert_unknown(out)
    assert "비밀" not in str(out) and "0001" not in str(out)
    assert rig.book.prior(("sample", "pat", "c1")) == "unknown"


def test_unknown_tone_result_from_extension_is_unknown_and_recorded(rig):
    pid = rig.register()
    rig.script.on["confirm"] = ext.Result(tone="unknown", message="애매함")
    sid = rig.to_confirm("pat", patient_id=pid)

    out = rig.post("confirm", "pat", session=sid)

    _assert_unknown(out)
    assert rig.start("pat", patient_id=pid)["prior"] == "unknown"


@pytest.mark.parametrize("bad", ["문자열", {"kind": "result", "tone": "ok"}, None, 42])
def test_non_model_return_on_confirm_is_unknown(rig, bad):
    pid = rig.register()
    rig.script.on["confirm"] = lambda step: bad
    sid = rig.to_confirm("pat", patient_id=pid)

    out = rig.post("confirm", "pat", session=sid)

    _assert_unknown(out)
    assert rig.book.prior(("sample", "pat", "c1")) == "unknown"


def test_over_limit_confirm_is_unknown_and_a_late_ok_clears_the_record(rig, monkeypatch):
    monkeypatch.setattr(routes_ext, "CONFIRM_TIMEOUT", 0.2)
    pid = rig.register()
    key = ("sample", "pat", "c1")
    gate = threading.Event()
    rig.script.on["confirm"] = _blocked_gate(gate, ext.Result(tone="ok"))
    sid = rig.to_confirm("pat", patient_id=pid)

    out = rig.post("confirm", "pat", session=sid)
    gate.set()
    rig.wait_prior_settled(key)

    _assert_unknown(out)
    assert rig.book.prior(key) is None
    assert rig.start("pat", patient_id=pid)["screen"]["kind"] == "form"


def test_over_limit_confirm_then_late_exception_leaves_prior_unknown(rig, monkeypatch):
    monkeypatch.setattr(routes_ext, "CONFIRM_TIMEOUT", 0.2)
    pid = rig.register()
    key = ("sample", "pat", "c1")
    gate = threading.Event()
    rig.script.on["confirm"] = _blocked_gate(gate, RuntimeError("늦은 실패"))
    sid = rig.to_confirm("pat", patient_id=pid)

    out = rig.post("confirm", "pat", session=sid)
    gate.set()
    rig.wait_prior_settled(key)

    _assert_unknown(out)
    assert rig.book.prior(key) == "unknown"
    again = rig.start("pat", patient_id=pid)
    assert again["prior"] == "unknown"
    assert again["screen"] is None and again["session"] == ""


def test_over_limit_confirm_then_late_non_model_return_leaves_prior_unknown(rig, monkeypatch):
    monkeypatch.setattr(routes_ext, "CONFIRM_TIMEOUT", 0.2)
    pid = rig.register()
    key = ("sample", "pat", "c1")
    gate = threading.Event()
    rig.script.on["confirm"] = _blocked_gate(gate, "문자열")
    sid = rig.to_confirm("pat", patient_id=pid)

    rig.post("confirm", "pat", session=sid)
    gate.set()
    rig.wait_prior_settled(key)

    assert rig.book.prior(key) == "unknown"


def test_start_while_the_same_confirm_is_still_running_warns_running_and_skips_extension(rig, monkeypatch):
    monkeypatch.setattr(routes_ext, "CONFIRM_TIMEOUT", 0.2)
    pid = rig.register()
    gate = threading.Event()
    rig.script.on["confirm"] = _blocked_gate(gate, ext.Result(tone="ok"))
    sid = rig.to_confirm("pat", patient_id=pid)
    rig.post("confirm", "pat", session=sid)  # 상한 초과, 확장은 아직 안 끝남
    starts_before = rig.script.count("start")

    try:
        out = rig.start("pat", patient_id=pid)
        assert out["prior"] == "running"
        assert out["screen"] is None and out["session"] == ""
        assert out["subject"] == {"name": "홍길동", "chart_no": "1"}
        assert rig.script.count("start") == starts_before
    finally:
        gate.set()


def test_acknowledge_clears_the_record_and_opens_a_new_form(rig):
    pid = rig.register()
    rig.script.on["confirm"] = ext.Result(tone="unknown")
    rig.post("confirm", "pat", session=rig.to_confirm("pat", patient_id=pid))
    assert rig.start("pat", patient_id=pid)["prior"] == "unknown"
    rig.script.on.pop("confirm")

    out = rig.start("pat", patient_id=pid, acknowledge=True)

    assert out["screen"]["kind"] == "form" and out["session"]
    assert out["prior"] is None
    assert rig.start("pat", patient_id=pid)["screen"]["kind"] == "form"  # 기록이 지워졌다


def test_prior_of_one_patient_does_not_warn_for_another_patient(rig):
    first = rig.register("0001", "홍길동")
    second = rig.register("0002", "김철수")
    rig.script.on["confirm"] = ext.Result(tone="unknown")
    rig.post("confirm", "pat", session=rig.to_confirm("pat", patient_id=first))

    out = rig.start("pat", patient_id=second)

    assert out["prior"] is None
    assert out["screen"]["kind"] == "form"


def test_prior_of_one_action_does_not_warn_for_another_action_of_the_same_patient(rig):
    pid = rig.register()
    rid = rig.save_rx(pid)
    rig.script.on["confirm"] = ext.Result(tone="unknown")
    rig.post("confirm", "pat", session=rig.to_confirm("pat", patient_id=pid))

    out = rig.start("rx", patient_id=pid, prescription_id=rid)

    assert out["prior"] is None


def test_action_without_patient_never_records_a_prior(rig):
    rig.script.on["confirm"] = ext.Result(tone="unknown")
    rig.post("confirm", session=rig.to_confirm("free"))

    out = rig.start("free")

    assert out["prior"] is None
    assert out["screen"]["kind"] == "form"


# ── 5. confirm이 form·blocked·error를 돌려줄 때 ─────────────────────────────────


def test_confirm_returning_form_continues_under_a_new_session_and_the_old_one_is_void(rig):
    pid = rig.register()
    rig.script.on["confirm"] = ext.Form(title="고쳐서 다시", blocking=("값이 틀렸습니다",))
    old = rig.to_confirm("pat", patient_id=pid)

    out = rig.post("confirm", "pat", session=old)

    assert out["screen"]["kind"] == "form"
    assert out["session"] and out["session"] != old
    assert out["subject"] == {"name": "홍길동", "chart_no": "1"}
    assert rig.post("next", "pat", session=old)["screen"]["message"] == ENDED
    assert rig.book.prior(("sample", "pat", "c1")) is None
    # 새 세션은 확인 단계가 아니라 입력 단계로 이어진다
    assert rig.post("confirm", "pat", session=out["session"])["screen"]["message"] == ONLY_CONFIRM
    rig.script.on.pop("confirm")
    assert rig.post("next", "pat", session=out["session"])["screen"]["kind"] == "confirm"


@pytest.mark.parametrize("tone", ["blocked", "error"])
def test_confirm_returning_blocked_or_error_leaves_no_prior(rig, tone):
    pid = rig.register()
    rig.script.on["confirm"] = ext.Result(tone=tone, message="쓰지 않았습니다")
    sid = rig.to_confirm("pat", patient_id=pid)

    out = rig.post("confirm", "pat", session=sid)

    assert out["session"] == ""
    assert out["screen"]["tone"] == tone
    assert rig.book.prior(("sample", "pat", "c1")) is None
    assert rig.start("pat", patient_id=pid)["screen"]["kind"] == "form"


# ── 6. 쓰기 없는 의도의 실패·바쁨 ───────────────────────────────────────────────


@pytest.mark.parametrize("intent", ["next", "change", "lookup", "back"])
def test_extension_exception_on_a_non_writing_intent_is_error_result_and_ends_the_session(rig, intent):
    sid = rig.start("free")["session"]
    rig.script.on[intent] = lambda step: (_ for _ in ()).throw(RuntimeError("홍길동 0001 비밀"))

    out = rig.post(intent, session=sid)

    assert out["session"] == ""
    assert out["screen"]["tone"] == "error"
    assert "비밀" not in str(out)
    assert rig.post("next", session=sid)["screen"]["message"] == ENDED


def test_start_exception_is_error_result_and_leaves_no_prior(rig):
    pid = rig.register()
    rig.script.on["start"] = lambda step: (_ for _ in ()).throw(RuntimeError("x"))

    out = rig.start("pat", patient_id=pid)

    assert out["session"] == "" and out["screen"]["tone"] == "error"
    assert rig.book.prior(("sample", "pat", "c1")) is None


def test_non_model_return_on_a_non_writing_intent_is_error_result(rig):
    sid = rig.start("free")["session"]
    rig.script.on["next"] = lambda step: {"kind": "form"}

    out = rig.post("next", session=sid)

    assert out["session"] == "" and out["screen"]["tone"] == "error"


def test_confirm_while_extension_is_busy_is_error_and_session_survives_for_a_retry(rig):
    pid = rig.register()
    key = ("sample", "pat", "c1")
    sid = rig.to_confirm("pat", patient_id=pid)
    slots = rig.reg.pool._slots
    held = 0
    while slots.acquire(blocking=False):  # 일꾼 4개를 모두 막는다
        held += 1
    assert held == exthost.WORKERS
    try:
        busy = rig.post("confirm", "pat", session=sid)
    finally:
        for _ in range(held):
            slots.release()

    assert busy["screen"]["tone"] == "error"
    assert "확장이 바쁩니다" in busy["screen"]["message"]
    assert busy["session"] == sid
    assert rig.script.count("confirm") == 0
    assert rig.book.prior(key) is None
    retry = rig.post("confirm", "pat", session=sid)
    assert retry["screen"]["tone"] == "ok"
    assert rig.script.count("confirm") == 1


# ── 7. 세션 수·수명·단추 묶음 ───────────────────────────────────────────────────


def test_twenty_first_session_evicts_the_least_recently_used_one(rig):
    rig.book._clock = Ticking()
    ids = [rig.start("free")["session"] for _ in range(exthost.MAX_SESSIONS)]
    assert rig.post("change", session=ids[0])["session"] == ids[0]  # 첫 세션을 다시 써서 최근으로 만든다

    newest = rig.start("free")["session"]

    assert rig.post("change", session=ids[1])["screen"]["message"] == ENDED  # 가장 오래 쓰지 않은 것
    for alive in (ids[0], ids[2], ids[-1], newest):
        assert rig.post("change", session=alive)["screen"]["kind"] == "form"


def test_session_cap_is_per_extension(rig):
    book = rig.book
    book._clock = Ticking()
    other = exthost.Session("other_ext", "free", ext.Context(), None, None)
    other_id = book.open(other)

    for _ in range(exthost.MAX_SESSIONS + 1):
        rig.start("free")

    assert book.get(other_id, "other_ext", "free") is not None


def test_session_idle_more_than_twelve_hours_disappears_and_exactly_twelve_stays(rig):
    clock = Clock()
    rig.book._clock = clock
    sid = rig.start("free")["session"]
    clock.now += exthost.IDLE_TTL  # 딱 12시간은 남는다
    assert rig.post("change", session=sid)["screen"]["kind"] == "form"  # 쓰면 시각이 갱신된다
    clock.now += exthost.IDLE_TTL + 1
    calls_before = len(rig.script.calls)

    out = rig.post("change", session=sid)

    assert out["session"] == ""
    assert out["screen"]["message"] == ENDED
    assert len(rig.script.calls) == calls_before


def test_session_number_sent_under_a_different_action_is_void_and_extension_is_not_called(rig):
    pid = rig.register()
    sid = rig.start("free")["session"]
    calls_before = len(rig.script.calls)

    out = rig.post("next", "pat", session=sid, patient_id=pid)

    assert out["screen"]["message"] == ENDED
    assert len(rig.script.calls) == calls_before
    assert rig.post("next", "free", session=sid)["screen"]["kind"] == "confirm"  # 원래 단추에서는 살아 있다


def test_confirm_under_a_different_action_is_already_handled_and_the_session_is_untouched(rig):
    sid = rig.to_confirm("free")

    out = rig.post("confirm", "pat", session=sid)

    assert out["screen"]["message"] == ALREADY
    assert rig.script.count("confirm") == 0
    assert rig.post("confirm", "free", session=sid)["screen"]["tone"] == "ok"


# ── 8. 없는 확장·단추 ───────────────────────────────────────────────────────────


def test_unknown_extension_is_404(rig):
    res = rig.client.post("/api/ext/nope/actions/free/step", json={"intent": "start"}, headers=HEADERS)

    assert res.status_code == 404
    assert "nope" not in res.text


def test_unknown_action_is_404(rig):
    res = rig.client.post("/api/ext/sample/actions/nope/step", json={"intent": "start"}, headers=HEADERS)

    assert res.status_code == 404
    assert rig.script.calls == []


def test_step_requires_the_token(rig):
    res = rig.client.post("/api/ext/sample/actions/free/step", json={"intent": "start"})

    assert res.status_code == 401
    assert rig.script.calls == []


def test_unknown_result_before_registration_still_warns_after_registration(rig):
    # 등록 전(지목)으로 실행해 결과를 모르게 된 사람이 등록된 뒤 다시 와도 앞선 요청 경고가 뜬다
    rig.script.resolved["r1"] = ext.Candidate(chart_no="0001", name="홍길동")
    pick_id = rig.client.post("/api/ext/sample/list/pick", json={"ref": "r1"}, headers=HEADERS).json()["pick_id"]
    rig.script.on["confirm"] = lambda step: (_ for _ in ()).throw(RuntimeError("x"))
    sid = rig.to_confirm("pat", pick_id=pick_id)
    rig.post("confirm", "pat", session=sid)
    pid = rig.register("0001", "홍길동")

    out = rig.start("pat", patient_id=pid)

    assert out["prior"] == "unknown"
    assert out["screen"] is None


def test_calls_of_one_session_do_not_overlap(rig):
    active = 0
    peak = 0
    lock = threading.Lock()

    def slow(step: ext.Step):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.2)
        with lock:
            active -= 1
        return ext.Form(title="입력")

    rig.script.on["change"] = slow
    sid = rig.start()["session"]
    threads = [
        threading.Thread(target=lambda: rig.post("change", session=sid, field="memo")) for _ in range(2)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)

    assert peak == 1
