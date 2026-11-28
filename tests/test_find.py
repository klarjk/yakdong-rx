"""처방 찾기·찾기 결과 줄 서식 저장(ADR-009) — HTTP 왕복. 가짜 값만 쓴다."""
from __future__ import annotations

import dataclasses
import logging
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from yakdong_rx import app as app_module
from yakdong_rx import db, prescriptions, rules, settings, userformula

TOKEN = "test-token-0123456789"
HEADERS = {"x-yakdong-token": TOKEN, "sec-fetch-site": "same-origin"}
FIND = "/api/prescription/find"
FROM_RX = "/api/formula/user/from-prescription"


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


def post(client, path, body):
    return client.post(path, json=body, headers=HEADERS)


def get(client, path, **params):
    return client.get(path, params=params, headers=HEADERS)


def register(client, chart_no="0001", name="홍길동") -> int:
    response = post(client, "/api/patients", {"chart_no": chart_no, "name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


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


def save_rx(client, pid, formula_name="가짜탕", date="2026.1.5", herbs=("황기", "감초"), dons=None, **extra) -> int:
    dons = dons or ["1"] * len(herbs)
    items = [{"herb_name": h, "processing": "", "don": d} for h, d in zip(herbs, dons)]
    draft = draft_body(formula_name=formula_name, pres_date=date, items=items, **extra)
    response = post(client, "/api/prescription", {"patient_id": pid, "draft": draft})
    assert response.status_code == 200, response.text
    return response.json()["prescription"]["id"]


def query(db_path, sql, params=()):
    with db.connect(db_path) as conn:
        return conn.execute(sql, params).fetchall()


def found(client, q="", start="", end=""):
    return get(client, FIND, q=q, start=start, end=end)


def ids(response) -> list[int]:
    assert response.status_code == 200, response.text
    return [row["id"] for row in response.json()["rows"]]


# ── 1. 낱말 일치 ─────────────────────────────────────────────────────────────


def test_find_matches_formula_name_substring(client):
    pid = register(client)
    hit = save_rx(client, pid, formula_name="가짜보중탕")
    save_rx(client, pid, formula_name="다른탕")

    assert ids(found(client, q="보중")) == [hit]


def test_find_matches_herb_name_substring(client):
    pid = register(client)
    hit = save_rx(client, pid, formula_name="가짜탕", herbs=("가짜당귀", "감초"))
    save_rx(client, pid, formula_name="다른탕", herbs=("황기",))

    assert ids(found(client, q="짜당귀")) == [hit]


def test_find_requires_every_word_in_name_or_some_herb_and_drops_single_word_matches(client):
    pid = register(client)
    both = save_rx(client, pid, formula_name="가짜탕", herbs=("황기", "감초"))  # 약재 둘이 각각 낱말 하나씩
    name_and_herb = save_rx(client, pid, formula_name="보중탕", herbs=("감초",))
    save_rx(client, pid, formula_name="다른탕", herbs=("황기",))  # 한 낱말만 맞음

    assert set(ids(found(client, q="황기 감초"))) == {both}
    assert set(ids(found(client, q="보중 감초"))) == {name_and_herb}


# ── 2. 삭제 ──────────────────────────────────────────────────────────────────


def test_deleted_prescription_is_excluded(client):
    pid = register(client)
    kept = save_rx(client, pid, formula_name="가짜탕")
    gone = save_rx(client, pid, formula_name="가짜탕")
    assert post(client, f"/api/prescription/{gone}/delete", {"patient_id": pid}).status_code == 200

    assert ids(found(client, q="가짜탕")) == [kept]


# ── 3. 기간 ──────────────────────────────────────────────────────────────────


def _three_days(client):
    pid = register(client)
    return {
        "before": save_rx(client, pid, date="2026.1.4"),
        "start": save_rx(client, pid, date="2026.1.5"),
        "after": save_rx(client, pid, date="2026.1.6"),
    }


def test_period_includes_both_boundary_days_and_excludes_neighbours(client):
    rx = _three_days(client)

    result = ids(found(client, start="2026.1.5", end="2026.1.5"))

    assert result == [rx["start"]]


def test_period_with_start_only(client):
    rx = _three_days(client)

    assert ids(found(client, start="2026.1.5")) == [rx["after"], rx["start"]]


def test_period_with_end_only(client):
    rx = _three_days(client)

    assert ids(found(client, end="2026.1.5")) == [rx["start"], rx["before"]]


@pytest.mark.parametrize("start,end", [("2026.1.5", "2026.1.5"), ("260105", "260105"), ("2026-01-05", "2026-1-5")])
def test_period_accepts_dotted_and_compact_input_forms(client, start, end):
    rx = _three_days(client)

    assert ids(found(client, start=start, end=end)) == [rx["start"]]


def test_unreadable_period_is_422_without_echoing_typed_text(client):
    _three_days(client)

    response = found(client, start="가짜글자zzq")

    assert response.status_code == 422
    assert "가짜글자zzq" not in response.text
    assert response.json()["message"]


def test_start_after_end_is_422_without_echoing_typed_text(client):
    _three_days(client)

    response = found(client, start="2026.1.6", end="2026.1.5")

    assert response.status_code == 422
    assert "2026.1.6" not in response.text and "2026.1.5" not in response.text


def test_period_alone_with_blank_query_lists_everything_in_it_newest_first(client):
    rx = _three_days(client)

    assert ids(found(client, q="  ", start="2026.1.1", end="2026.12.31")) == [
        rx["after"], rx["start"], rx["before"],
    ]


def test_blank_query_and_blank_period_returns_nothing(client):
    _three_days(client)

    response = found(client)

    assert response.status_code == 200
    assert response.json()["rows"] == [] and response.json()["more"] is False


# ── 4. 정렬·상한 ─────────────────────────────────────────────────────────────


def test_order_is_latest_date_first_then_larger_id_first(client):
    pid = register(client)
    old = save_rx(client, pid, date="2026.1.3")
    same_a = save_rx(client, pid, date="2026.1.9")
    new = save_rx(client, pid, date="2026.2.1")
    same_b = save_rx(client, pid, date="2026.1.9")

    assert ids(found(client, q="가짜탕")) == [new, same_b, same_a, old]


def _insert_n(client, n):
    pid = register(client)
    return [save_rx(client, pid, date=f"2026.1.{i + 1}") for i in range(n)]


def test_more_is_false_when_exactly_limit_rows_match(client, db_path):
    _insert_n(client, 2)

    with db.connect(db_path) as conn:
        result = prescriptions.find(conn, "가짜탕", "", "", limit=2)

    assert len(result.rows) == 2 and result.more is False


def test_more_is_true_and_rows_are_cut_when_over_limit(client, db_path):
    made = _insert_n(client, 3)

    with db.connect(db_path) as conn:
        result = prescriptions.find(conn, "가짜탕", "", "", limit=2)

    assert [r.id for r in result.rows] == [made[2], made[1]]
    assert result.more is True


# ── 5. LIKE 특수문자 ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("wild", ["%", "_", "100%", "가_탕"])
def test_like_wildcards_in_query_do_not_match_everything(client, wild):
    pid = register(client)
    save_rx(client, pid, formula_name="가짜탕")
    save_rx(client, pid, formula_name="다른탕")

    assert ids(found(client, q=wild)) == []


def test_literal_percent_in_formula_name_is_found_literally(client):
    pid = register(client)
    hit = save_rx(client, pid, formula_name="가짜50%탕")
    save_rx(client, pid, formula_name="가짜탕")

    assert ids(found(client, q="50%")) == [hit]


# ── 6. 응답 칸 ───────────────────────────────────────────────────────────────


def test_response_row_shape(client):
    pid = register(client, chart_no="0001", name="홍길동")
    rid = save_rx(client, pid, formula_name="가짜탕", date="2026.1.5")

    body = found(client, q="가짜탕", start="2026.1.5", end="2026.1.5").json()

    row = body["rows"][0]
    assert row["id"] == rid
    # 차트번호는 앞 0을 뺀 정본이다(textnorm.chart_no).
    assert row["patient"] == {"id": pid, "chart_no": "1", "name": "홍길동"}
    assert row["chub_count"] == "2"
    assert row["date"] == "2026.1.5"
    assert row["formula_name"] == "가짜탕"
    assert row["imported_original"] is False
    assert body["period"] == {"start": "2026.1.5", "end": "2026.1.5"}
    assert body["more"] is False


def test_period_is_none_when_not_given(client):
    pid = register(client)
    save_rx(client, pid)

    assert found(client, q="가짜탕").json()["period"] == {"start": None, "end": None}


# ── 7. 로그 ──────────────────────────────────────────────────────────────────


def test_find_and_save_requests_leave_no_query_text_in_logs(client, caplog):
    pid = register(client)
    rid = save_rx(client, pid, formula_name="고유가짜처방명", herbs=("고유가짜약재", "감초"))
    caplog.set_level(logging.DEBUG)

    found(client, q="고유가짜약재 고유가짜처방명")
    post(client, FROM_RX, {"prescription_id": rid, "formula_name": "고유가짜서식이름"})

    assert "고유가짜" not in caplog.text


# ── 8. 찾기 결과 줄 서식 저장 ────────────────────────────────────────────────


def test_from_prescription_saves_formula_with_requested_name_and_ledger_values(client):
    pid = register(client)
    rid = save_rx(client, pid, formula_name="장부처방명", dons=("3.75", "1"))

    response = post(client, FROM_RX, {"prescription_id": rid, "formula_name": "내서식이름"})

    assert response.status_code == 200, response.text
    assert response.json()["formula_name"] == "내서식이름" and response.json()["replaced"] is False
    applied = get(client, f"/api/formula/user/{response.json()['id']}").json()
    assert applied["formula_name"] == "내서식이름"
    assert applied["chub_count"] == "2"
    assert [(i["herb_name"], i["don"]) for i in applied["items"]] == [("황기", "3.75"), ("감초", "1")]


def test_from_prescription_recomputes_gram_instead_of_copying_ledger_gram(client, db_path):
    pid = register(client)
    rid = save_rx(client, pid, dons=("3.75", "1"))
    with db.connect(db_path) as conn:
        conn.execute("UPDATE prescription_item SET gram = 9999 WHERE prescription_id = ?", (rid,))
        conn.commit()
        snapshot = settings.load_snapshot(conn)
    expected = rules.compute(
        {"chub_count": "2", "dose_cc": "100", "po_count": "3", "don_to_gram": "4",
         "don_1": "3.75", "don_2": "1"},
        snapshot,
    ).raw_grams

    response = post(client, FROM_RX, {"prescription_id": rid, "formula_name": "재계산서식"})

    assert response.status_code == 200, response.text
    grams = [r["gram"] for r in query(
        db_path, "SELECT gram FROM user_formula_item WHERE formula_id = ? ORDER BY item_no",
        (response.json()["id"],),
    )]
    assert query(db_path, "SELECT gram FROM prescription_item WHERE prescription_id = ?", (rid,))[0]["gram"] == 9999
    assert grams == pytest.approx(list(expected)[:2])
    assert 9999 not in grams


def test_from_prescription_same_name_is_409_and_overwrite_replaces(client):
    pid = register(client)
    rid = save_rx(client, pid)
    first = post(client, FROM_RX, {"prescription_id": rid, "formula_name": "같은이름"})

    second = post(client, FROM_RX, {"prescription_id": rid, "formula_name": "같은이름"})
    third = post(client, FROM_RX, {"prescription_id": rid, "formula_name": "같은이름", "overwrite": True})

    assert first.status_code == 200
    assert second.status_code == 409
    assert third.status_code == 200 and third.json()["replaced"] is True


def test_from_prescription_blank_name_is_422_with_exact_reason(client):
    pid = register(client)
    rid = save_rx(client, pid)

    response = post(client, FROM_RX, {"prescription_id": rid, "formula_name": "   "})

    assert response.status_code == 422
    assert response.json()["blocking"] == ["서식 이름이 비어 있습니다."]


def test_from_prescription_41_char_name_is_422_too_long(client):
    pid = register(client)
    rid = save_rx(client, pid)

    response = post(client, FROM_RX, {"prescription_id": rid, "formula_name": "가" * 41})

    assert response.status_code == 422
    assert "서식 이름이 너무 깁니다 — 40자 이내로 줄여 주세요." in response.json()["blocking"]


def test_from_prescription_40_char_name_is_accepted(client):
    pid = register(client)
    rid = save_rx(client, pid)

    response = post(client, FROM_RX, {"prescription_id": rid, "formula_name": "가" * 40})

    assert response.status_code == 200, response.text


def test_from_prescription_deleted_or_unknown_prescription_is_404(client):
    pid = register(client)
    rid = save_rx(client, pid)
    post(client, f"/api/prescription/{rid}/delete", {"patient_id": pid})

    deleted = post(client, FROM_RX, {"prescription_id": rid, "formula_name": "서식"})
    unknown = post(client, FROM_RX, {"prescription_id": 99999, "formula_name": "서식"})

    assert deleted.status_code == 404
    assert unknown.status_code == 404


# ── 9. caution_kept ──────────────────────────────────────────────────────────


def _load(db_path, rid):
    with db.connect(db_path) as conn:
        return prescriptions.load(conn, rid)


def test_from_prescription_keeps_caution_when_imported_original(client, db_path):
    pid = register(client)
    rid = save_rx(client, pid, caution_tags=["alcohol"])
    loaded = dataclasses.replace(_load(db_path, rid), imported_original=True)

    draft = userformula.from_prescription(loaded, "서식")

    assert draft.caution_kept is True


def test_from_prescription_copies_caution_tags_when_not_imported(client, db_path):
    pid = register(client)
    rid = save_rx(client, pid, caution_tags=["alcohol"])
    loaded = _load(db_path, rid)

    draft = userformula.from_prescription(loaded, "서식")

    assert loaded.imported_original is False
    assert draft.caution_kept is False
    assert tuple(draft.caution_tags) == ("alcohol",)
    assert draft.formula_name == "서식"


def test_imported_original_prescription_flows_through_find_and_saves_caution_kept(client, db_path):
    pid = register(client)
    rid = save_rx(client, pid, formula_name="가져온탕")
    with db.connect(db_path) as conn:
        conn.execute("UPDATE prescription SET import_batch = 'batch-1' WHERE id = ?", (rid,))
        conn.commit()

    row = found(client, q="가져온탕").json()["rows"][0]
    response = post(client, FROM_RX, {"prescription_id": rid, "formula_name": "가져온서식"})

    assert row["imported_original"] is True
    assert response.status_code == 200, response.text
    saved = query(db_path, "SELECT caution_kept, caution_tags FROM user_formula WHERE id = ?",
                  (response.json()["id"],))[0]
    assert (saved["caution_kept"], saved["caution_tags"]) == (1, "")
