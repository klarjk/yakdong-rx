"""대기실 줄 지목·저장 때 등록 시험 — 003-N7 묶음 2. ADR-004 결정 5-1~5-3.

흉내 확장만 쓴다. 이름·번호·아이디는 명백한 가짜 값이다.
"""
from __future__ import annotations

import unicodedata
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from yakdong_rx import app as app_module
from yakdong_rx import db, exthost, prescriptions
from yakdong_rx import extension as ext

TOKEN = "test-token-0123456789"
HEADERS = {"x-yakdong-token": TOKEN, "sec-fetch-site": "same-origin"}
PICK_URL = "/api/ext/sample/list/pick"
SAVE_URL = "/api/prescription"
REPICK = "대기실 목록에서 환자를 다시 골라 주세요."


# ── 흉내 확장·앱 ────────────────────────────────────────────────────────────────


class Waiting:
    """ref → resolve 결과. 시험이 채우고, 값이 예외 인스턴스면 던진다."""

    def __init__(self) -> None:
        self.by_ref: dict[str, object] = {}

    def resolve(self, ref: str):
        value = self.by_ref.get(ref, ext.Gone())
        if isinstance(value, BaseException):
            raise value
        return value


@pytest.fixture
def waiting() -> Waiting:
    return Waiting()


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "rx.db"


@pytest.fixture
def client(tmp_path: Path, boot_settings, db_path: Path, waiting: Waiting):
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    boot_settings({"db_path": str(db_path), "backup_dir": str(backup_dir)})
    sample = ext.Extension(
        id="sample",
        title="예시 확장",
        api_version=ext.API_VERSION,
        list_slot=ext.ListSlot(poll_seconds=2, rows=lambda: ext.Rows(state="ok"), resolve=waiting.resolve),
        actions=(),
        run=None,
    )
    application = app_module.create_app(web_dir=None, extensions=[sample])
    application.state.api_token = TOKEN
    with TestClient(application, base_url="http://127.0.0.1") as test_client:
        yield test_client


def pick(client, waiting, candidate, ref="r1") -> dict:
    waiting.by_ref[ref] = candidate
    res = client.post(PICK_URL, json={"ref": ref}, headers=HEADERS)
    assert res.status_code == 200, res.text
    return res.json()


def cand(chart_no="0001", name="홍길동", same=()) -> ext.Candidate:
    return ext.Candidate(chart_no=chart_no, name=name, same_number_names=frozenset(same))


def register(client, chart_no="0001", name="홍길동") -> int:
    res = client.post("/api/patients", json={"chart_no": chart_no, "name": name}, headers=HEADERS)
    assert res.status_code == 201, res.text
    return res.json()["id"]


def draft_body(**overrides) -> dict:
    body = {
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
    body.update(overrides)
    return body


def save_new(client, pick_id, name="홍길동", draft=None, **extra):
    body = {"new_patient": {"pick_id": pick_id, "name": name}, "draft": draft or draft_body(), **extra}
    return client.post(SAVE_URL, json=body, headers=HEADERS)


def count(db_path, table) -> int:
    with db.connect(db_path) as conn:
        return conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]


def new_pick_id(client, waiting, **kw) -> str:
    out = pick(client, waiting, cand(**kw))
    assert out["status"] == "new"
    return out["pick_id"]


# ── 1. 판정표 ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("chart_no", ["", "   "])
def test_pick_is_invalid_when_chart_no_is_blank(client, waiting, chart_no):
    out = pick(client, waiting, cand(chart_no=chart_no))

    assert out["status"] == "invalid"
    assert out["pick_id"] == ""


def test_pick_is_ambiguous_when_same_number_rows_carry_two_names(client, waiting):
    out = pick(client, waiting, cand("0001", "홍길동", same={"홍길동", "홍길순"}))

    assert out["status"] == "ambiguous"
    assert out["chart_no"] == "1"
    assert out["pick_id"] == ""


def test_pick_ambiguous_carries_registered_patient_when_number_is_registered(client, waiting):
    pid = register(client, "1", "홍길동")

    out = pick(client, waiting, cand("0001", "홍길동", same={"홍길동", "홍길순"}))

    assert out["status"] == "ambiguous"
    assert out["patient"]["id"] == pid


