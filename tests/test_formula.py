"""처방 서식 API — 내 서식 저장·찾기·얹기·지우기와 기본 서식 얹기. 가짜 값만 쓴다."""
from __future__ import annotations

import unicodedata
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from yakdong_rx import app as app_module
from yakdong_rx import db, rules, settings

TOKEN = "test-token-0123456789"
HEADERS = {"x-yakdong-token": TOKEN, "sec-fetch-site": "same-origin"}


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "rx.db"


@pytest.fixture
def client(tmp_path: Path, boot_settings, db_path: Path):
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    boot_settings({"db_path": str(db_path), "backup_dir": str(backup_dir)})
    application = app_module.create_app(frozen=False, web_dir=tmp_path / "no-build")
    application.state.api_token = TOKEN
    with TestClient(application, base_url="http://127.0.0.1") as test_client:
        yield test_client


def query(db_path, sql, params=()):
    with db.connect(db_path) as conn:
        return conn.execute(sql, params).fetchall()


def execute(db_path, sql, params=()):
    with db.connect(db_path) as conn:
        cur = conn.execute(sql, params)
        conn.commit()
        return cur.lastrowid


def formula(name="보중익기탕", items=None, **overrides) -> dict:
    body = {
        "formula_name": name,
        "formula_source": "",
        "chub_count": "2.0",
        "dose_cc": "100",
        "po_count": "3",
        "don_to_gram": "4",
        "items": items
        if items is not None
        else [
            {"herb_name": "황기", "processing": "", "don": "3.75"},
            {"herb_name": "감초", "processing": "", "don": "1"},
        ],
        "caution_tags": [],
    }
    body.update(overrides)
    return body


def save(client, body, overwrite=False):
    return client.post("/api/formula/user", json={"formula": body, "overwrite": overwrite}, headers=HEADERS)


def search(client, q):
    response = client.get("/api/formula/search", params={"q": q}, headers=HEADERS)
    assert response.status_code == 200, response.text
    return response.json()["candidates"]


def insert_template(db_path, name, caution_tags=None, chub_count=None, formula_source=None, herbs=()):
    tid = execute(
        db_path,
        "INSERT INTO formula_template (formula_name, formula_source, chub_count, caution_tags) VALUES (?, ?, ?, ?)",
        (name, formula_source, chub_count, caution_tags),
    )
    for no, herb in enumerate(herbs, start=1):
        execute(
            db_path,
            "INSERT INTO formula_template_item (template_id, item_no, herb_name, don) VALUES (?, ?, ?, 1)",
            (tid, no, herb),
        )
    return tid


def snapshot(db_path):
    with db.connect(db_path) as conn:
        return settings.load_snapshot(conn)


# -- 1. 왕복 ---------------------------------------------------------------


def test_saved_formula_is_found_and_applied_with_exact_number_strings(client):
    saved = save(client, formula())
    assert saved.status_code == 200, saved.text

    found = search(client, "보중")
    applied = client.get(f"/api/formula/user/{found[0]['id']}", headers=HEADERS)

    assert found[0]["origin"] == "user" and found[0]["formula_name"] == "보중익기탕"
    body = applied.json()
    assert body["items"][0]["don"] == "3.75"  # 3.8이 아니다
    assert body["chub_count"] == "2"
    assert body["don_to_gram"] == "4"
    assert body["formula_source"] is None


# -- 2. 덮어쓰기 -----------------------------------------------------------


def test_same_name_without_overwrite_returns_409_and_keeps_db(client, db_path):
    save(client, formula())

    response = save(client, formula(items=[{"herb_name": "인삼", "processing": "", "don": "2"}]))

    assert response.status_code == 409
    assert [r["herb_name"] for r in query(db_path, "SELECT herb_name FROM user_formula_item")] == ["황기", "감초"]


