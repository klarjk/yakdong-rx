"""확장 틀(서버) 시험 — 003-N7 묶음 1. ADR-004 결정 1-4~1-8·3-1~3-5·7-2.

흉내 확장만 쓴다. 아이디·문구는 명백한 가짜 값이다.
"""
from __future__ import annotations

import asyncio
import threading
import time
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from yakdong_rx import app as app_module
from yakdong_rx import exthost, routes_ext
from yakdong_rx import extension as ext

TOKEN = "test-token-0123456789"
AUTH = {"x-yakdong-token": TOKEN}


# ── 흉내 확장 ───────────────────────────────────────────────────────────────────


def _row(n: int) -> ext.Row:
    return ext.Row(ref=f"r{n}", title=f"줄 {n}")


def _resolve(ref: str):
    return ext.Gone()


def _step(step: ext.Step):
    return ext.Result(tone="ok")


def _action(action_id: str = "sample_btn") -> ext.Action:
    return ext.Action(id=action_id, label="예시 단추", needs="none", step=_step)


def _sample(
    *,
    ext_id: str = "sample",
    rows=lambda: ext.Rows(state="ok"),
    poll: int = 2,
    actions=(),
    api_version: int = ext.API_VERSION,
    run=None,
    with_list: bool = True,
) -> ext.Extension:
    slot = ext.ListSlot(poll_seconds=poll, rows=rows, resolve=_resolve) if with_list else None
    return ext.Extension(
        id=ext_id,
        title="예시 확장",
        api_version=api_version,
        list_slot=slot,
        actions=tuple(actions),
        run=run,
    )


@pytest.fixture
def make_client(tmp_path: Path, boot_settings):
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    boot_settings({"db_path": str(tmp_path / "rx.db"), "backup_dir": str(backup_dir)})
    clients: list[TestClient] = []

    def make(*extensions, token: str | None = TOKEN) -> TestClient:
        application = app_module.create_app(web_dir=None, extensions=list(extensions))
        application.state.api_token = token
        client = TestClient(application, base_url="http://127.0.0.1")
        client.__enter__()
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.__exit__(None, None, None)


def _slots(client: TestClient) -> dict:
    res = client.get("/api/ext/slots", headers=AUTH)
    assert res.status_code == 200
    return res.json()


def _status_by_id(client: TestClient) -> dict[str, dict]:
    return {s["ext_id"]: s for s in _slots(client)["status"]}


# ── 1. 확장 없는 앱 ─────────────────────────────────────────────────────────────


def test_slots_are_empty_when_no_extension_is_given(make_client):
    client = make_client()

    body = _slots(client)

    assert body == {"list": None, "actions": [], "status": [], "formula_source": None, "place": None}


def test_ext_list_route_is_404_without_leaking_ext_id_when_no_extension(make_client):
    client = make_client()

    res = client.get("/api/ext/sample/list", headers=AUTH)

    assert res.status_code == 404
    assert "sample" not in res.text


@pytest.mark.parametrize("path", ["/api/ext/slots", "/api/ext/sample/list"])
def test_ext_routes_require_token_like_other_api(make_client, path):
    client = make_client()

    assert client.get(path).status_code == 401
    assert client.get(path, headers={"x-yakdong-token": "wrong"}).status_code == 401


# ── 2. 등록 검증 ────────────────────────────────────────────────────────────────


def test_valid_extension_is_registered_with_list_and_action(make_client):
    client = make_client(_sample(actions=[_action()]))

    body = _slots(client)

    assert body["list"] == {"ext_id": "sample", "title": "예시 확장", "poll_seconds": 2}
    assert body["actions"] == [
        {"ext_id": "sample", "action_id": "sample_btn", "label": "예시 단추", "needs": "none"}
    ]
    assert _status_by_id(client)["sample"]["state"] == "ok"


@pytest.mark.parametrize("bad_id", ["Sample", "1sample", "s", "has-dash", "x" * 32, ""])
def test_extension_with_bad_id_format_is_rejected_and_others_survive(make_client, bad_id):
    client = make_client(_sample(ext_id=bad_id), _sample(ext_id="good_one", with_list=False))

    body = _slots(client)

    assert body["list"] is None
    states = [s["state"] for s in body["status"]]
    assert sorted(states) == ["ok", "rejected"]
    assert _status_by_id(client)["good_one"]["state"] == "ok"


def test_duplicate_extension_id_rejects_only_the_second(make_client):
    client = make_client(
        _sample(actions=[_action("first_btn")]),
        _sample(actions=[_action("second_btn")]),
    )

    body = _slots(client)

    assert [a["action_id"] for a in body["actions"]] == ["first_btn"]
    assert sorted(s["state"] for s in body["status"]) == ["ok", "rejected"]


def test_api_version_mismatch_is_reported_as_version_and_left_out(make_client):
    client = make_client(_sample(api_version=ext.API_VERSION + 1, actions=[_action()]))

    body = _slots(client)

    assert body["list"] is None
    assert body["actions"] == []
    assert [s["state"] for s in body["status"]] == ["version"]
    assert client.get("/api/ext/sample/list", headers=AUTH).status_code == 404