def test_pick_is_not_ambiguous_when_names_differ_only_by_space_or_nfd(client, waiting):
    nfd = unicodedata.normalize("NFD", "홍길동")
    assert nfd != "홍길동"

    out = pick(client, waiting, cand("0001", "홍길동", same={" 홍길동 ", nfd}))

    assert out["status"] == "new"


def test_pick_is_found_with_patient_when_name_matches(client, waiting):
    pid = register(client, "1", "홍길동")

    out = pick(client, waiting, cand("1", "홍길동"))

    assert out["status"] == "found"
    assert out["patient"]["id"] == pid


def test_pick_matches_registered_canonical_number_when_candidate_is_zero_padded(client, waiting):
    pid = register(client, "1", "홍길동")

    out = pick(client, waiting, cand("00001", "홍길동"))

    assert out["status"] == "found"
    assert out["patient"]["id"] == pid


def test_pick_is_mismatch_with_patient_and_waiting_room_name_when_name_differs(client, waiting):
    pid = register(client, "1", "홍길동")

    out = pick(client, waiting, cand("0001", "홍길순"))

    assert out["status"] == "mismatch"
    assert out["patient"]["id"] == pid
    assert out["patient"]["name"] == "홍길동"
    assert out["name"] == "홍길순"
    assert out["pick_id"] == ""


def test_pick_is_pending_cleanup_when_a_pending_row_collides_with_the_canonical_number(
    client, waiting, db_path
):
    # Arrange — 앞 0 정리가 합치지 않고 남긴 행("0001")을 원시 INSERT로 흉내 낸다
    with db.connect(db_path) as conn:
        conn.execute("INSERT INTO patient (chart_no, name) VALUES ('0001', '김철수')")
        conn.commit()

    out = pick(client, waiting, cand("1", "홍길동"))

    assert out["status"] == "pending_cleanup"
    assert out["pick_id"] == ""


def test_pick_is_new_with_canonical_number_name_and_pick_id(client, waiting):
    out = pick(client, waiting, cand("0001", "홍길동"))

    assert out["status"] == "new"
    assert out["chart_no"] == "1"
    assert out["name"] == "홍길동"
    assert out["pick_id"]


def test_pick_is_gone_when_the_row_vanished(client, waiting):
    out = pick(client, waiting, ext.Gone())

    assert out["status"] == "gone"


def test_pick_is_broken_not_500_when_resolve_raises(client, waiting):
    out = pick(client, waiting, RuntimeError("홍길동 0001"))

    assert out["status"] == "broken"
    assert "홍길동" not in str(out)


@pytest.mark.parametrize("bad", ["문자열", 42, None, {"chart_no": "1"}])
def test_pick_is_broken_when_resolve_returns_a_non_candidate(client, waiting, bad):
    out = pick(client, waiting, bad)

    assert out["status"] == "broken"


def test_pick_is_broken_when_candidate_fields_are_not_strings(client, waiting):
    bad = ext.Candidate(chart_no=1, name="홍길동")  # type: ignore[arg-type]

    out = pick(client, waiting, bad)

    assert out["status"] == "broken"


# ── 2. 지목은 쓰지 않는다 ────────────────────────────────────────────────────────


def test_pick_writes_nothing_to_the_database_for_every_status(client, waiting, db_path):
    register(client, "1", "홍길동")
    before = count(db_path, "patient")

    pick(client, waiting, cand("0001", "홍길동"), ref="a")  # found
    pick(client, waiting, cand("0001", "홍길순"), ref="b")  # mismatch
    pick(client, waiting, cand("2", "김철수"), ref="c")  # new
    pick(client, waiting, cand("3", "가", same={"가", "나"}), ref="d")  # ambiguous

    assert count(db_path, "patient") == before == 1
    assert count(db_path, "prescription") == 0


# ── 3. 저장 때 등록 정상 경로 ────────────────────────────────────────────────────