def test_overwrite_replaces_and_leaves_no_old_item_rows(client, db_path):
    save(client, formula())

    response = save(client, formula(items=[{"herb_name": "인삼", "processing": "", "don": "2"}]), overwrite=True)

    assert response.status_code == 200 and response.json()["replaced"] is True
    assert len(query(db_path, "SELECT id FROM user_formula")) == 1
    assert [r["herb_name"] for r in query(db_path, "SELECT herb_name FROM user_formula_item")] == ["인삼"]


def test_overwrite_failing_midway_rolls_back_and_keeps_old_formula(client, db_path):
    # Arrange — 약재 줄을 넣는 순간 실패하게 한다(옛 서식은 이미 지운 뒤다)
    save(client, formula())
    execute(
        db_path,
        "CREATE TRIGGER fail_item BEFORE INSERT ON user_formula_item "
        "WHEN NEW.herb_name = '인삼' BEGIN SELECT RAISE(ABORT, 'x'); END",
    )

    # Act
    response = save(client, formula(items=[{"herb_name": "인삼", "processing": "", "don": "2"}]), overwrite=True)

    # Assert — 반쪽 저장 없이 옛 서식이 그대로다
    assert response.status_code == 409
    assert len(query(db_path, "SELECT id FROM user_formula")) == 1
    assert [r["herb_name"] for r in query(db_path, "SELECT herb_name FROM user_formula_item")] == ["황기", "감초"]


# -- 3. 서버 재계산 그램 ---------------------------------------------------


def test_stored_grams_match_server_recompute_with_blank_row_between(client, db_path):
    items = [
        {"herb_name": "황기", "processing": "", "don": "3.75"},
        {"herb_name": "", "processing": "", "don": ""},
        {"herb_name": "감초", "processing": "", "don": "1"},
    ]
    expected = rules.compute(
        {"chub_count": "2.0", "dose_cc": "100", "po_count": "3", "don_to_gram": "4",
         "don_1": "3.75", "don_2": "", "don_3": "1"},
        snapshot(db_path),
    ).raw_grams

    assert save(client, formula(items=items)).status_code == 200

    rows = query(db_path, "SELECT herb_name, item_no, gram FROM user_formula_item ORDER BY item_no")
    assert [(r["herb_name"], r["item_no"]) for r in rows] == [("황기", 1), ("감초", 2)]
    assert [r["gram"] for r in rows] == [expected[0], expected[2]]


# -- 4. 막는 사유 ----------------------------------------------------------


@pytest.mark.parametrize(
    "overrides",
    [
        {"formula_name": "  "},
        {"items": []},
        {"chub_count": "abc"},
        {"items": [{"herb_name": f"약{i}", "processing": "", "don": "1"} for i in range(31)]},
    ],
    ids=["empty-name", "no-items", "unreadable-number", "31-rows"],
)
def test_save_blocked_with_422_and_nothing_stored(client, db_path, overrides):
    response = save(client, formula(**overrides))

    assert response.status_code == 422
    assert response.json()["blocking"]
    assert query(db_path, "SELECT id FROM user_formula") == []


# -- 5. 복용주의 NULL 뜻 ---------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(None, None), ("", []), ("coffee,alcohol", ["alcohol", "coffee"])],
    ids=["null-untouched", "empty-clears", "list-order"],
)
def test_template_caution_tags_meaning_is_absorbed(client, db_path, raw, expected):
    tid = insert_template(db_path, "기본서식", caution_tags=raw)

    response = client.get(f"/api/formula/template/{tid}", headers=HEADERS)

    assert response.json()["caution_tags"] == expected


def test_user_formula_empty_caution_is_empty_list_and_unknown_keys_are_dropped(client):
    plain = save(client, formula("서식가")).json()["id"]
    picked = save(client, formula("서식나", caution_tags=["coffee", "bogus", "alcohol"])).json()["id"]

    assert client.get(f"/api/formula/user/{plain}", headers=HEADERS).json()["caution_tags"] == []
    assert client.get(f"/api/formula/user/{picked}", headers=HEADERS).json()["caution_tags"] == ["alcohol", "coffee"]


# -- 6. 기본 서식 빈 칸 ----------------------------------------------------


