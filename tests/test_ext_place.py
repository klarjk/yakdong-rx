"""발행 위치 자리(서버) 시험 — 004-N4. ADR-004 결정 12-10.

흉내 확장만 쓴다. 아이디·문구·환자 값은 명백한 가짜다(차트번호 0001·이름 홍길동).
"""
from __future__ import annotations

import logging
import os
import time
import unicodedata
from datetime import date
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from yakdong_rx import app as app_module
from yakdong_rx import config, db, opener, publish, routes_rx, settings
from yakdong_rx import extension as ext

TOKEN = "test-token-0123456789"
AUTH = {"x-yakdong-token": TOKEN, "sec-fetch-site": "same-origin"}
CHANGED_MSG = "처방이 바뀌었습니다"
PREFIX = "발행 위치를 정하지 못해 발행하지 않았습니다 — "


# ── 도구 ────────────────────────────────────────────────────────────────────────


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "rx.db"


@pytest.fixture
def make_client(tmp_path: Path, boot_settings, db_path: Path):
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    boot_settings({"db_path": str(db_path), "backup_dir": str(backup_dir)})
    clients: list[TestClient] = []

    def make(*extensions) -> TestClient:
        application = app_module.create_app(web_dir=None, extensions=list(extensions))
        application.state.api_token = TOKEN
        client = TestClient(application, base_url="http://127.0.0.1")
        client.__enter__()
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.__exit__(None, None, None)


@pytest.fixture
def store(tmp_path: Path) -> Path:
    folder = tmp_path / "보관"
    folder.mkdir()
    return folder


@pytest.fixture
def opened(monkeypatch) -> list[Path]:
    calls: list[Path] = []
    monkeypatch.setattr(opener, "open_path", lambda path: calls.append(path))
    return calls


def _set_store(db_path: Path, folder: Path | None) -> None:
    with db.connect(db_path) as conn:
        settings.save_settings(conn, {"export_dir": None if folder is None else str(folder)})


def _ext(place=None, *, ext_id: str = "sample") -> ext.Extension:
    pub = None if place is None else ext.PublishPlace(place=place)
    return ext.Extension(id=ext_id, title="예시 확장", api_version=ext.API_VERSION, place=pub)


def _fixed(folder="0001 홍길동", stem="20260105 홍길동", **kw):
    return lambda req: ext.Placement(folder=folder, stem=stem, **kw)


def _save_rx(client: TestClient) -> int:
    res = client.post("/api/patients", json={"chart_no": "0001", "name": "홍길동"}, headers=AUTH)
    assert res.status_code == 201, res.text
    body = {
        "patient_id": res.json()["id"],
        "draft": {
            "pres_date": "2026.1.5",
            "chub_count": "2",
            "dose_cc": "100",
            "po_count": "3",
            "don_to_gram": "4",
            "items": [{"herb_name": "황기", "processing": "", "don": "3.75"}],
            "liquid": {"liquid_source": "auto"},
        },
    }
    saved = client.post("/api/prescription", json=body, headers=AUTH)
    assert saved.status_code == 200, saved.text
    return saved.json()["prescription"]["id"]


def _export(client: TestClient, rid: int):
    return client.post(f"/api/prescription/{rid}/export", json={}, headers=AUTH)


def _ledger(db_path: Path, rid: int):
    with db.connect(db_path) as conn:
        return conn.execute("SELECT exported_file FROM prescription WHERE id = ?", (rid,)).fetchone()[
            "exported_file"
        ]