def test_save_with_new_pick_registers_patient_and_prescription_in_canonical_form(client, waiting, db_path):
    pick_id = new_pick_id(client, waiting, chart_no="0001")

    res = save_new(client, pick_id)

    assert res.status_code == 200, res.text
    assert res.json()["prescription"]["patient"]["chart_no"] == "1"
    assert count(db_path, "patient") == 1
    assert count(db_path, "prescription") == 1


def test_save_registers_the_edited_name_not_the_waiting_room_name(client, waiting, db_path):
    pick_id = new_pick_id(client, waiting, name="홍길둥")

    res = save_new(client, pick_id, name="홍길동")

    assert res.status_code == 200, res.text
    with db.connect(db_path) as conn:
        assert conn.execute("SELECT name FROM patient").fetchone()["name"] == "홍길동"


def test_reusing_the_same_pick_id_after_registration_is_422_repick(client, waiting, db_path):
    pick_id = new_pick_id(client, waiting)
    assert save_new(client, pick_id).status_code == 200

    again = save_new(client, pick_id)

    assert again.status_code == 422
    assert REPICK in again.json()["blocking"]
    assert count(db_path, "prescription") == 1


def test_registration_forgets_every_pick_of_that_number(client, waiting):
    first = new_pick_id(client, waiting, chart_no="0001")
    second = pick(client, waiting, cand("1", "홍길동"), ref="r2")["pick_id"]
    assert save_new(client, first).status_code == 200

    res = save_new(client, second)

    assert res.status_code == 422
    assert REPICK in res.json()["blocking"]


# ── 4. 경계 ─────────────────────────────────────────────────────────────────────


def test_blocking_reason_422_does_not_register_the_patient(client, waiting, db_path):
    pick_id = new_pick_id(client, waiting)

    res = save_new(client, pick_id, draft=draft_body(don_to_gram="0"))

    assert res.status_code == 422
    assert res.json()["blocking"]
    assert count(db_path, "patient") == 0
    assert count(db_path, "prescription") == 0


def test_unconfirmed_warning_409_does_not_register_and_confirmed_retry_does(client, waiting, db_path):
    pick_id = new_pick_id(client, waiting)
    dup = draft_body(items=[
        {"herb_name": "황기", "processing": "", "don": "3"},
        {"herb_name": "황기", "processing": "", "don": "3"},
    ])

    first = save_new(client, pick_id, draft=dup)

    assert first.status_code == 409
    assert count(db_path, "patient") == 0
    retry = save_new(client, pick_id, draft=dup, confirm_warnings=True)
    assert retry.status_code == 200, retry.text
    assert count(db_path, "patient") == 1


@pytest.mark.parametrize("pick_id", ["no-such-pick-id", "x"])
def test_unknown_pick_id_is_422_repick_and_registers_nothing(client, db_path, pick_id):
    res = save_new(client, pick_id)

    assert res.status_code == 422
    assert res.json()["blocking"] == [REPICK]
    assert count(db_path, "patient") == 0


def test_expired_pick_id_is_422_repick(client, waiting, db_path):
    pick_id = new_pick_id(client, waiting)
    book = client.app.state.ext.picks
    for record in book._picks.values():  # 12시간 넘게 쓰지 않은 상태로 만든다
        record.touched -= exthost.IDLE_TTL + 1

    res = save_new(client, pick_id)

    assert res.status_code == 422
    assert res.json()["blocking"] == [REPICK]
    assert count(db_path, "patient") == 0


def test_patient_id_and_new_patient_together_is_422_and_registers_nothing(client, waiting, db_path):
    pid = register(client, "7", "김철수")
    pick_id = new_pick_id(client, waiting)

    res = save_new(client, pick_id, patient_id=pid)

    assert res.status_code == 422
    assert count(db_path, "patient") == 1
    assert count(db_path, "prescription") == 0


def test_neither_patient_id_nor_new_patient_is_422(client, db_path):
    res = client.post(SAVE_URL, json={"draft": draft_body()}, headers=HEADERS)

    assert res.status_code == 422
    assert count(db_path, "prescription") == 0