def test_second_list_slot_is_dropped_but_its_button_stays_as_partial(make_client):
    client = make_client(
        _sample(ext_id="first"),
        _sample(ext_id="second", actions=[_action("second_btn")]),
    )

    body = _slots(client)
    states = _status_by_id(client)

    assert body["list"]["ext_id"] == "first"
    assert [a["action_id"] for a in body["actions"]] == ["second_btn"]
    assert states["first"]["state"] == "ok"
    assert states["second"]["state"] == "partial"
    assert client.get("/api/ext/second/list", headers=AUTH).status_code == 404


def test_fourth_button_across_app_is_dropped_and_marked_partial(make_client):
    first = _sample(ext_id="first", with_list=False, actions=[_action("btn_a"), _action("btn_b")])
    second = _sample(ext_id="second", with_list=False, actions=[_action("btn_c"), _action("btn_d")])

    client = make_client(first, second)

    body = _slots(client)
    states = _status_by_id(client)
    assert [a["action_id"] for a in body["actions"]] == ["btn_a", "btn_b", "btn_c"]
    assert states["first"]["state"] == "ok"
    assert states["second"]["state"] == "partial"


def test_non_extension_objects_do_not_stop_the_app(make_client):
    class NotAnExtension:
        id = "sample"
        title = "가짜"

    client = make_client(object(), None, "문자열", NotAnExtension(), _sample(ext_id="good_one"))

    body = _slots(client)

    assert body["list"]["ext_id"] == "good_one"
    states = [s["state"] for s in body["status"]]
    assert states.count("rejected") == 4
    assert states.count("ok") == 1


# ── 3. 목록 ─────────────────────────────────────────────────────────────────────


def test_list_returns_rows_as_given(make_client):
    rows = tuple(_row(i) for i in range(3))
    client = make_client(_sample(rows=lambda: ext.Rows(state="ok", rows=rows)))

    res = client.get("/api/ext/sample/list", headers=AUTH)

    assert res.status_code == 200
    body = res.json()
    assert body["state"] == "ok"
    assert body["more"] is False
    assert [r["ref"] for r in body["rows"]] == ["r0", "r1", "r2"]


def test_list_is_cut_to_first_200_rows_with_more_flag(make_client):
    rows = tuple(_row(i) for i in range(201))
    client = make_client(_sample(rows=lambda: ext.Rows(state="ok", rows=rows)))

    body = client.get("/api/ext/sample/list", headers=AUTH).json()

    assert body["state"] == "ok"
    assert body["more"] is True
    assert len(body["rows"]) == 200
    assert body["rows"][0]["ref"] == "r0"
    assert body["rows"][-1]["ref"] == "r199"


def test_list_of_exactly_200_rows_has_no_more_flag(make_client):
    rows = tuple(_row(i) for i in range(200))
    client = make_client(_sample(rows=lambda: ext.Rows(state="ok", rows=rows)))

    body = client.get("/api/ext/sample/list", headers=AUTH).json()

    assert len(body["rows"]) == 200
    assert body["more"] is False


@pytest.mark.parametrize("state", ["offline", "connecting"])
def test_list_rows_are_emptied_when_extension_is_not_ok(make_client, state):
    rows = (_row(1),)
    client = make_client(_sample(rows=lambda: ext.Rows(state=state, rows=rows)))

    body = client.get("/api/ext/sample/list", headers=AUTH).json()

    assert body["state"] == state
    assert body["rows"] == []
    assert body["more"] is False


def test_list_exception_becomes_broken_without_leaking_message(make_client):
    secret = "비밀값-홍길동-0001"

    def rows():
        raise RuntimeError(secret)

    client = make_client(_sample(rows=rows))

    res = client.get("/api/ext/sample/list", headers=AUTH)

    assert res.status_code == 200
    assert res.json()["state"] == "broken"
    assert res.json()["rows"] == []
    assert secret not in res.text


def test_list_returning_non_model_value_is_broken(make_client):
    client = make_client(_sample(rows=lambda: {"state": "ok", "rows": []}))

    res = client.get("/api/ext/sample/list", headers=AUTH)

    assert res.status_code == 200
    assert res.json()["state"] == "broken"


def test_list_blocked_past_limit_answers_no_answer(make_client, monkeypatch):
    monkeypatch.setattr(routes_ext, "LIST_TIMEOUT", 0.2)
    release = threading.Event()

    def rows():
        release.wait(10)
        return ext.Rows(state="ok")

    client = make_client(_sample(rows=rows))
    try:
        started = time.monotonic()
        res = client.get("/api/ext/sample/list", headers=AUTH)
        elapsed = time.monotonic() - started
    finally:
        release.set()

    assert res.status_code == 200
    assert res.json()["state"] == "no_answer"
    assert elapsed < 5