def _tree(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


def _setup(make_client, db_path, store, place):
    client = make_client(_ext(place))
    _set_store(db_path, store)
    return client, _save_rx(client)


def _assert_refused_unchanged(res, store: Path, before: list[str], db_path: Path, rid: int, reason=None):
    assert res.status_code == 409, res.text
    message = res.json()["message"]
    assert message.startswith(PREFIX) or reason is not None
    if reason:
        assert reason in message
    assert _tree(store) == before
    assert _ledger(db_path, rid) is None


# ── 1. 확장 없는 앱 ─────────────────────────────────────────────────────────────


def test_slots_place_is_null_without_extension(make_client):
    client = make_client()

    assert client.get("/api/ext/slots", headers=AUTH).json()["place"] is None


def test_export_without_extension_places_directly_under_store_with_dash2_overlap(
    make_client, db_path, store, opened
):
    client = make_client()
    _set_store(db_path, store)
    rid = _save_rx(client)

    first = _export(client, rid).json()["file_name"]
    second = _export(client, rid).json()["file_name"]

    assert (store / first).is_file() and (store / second).is_file()
    assert second == first.replace(".xlsx", "-2.xlsx")
    assert [p for p in store.iterdir() if p.is_dir()] == []


def test_slots_place_reports_extension_id_and_title(make_client):
    client = make_client(_ext(_fixed()))

    assert client.get("/api/ext/slots", headers=AUTH).json()["place"] == {
        "ext_id": "sample",
        "title": "예시 확장",
    }


# ── 2. J3·J4 정상 경로 ──────────────────────────────────────────────────────────


def test_j3_export_creates_patient_folder_and_names_file_with_prescription_date(
    make_client, db_path, store, opened
):
    seen: list[ext.PlaceRequest] = []

    def place(req):
        seen.append(req)
        return ext.Placement(folder=f"{req.chart_no} {req.name}", stem=f"{req.pres_date:%Y%m%d} {req.name}")

    client, rid = _setup(make_client, db_path, store, place)

    res = _export(client, rid)

    assert res.status_code == 200, res.text
    target = store / "1 홍길동" / "20260105 홍길동.xlsx"
    assert target.is_file()
    assert res.json()["file_name"] == "20260105 홍길동.xlsx"
    assert (seen[0].chart_no, seen[0].name, seen[0].pres_date) == ("1", "홍길동", date(2026, 1, 5))
    assert _ledger(db_path, rid) == str(target)
    assert opened == [target]


def test_j4_same_day_reexport_makes_numbered_new_file_and_keeps_old(make_client, db_path, store, opened):
    client, rid = _setup(make_client, db_path, store, _fixed())

    first = _export(client, rid)
    old_bytes = (store / "0001 홍길동" / "20260105 홍길동.xlsx").read_bytes()
    second = _export(client, rid)

    assert first.json()["file_name"] == "20260105 홍길동.xlsx"
    assert second.status_code == 200, second.text
    assert second.json()["file_name"] == "20260105 홍길동-2.xlsx"
    assert (store / "0001 홍길동" / "20260105 홍길동.xlsx").read_bytes() == old_bytes
    assert _ledger(db_path, rid) == str(store / "0001 홍길동" / "20260105 홍길동-2.xlsx")


def test_existing_file_with_same_name_is_not_overwritten(make_client, db_path, store, opened):
    (store / "0001 홍길동").mkdir()
    keep = store / "0001 홍길동" / "20260105 홍길동.xlsx"
    keep.write_bytes(b"keep")
    client, rid = _setup(make_client, db_path, store, _fixed())

    res = _export(client, rid)

    assert res.status_code == 200
    assert keep.read_bytes() == b"keep"
    assert res.json()["file_name"] == "20260105 홍길동-2.xlsx"


def test_suffix_order_from_1_to_3_then_refuses_when_used_up(make_client, db_path, store, opened):
    client, rid = _setup(make_client, db_path, store, _fixed(suffix_from=1, suffix_max=3))

    names = [_export(client, rid).json()["file_name"] for _ in range(4)]
    last = _export(client, rid)

    assert names == [
        "20260105 홍길동.xlsx",
        "20260105 홍길동-1.xlsx",
        "20260105 홍길동-2.xlsx",
        "20260105 홍길동-3.xlsx",
    ]
    assert last.status_code == 409
    assert len(list((store / "0001 홍길동").iterdir())) == 4


# ── 3. existing_folders ─────────────────────────────────────────────────────────


def test_existing_folders_gives_only_folders_without_dot_names_sorted_nfc(make_client, db_path, store, opened):
    for name in ["다", "가", ".숨김", "나"]:
        (store / name).mkdir()
    (store / "파일.txt").write_text("x")
    got: list[tuple[str, ...]] = []

    def place(req):
        got.append(req.existing_folders())
        return ext.Placement(folder="새", stem="s")

    client, rid = _setup(make_client, db_path, store, place)

    assert _export(client, rid).status_code == 200
    assert got == [("가", "나", "다")]


# ── 4. 이름 거절 ────────────────────────────────────────────────────────────────

BAD_FOLDERS = [
    "..", "a/b", "a\\b", "C:", "/abs/path", "CON", "com1.x", "name.", "name ", ".hidden", "a\x00b",
    "가" * 101, "",
]


@pytest.mark.parametrize("folder", BAD_FOLDERS)
def test_bad_folder_name_is_409_and_nothing_changes(make_client, db_path, store, opened, folder):
    client, rid = _setup(make_client, db_path, store, _fixed(folder=folder))
    before = _tree(store)

    res = _export(client, rid)

    _assert_refused_unchanged(res, store, before, db_path, rid)
    assert opened == []


@pytest.mark.parametrize("stem", ["..", "a/b", "a\\b", "C:", "CON", "com1.x", "n.", "n ", ".h", "a\x00b", "가" * 101, ""])
def test_bad_stem_is_409_and_nothing_changes(make_client, db_path, store, opened, stem):
    client, rid = _setup(make_client, db_path, store, _fixed(stem=stem))
    before = _tree(store)

    res = _export(client, rid)

    _assert_refused_unchanged(res, store, before, db_path, rid)


@pytest.mark.parametrize(("first", "last"), [(0, 3), (3, 2), (1, 1000), (-1, 5), (True, 5)])
def test_bad_suffix_range_is_409_and_nothing_changes(make_client, db_path, store, opened, first, last):
    client, rid = _setup(make_client, db_path, store, _fixed(suffix_from=first, suffix_max=last))
    before = _tree(store)

    _assert_refused_unchanged(_export(client, rid), store, before, db_path, rid)


def test_symlink_subfolder_pointing_outside_store_is_refused(make_client, db_path, store, tmp_path, opened):
    outside = tmp_path / "바깥"
    outside.mkdir()
    (store / "0001 홍길동").symlink_to(outside, target_is_directory=True)
    client, rid = _setup(make_client, db_path, store, _fixed())

    res = _export(client, rid)

    assert res.status_code == 409
    assert list(outside.iterdir()) == []
    assert _ledger(db_path, rid) is None


def test_missing_store_creates_no_folder(make_client, db_path, tmp_path, opened):
    gone = tmp_path / "없는저장폴더"
    gone.mkdir()
    client = make_client(_ext(_fixed()))
    _set_store(db_path, gone)
    gone.rmdir()  # 설정한 뒤 외장 디스크가 빠진 경우
    rid = _save_rx(client)

    res = _export(client, rid)

    assert res.status_code == 409
    assert not gone.exists()
    assert _ledger(db_path, rid) is None


# ── 5. 확장 실패 ────────────────────────────────────────────────────────────────


def _raises(req):
    raise RuntimeError("boom 홍길동")


def _slow(req):
    time.sleep(0.5)
    return ext.Placement(folder="f", stem="s")


@pytest.mark.parametrize(
    "place",
    [
        _raises,
        _slow,
        lambda req: "문자열",
        lambda req: None,
        lambda req: ext.PlaceRefused(message=""),
        lambda req: ext.PlaceRefused(message="가" * 81),
    ],
    ids=["exception", "timeout", "string", "none", "empty-refusal", "long-refusal"],
)
def test_extension_failure_is_409_and_nothing_changes(
    make_client, db_path, store, opened, monkeypatch, place
):
    monkeypatch.setattr(routes_rx, "PLACE_TIMEOUT", 0.1)
    client, rid = _setup(make_client, db_path, store, place)
    before = _tree(store)

    res = _export(client, rid)

    _assert_refused_unchanged(res, store, before, db_path, rid)
    assert opened == []


def test_place_refused_message_reaches_response_and_nothing_changes(make_client, db_path, store, opened):
    client, rid = _setup(
        make_client, db_path, store, lambda req: ext.PlaceRefused(message="기존 폴더가 둘이라 고를 수 없습니다")
    )
    before = _tree(store)

    res = _export(client, rid)

    assert res.status_code == 409
    assert res.json()["message"] == PREFIX + "기존 폴더가 둘이라 고를 수 없습니다"
    assert _tree(store) == before and _ledger(db_path, rid) is None


def test_prescription_changed_after_place_is_refused(make_client, db_path, store, opened):
    def place(req):
        with db.connect(db_path) as conn:
            conn.execute("UPDATE prescription SET patient_name = '김철수'")
            conn.commit()
        return ext.Placement(folder="f", stem="s")

    client, rid = _setup(make_client, db_path, store, place)
    before = _tree(store)

    res = _export(client, rid)

    assert res.status_code == 409
    assert CHANGED_MSG in res.json()["message"]
    assert _tree(store) == before and _ledger(db_path, rid) is None


def test_existing_folders_read_failure_is_409_not_empty_list(make_client, db_path, store, tmp_path, opened):
    import shutil

    def place(req):
        shutil.rmtree(store)
        return ext.Placement(folder="f", stem=f"s{len(req.existing_folders())}")  # 예외가 그대로 올라와야 한다

    client, rid = _setup(make_client, db_path, store, place)

    res = _export(client, rid)

    assert res.status_code == 409
    assert "폴더 목록을 읽지 못했습니다" in res.json()["message"]
    assert not store.exists()
    assert _ledger(db_path, rid) is None


def test_placement_after_swallowed_folder_list_failure_is_refused(make_client, db_path, store, opened):
    """확장이 목록 읽기 예외를 삼키고 자리를 내도 발행하지 않는다(결정 12-3) — 코드 리뷰 처분."""

    def place(req):
        try:
            req.existing_folders()
        except OSError:
            pass
        return ext.Placement(folder="f", stem="s")

    client, rid = _setup(make_client, db_path, store, place)
    import shutil

    shutil.rmtree(store)

    res = _export(client, rid)

    assert res.status_code == 409
    assert "폴더 목록을 읽지 못했습니다" in res.json()["message"]
    assert not store.exists()
    assert _ledger(db_path, rid) is None


def test_file_with_same_name_blocks_subfolder_creation(make_client, db_path, store, opened):
    (store / "0001 홍길동").write_text("파일")
    client, rid = _setup(make_client, db_path, store, _fixed())

    res = _export(client, rid)

    assert res.status_code == 409
    assert "발행 폴더를 만들지 못했습니다" in res.json()["message"]
    assert (store / "0001 홍길동").is_file()
    assert _ledger(db_path, rid) is None


def test_decomposed_existing_folder_is_reused_without_second_folder(make_client, db_path, store, opened):
    nfd = unicodedata.normalize("NFD", "0001 홍길동")
    (store / nfd).mkdir()
    client, rid = _setup(make_client, db_path, store, _fixed(folder="0001 홍길동"))

    res = _export(client, rid)

    assert res.status_code == 200, res.text
    assert len(os.listdir(store)) == 1
    assert (store / nfd / "20260105 홍길동.xlsx").is_file()


# ── 6. 기본 자리·장부·열기 ──────────────────────────────────────────────────────


def test_empty_store_setting_uses_default_dir_and_warns(make_client, db_path, tmp_path, monkeypatch, opened):
    default = tmp_path / "기본자리"
    monkeypatch.setattr(config, "DEFAULT_EXPORT_DIR", default)
    client = make_client(_ext(_fixed()))
    _set_store(db_path, None)
    rid = _save_rx(client)

    res = _export(client, rid)

    assert res.status_code == 200, res.text
    assert (default / "0001 홍길동" / "20260105 홍길동.xlsx").is_file()
    assert publish.DEFAULT_DIR_WARNING in res.json()["warnings"]


def test_store_set_gives_no_default_dir_warning(make_client, db_path, store, opened):
    client, rid = _setup(make_client, db_path, store, _fixed())

    assert publish.DEFAULT_DIR_WARNING not in _export(client, rid).json()["warnings"]


def test_ledger_and_open_path_include_subfolder_but_response_has_file_name_only(
    make_client, db_path, store, opened
):
    client, rid = _setup(make_client, db_path, store, _fixed())

    res = _export(client, rid)

    target = store / "0001 홍길동" / "20260105 홍길동.xlsx"
    assert _ledger(db_path, rid) == str(target)
    assert opened == [target]
    assert res.json()["file_name"] == "20260105 홍길동.xlsx"
    assert "/" not in res.json()["file_name"]


def test_second_place_declaration_is_dropped_and_status_partial(make_client):
    first = _ext(_fixed(), ext_id="sample")
    second = _ext(_fixed(), ext_id="second")

    client = make_client(first, second)

    body = client.get("/api/ext/slots", headers=AUTH).json()
    assert body["place"]["ext_id"] == "sample"
    states = {s["ext_id"]: s["state"] for s in body["status"]}
    assert states["second"] == "partial"


# ── 7. 로그 ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "place",
    [
        _raises,
        _fixed(folder="a/b홍길동"),
        lambda req: ext.PlaceRefused(message="비밀문장홍길동없음"),
        _fixed(folder="0001 홍길동"),
    ],
    ids=["exception", "bad-name", "refused", "success"],
)
def test_logs_carry_no_names_or_refusal_message(make_client, db_path, store, opened, caplog, place):
    client, rid = _setup(make_client, db_path, store, place)
    caplog.set_level(logging.DEBUG)

    _export(client, rid)

    text = caplog.text
    for secret in ("홍길동", "0001 ", "20260105", "비밀문장", "a/b", ".xlsx"):
        assert secret not in text


# ── 8. publish.check_name 단위 ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    ["", ".", "..", ".x", "a/b", "a\\b", "C:", "CON", "con.txt", "com1.x", "LPT9", "x.", "x ", "a\x00b", "가" * 101],
)
def test_check_name_rejects(text):
    assert publish.check_name(text) is not None


@pytest.mark.parametrize("text", ["0001 홍길동", "가" * 100, "a.b", "COM10", unicodedata.normalize("NFD", "홍길동")])
def test_check_name_accepts(text):
    assert publish.check_name(text) is None


def test_check_name_max_len_is_adjustable():
    assert publish.check_name("가" * 101, max_len=110) is None