def test_new_patient_with_prescription_id_is_422_and_registers_nothing(client, waiting, db_path):
    pid = register(client, "7", "김철수")
    rid = client.post(SAVE_URL, json={"patient_id": pid, "draft": draft_body()}, headers=HEADERS).json()[
        "prescription"
    ]["id"]
    pick_id = new_pick_id(client, waiting)

    res = save_new(client, pick_id, prescription_id=rid)

    assert res.status_code == 422
    assert count(db_path, "patient") == 1
    assert count(db_path, "prescription") == 1


@pytest.mark.parametrize("name", ["", "   "])
def test_blank_name_is_422_with_name_field_and_nothing_is_written(client, waiting, db_path, name):
    pick_id = new_pick_id(client, waiting)

    res = save_new(client, pick_id, name=name)

    assert res.status_code == 422
    assert res.json()["field"] == "name"
    assert count(db_path, "prescription") == 0
    assert count(db_path, "patient") == 0


def test_blank_name_rejection_keeps_the_pick_usable_for_a_corrected_retry(client, waiting, db_path):
    pick_id = new_pick_id(client, waiting)
    assert save_new(client, pick_id, name="").status_code == 422

    res = save_new(client, pick_id, name="홍길동")

    assert res.status_code == 200, res.text
    assert count(db_path, "patient") == 1


def test_number_registered_with_same_name_after_pick_saves_to_that_patient(client, waiting, db_path):
    pick_id = new_pick_id(client, waiting, chart_no="0001", name="홍길동")
    pid = register(client, "1", "홍길동")

    res = save_new(client, pick_id, name="홍길동")

    assert res.status_code == 200, res.text
    assert res.json()["prescription"]["patient"]["id"] == pid
    assert count(db_path, "patient") == 1
    assert count(db_path, "prescription") == 1


def test_number_registered_with_other_name_after_pick_is_422_and_saves_nothing(client, waiting, db_path):
    pick_id = new_pick_id(client, waiting, chart_no="0001", name="홍길동")
    register(client, "1", "김철수")

    res = save_new(client, pick_id, name="홍길동")

    assert res.status_code == 422
    assert prescriptions.TAKEN_BY_OTHER_NAME in res.json()["blocking"]
    assert count(db_path, "patient") == 1
    assert count(db_path, "prescription") == 0


def test_insert_failure_rolls_back_the_patient_registration_too(
    client, waiting, db_path, monkeypatch
):
    pick_id = new_pick_id(client, waiting)

    def boom(*args, **kwargs):
        raise RuntimeError("insert failed")

    monkeypatch.setattr(prescriptions, "_insert_new", boom)

    with pytest.raises(RuntimeError):
        save_new(client, pick_id)

    assert count(db_path, "patient") == 0
    assert count(db_path, "prescription") == 0


# ── 5. PickBook ─────────────────────────────────────────────────────────────────


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_pick_expires_after_more_than_twelve_hours_idle():
    clock = Clock()
    book = exthost.PickBook(clock=clock)
    pick_id = book.record("1", "홍길동", "sample")

    clock.now += exthost.IDLE_TTL  # 딱 12시간은 남는다
    assert book.get(pick_id) is not None
    clock.now += exthost.IDLE_TTL + 1

    assert book.get(pick_id) is None


def test_get_refreshes_the_idle_timer():
    clock = Clock()
    book = exthost.PickBook(clock=clock)
    pick_id = book.record("1", "홍길동", "sample")

    clock.now += exthost.IDLE_TTL - 1
    assert book.get(pick_id) is not None  # 시각 갱신
    clock.now += exthost.IDLE_TTL - 1

    assert book.get(pick_id) is not None


def test_get_returns_the_recorded_values():
    book = exthost.PickBook(clock=Clock())
    pick_id = book.record("1", "홍길동", "sample")

    pick_row = book.get(pick_id)

    assert (pick_row.chart_no, pick_row.name, pick_row.ext_id) == ("1", "홍길동", "sample")
    assert book.get("unknown") is None


def test_forget_chart_removes_every_record_of_that_number_only():
    book = exthost.PickBook(clock=Clock())
    a = book.record("1", "홍길동", "sample")
    b = book.record("1", "홍길순", "sample")
    other = book.record("2", "김철수", "sample")

    book.forget_chart("1")

    assert book.get(a) is None and book.get(b) is None
    assert book.get(other) is not None