def test_template_with_blank_chub_and_source_applies_as_null(client, db_path):
    tid = insert_template(db_path, "기본서식", chub_count=None, formula_source=None, herbs=["황기", "감초"])

    body = client.get(f"/api/formula/template/{tid}", headers=HEADERS).json()

    assert body["chub_count"] is None and body["formula_source"] is None
    assert [i["herb_name"] for i in body["items"]] == ["황기", "감초"]


# -- 7. 찾기 ---------------------------------------------------------------


@pytest.mark.parametrize("q", ["", "   "])
def test_blank_query_returns_empty_list(client, db_path, q):
    save(client, formula())
    insert_template(db_path, "기본서식")

    assert search(client, q) == []


def test_percent_and_underscore_queries_do_not_match_everything(client, db_path):
    save(client, formula())
    insert_template(db_path, "기본서식")

    assert search(client, "%") == []
    assert search(client, "_") == []


def test_nfd_query_finds_nfc_stored_name(client):
    save(client, formula("보중익기탕"))

    found = search(client, unicodedata.normalize("NFD", "보중"))

    assert [c["formula_name"] for c in found] == ["보중익기탕"]


def test_prefix_match_comes_before_substring_match(client):
    save(client, formula("가미보중익기탕"))
    save(client, formula("보중익기탕"))

    names = [c["formula_name"] for c in search(client, "보중")]

    assert names == ["보중익기탕", "가미보중익기탕"]


def test_prefix_match_ignores_ascii_case_like_the_search_does(client):
    # 찾기(LIKE)는 영문 대소문자를 무시하므로 접두 판정도 같아야 한다.
    save(client, formula("Abojung"))
    save(client, formula("Bojung"))

    names = [c["formula_name"] for c in search(client, "bo")]

    assert names == ["Bojung", "Abojung"]


def test_user_formula_comes_before_template(client, db_path):
    insert_template(db_path, "보중익기탕")
    save(client, formula("가미보중익기탕"))

    found = search(client, "보중")

    assert [(c["origin"], c["formula_name"]) for c in found] == [
        ("user", "가미보중익기탕"),
        ("template", "보중익기탕"),
    ]


# -- 8. NFD 이름 ----------------------------------------------------------


def test_nfc_name_after_nfd_save_is_treated_as_same_name(client, db_path):
    nfd = unicodedata.normalize("NFD", "보중익기탕")
    assert save(client, formula(nfd)).status_code == 200

    response = save(client, formula(unicodedata.normalize("NFC", "보중익기탕")))

    assert response.status_code == 409
    assert len(query(db_path, "SELECT id FROM user_formula")) == 1


# -- 9. 지우기·없는 번호 ---------------------------------------------------


def test_delete_removes_formula_and_its_item_rows(client, db_path):
    fid = save(client, formula()).json()["id"]

    response = client.post(f"/api/formula/user/{fid}/delete", headers=HEADERS)

    assert response.status_code == 200
    assert query(db_path, "SELECT id FROM user_formula") == []
    assert query(db_path, "SELECT id FROM user_formula_item") == []


def test_unknown_ids_return_404(client):
    assert client.post("/api/formula/user/9999/delete", headers=HEADERS).status_code == 404
    assert client.get("/api/formula/user/9999", headers=HEADERS).status_code == 404
    assert client.get("/api/formula/template/9999", headers=HEADERS).status_code == 404


def test_ids_beyond_sqlite_integer_range_are_422_not_500(client):
    huge = 2**70

    assert client.post(f"/api/formula/user/{huge}/delete", headers=HEADERS).status_code == 422
    assert client.get(f"/api/formula/user/{huge}", headers=HEADERS).status_code == 422
    assert client.get(f"/api/formula/template/{huge}", headers=HEADERS).status_code == 422


# -- 10. 토큰 --------------------------------------------------------------


def test_request_without_token_is_rejected_with_401(client):
    response = client.get("/api/formula/search", params={"q": "보중"})

    assert response.status_code == 401