def test_fifth_concurrent_list_request_is_busy_without_waiting(make_client, monkeypatch):
    monkeypatch.setattr(routes_ext, "LIST_TIMEOUT", 30.0)
    release = threading.Event()
    entered = threading.Semaphore(0)

    def rows():
        entered.release()
        release.wait(30)
        return ext.Rows(state="ok")

    client = make_client(_sample(rows=rows))
    results: list[str] = []

    def blocked_call():
        results.append(client.get("/api/ext/sample/list", headers=AUTH).json()["state"])

    threads = [threading.Thread(target=blocked_call) for _ in range(exthost.WORKERS)]
    try:
        for t in threads:
            t.start()
        for _ in range(exthost.WORKERS):
            assert entered.acquire(timeout=5), "일꾼 넷이 모두 막히지 않았다"

        started = time.monotonic()
        fifth = client.get("/api/ext/sample/list", headers=AUTH)
        elapsed = time.monotonic() - started
    finally:
        release.set()
        for t in threads:
            t.join(10)

    assert fifth.status_code == 200
    assert fifth.json()["state"] == "busy"
    assert elapsed < 2
    assert results == ["ok"] * exthost.WORKERS


# ── 4. 확장이 막혀도 본체는 응답 ────────────────────────────────────────────────


def test_core_route_answers_while_extension_calls_are_stuck(make_client, monkeypatch):
    monkeypatch.setattr(routes_ext, "LIST_TIMEOUT", 30.0)
    release = threading.Event()
    entered = threading.Semaphore(0)

    def rows():
        entered.release()
        release.wait(30)
        return ext.Rows(state="ok")

    client = make_client(_sample(rows=rows))
    threads = [
        threading.Thread(target=lambda: client.get("/api/ext/sample/list", headers=AUTH))
        for _ in range(exthost.WORKERS)
    ]
    try:
        for t in threads:
            t.start()
        for _ in range(exthost.WORKERS):
            assert entered.acquire(timeout=5)

        started = time.monotonic()
        res = client.get("/api/settings", headers=AUTH)
        elapsed = time.monotonic() - started
    finally:
        release.set()
        for t in threads:
            t.join(10)

    assert res.status_code == 200
    assert elapsed < 2


# ── 5. 상주 작업 ────────────────────────────────────────────────────────────────


def _wait_until(predicate, seconds: float = 3.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def test_resident_run_starts_after_app_boot_and_state_stays_ok(make_client):
    started = threading.Event()

    async def run(stop: asyncio.Event):
        started.set()
        await stop.wait()

    client = make_client(_sample(run=run))

    assert started.wait(3), "상주 작업이 뜨지 않았다"
    assert _status_by_id(client)["sample"]["state"] == "ok"


def test_resident_run_that_raises_marks_extension_stopped(make_client):
    async def run(stop: asyncio.Event):
        raise RuntimeError("비밀값")

    client = make_client(_sample(run=run))

    assert _wait_until(lambda: _status_by_id(client)["sample"]["state"] == "stopped")
    res = client.get("/api/ext/sample/list", headers=AUTH)
    assert res.status_code == 200
    assert res.json()["state"] == "stopped"
    assert res.json()["rows"] == []
    assert "비밀값" not in res.text
    assert "비밀값" not in client.get("/api/ext/slots", headers=AUTH).text


def test_shutdown_finishes_and_exit_backup_runs_even_if_run_ignores_stop(make_client):
    started = threading.Event()

    async def run(stop: asyncio.Event):
        started.set()
        while True:  # stop 이벤트를 무시한다
            try:
                await asyncio.sleep(3600)
            except asyncio.CancelledError:
                raise

    client = make_client(_sample(run=run))
    assert started.wait(3)
    application = client.app

    began = time.monotonic()
    client.__exit__(None, None, None)
    elapsed = time.monotonic() - began

    assert elapsed < exthost.STOP_WAIT_SECONDS + 3
    assert hasattr(application.state, "exit_backup_result")


# ── 6. 소스 검사 ────────────────────────────────────────────────────────────────


def test_source_never_discovers_extensions_dynamically():
    root = Path(routes_ext.__file__).parent
    forbidden = ("importlib.metadata", "entry_points", "pkgutil", "__import__", "importlib.import_module")
    hits = []

    for path in root.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        hits += [f"{path.name}: {word}" for word in forbidden if word in text]

    assert hits == []


def test_broken_extension_description_does_not_stop_boot(make_client):
    # 단추 목록이 순회되지 않는 서술 — 등록 검증 도중 예외
    broken = ext.Extension(id="broken", title="예시 확장", api_version=ext.API_VERSION, list_slot=None, actions=42)
    client = make_client(broken, _sample(actions=[_action()]))

    assert _status_by_id(client)["broken"]["state"] == "rejected"
    assert _status_by_id(client)["sample"]["state"] == "ok"


def test_resident_task_with_wrong_signature_does_not_stop_boot(make_client):
    async def wrong():  # 정지 신호를 받지 않는다 — 부르는 순간 TypeError
        return None

    client = make_client(_sample(run=wrong))

    assert client.get("/health").status_code == 200
    assert _status_by_id(client)["sample"]["state"] == "stopped"
