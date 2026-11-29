"""처방전·환자 HTTP API — 토큰·출처 검사를 지나는 왕복. 가짜 값만 쓴다."""
from __future__ import annotations

from datetime import date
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
    """임시 DB로 기동한 앱의 `TestClient`. 모든 경로가 `tmp_path` 아래다."""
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


def save_body(patient_id, draft=None, **extra) -> dict:
    return {"patient_id": patient_id, "draft": draft or draft_body(), **extra}


def query(db_path, sql, params=()):
    with db.connect(db_path) as conn:
        return conn.execute(sql, params).fetchall()


# ── 저장 왕복 ────────────────────────────────────────────────────────────────


def test_save_stores_server_recomputed_values_and_returns_form_strings(client, db_path):
    pid = register(client)
    expected = rules.compute(
        {"chub_count": "2", "dose_cc": "100", "po_count": "3", "don_to_gram": "4",
         "don_1": "3.75", "don_2": "1"},
        _snapshot(db_path),
    )

    response = post(client, "/api/prescription", save_body(pid))

    assert response.status_code == 200, response.text
    saved = response.json()["prescription"]
    assert saved["revision"] == 1
    assert saved["patient_no"] == "1" and saved["patient_name"] == "홍길동"
    assert saved["draft"]["items"][0]["don"] == "3.75"  # 3.8이 아니다
    assert saved["draft"]["don_to_gram"] == "4"
    row = query(db_path, "SELECT * FROM prescription")[0]
    assert row["total_herb_g"] == expected.raw_total_herb_g
    assert row["total_liquid_cc"] == expected.raw_total_liquid_cc_1
    assert row["total_liquid2_cc"] == expected.raw_total_liquid_cc_2
    assert row["total_liquid_source"] == "auto"


def _snapshot(db_path):
    with db.connect(db_path) as conn:
        return settings.load_snapshot(conn)


def test_auto_mode_request_carrying_a_liquid_number_is_rejected_by_schema(client, db_path):
    pid = register(client)
    draft = draft_body(liquid={"liquid_source": "auto", "total_liquid_cc": "9999"})

    response = post(client, "/api/prescription", save_body(pid, draft))

    assert response.status_code == 422
    assert "detail" in response.json()  # 스키마 거절 — 서버의 {blocking} 응답이 아니다
    assert "blocking" not in response.json()
    assert query(db_path, "SELECT COUNT(*) AS n FROM prescription")[0]["n"] == 0


def test_manual_mode_stores_typed_values(client, db_path):
    pid = register(client)
    draft = draft_body(
        liquid={"liquid_source": "manual", "total_liquid_cc": "1500", "total_liquid2_cc": "2000"}
    )

    response = post(client, "/api/prescription", save_body(pid, draft))

    assert response.status_code == 200, response.text
    row = query(db_path, "SELECT * FROM prescription")[0]
    assert (row["total_liquid_cc"], row["total_liquid2_cc"]) == (1500.0, 2000.0)
    assert row["total_liquid_source"] == "manual"
    out = response.json()["prescription"]["draft"]
    assert (out["liquid_source"], out["total_liquid_cc"], out["total_liquid2_cc"]) == (
        "manual", "1500", "2000",
    )


def test_blocking_reason_returns_422_with_blocking_and_warnings_and_saves_nothing(client, db_path):
    pid = register(client)
    draft = draft_body(don_to_gram="0")

    response = post(client, "/api/prescription", save_body(pid, draft))

    assert response.status_code == 422
    body = response.json()
    assert "환산 1돈은 0보다 커야 합니다." in body["blocking"]
    assert body["warnings"] == []
    assert query(db_path, "SELECT COUNT(*) AS n FROM prescription")[0]["n"] == 0


def test_save_shape_rejection_goes_through_global_handler_without_echoing_values(client):
    # 문턱이 아닌 거절은 _SaveRoute가 다시 던진다 — 전역 422 처리기를 지나 보낸 값이 돌아오지 않는다(대장 #27)
    pid = register(client)
    draft = draft_body(memo=["홍길동 메모"])

    response = post(client, "/api/prescription", save_body(pid, draft))

    assert response.status_code == 422
    assert "홍길동" not in response.text
    assert all(set(e) == {"type", "loc", "msg"} for e in response.json()["detail"])


def test_text_over_request_threshold_returns_blocking_sentence_and_saves_nothing(client, db_path):
    pid = register(client)
    draft = draft_body(memo="가" * 1001)

    response = post(client, "/api/prescription", save_body(pid, draft))

    assert response.status_code == 422
    body = response.json()
    assert body["blocking"] == ["너무 긴 칸이 있습니다 — 긴 칸을 줄여 주세요."]
    assert body["warnings"] == []
    assert "가" * 50 not in response.text  # 넣은 값을 되돌려 주지 않는다
    assert query(db_path, "SELECT COUNT(*) AS n FROM prescription")[0]["n"] == 0


def test_herb_rows_over_request_threshold_return_blocking_sentence(client):
    pid = register(client)
    rows = [{"herb_name": "황기", "processing": "", "don": "1"}] * 101
    draft = draft_body(items=rows)

    response = post(client, "/api/prescription", save_body(pid, draft))

    assert response.status_code == 422
    assert response.json()["blocking"] == ["약재는 30줄까지 넣을 수 있습니다 — 줄을 줄여 주세요."]


def test_threshold_mixed_with_shape_error_keeps_default_schema_rejection(client):
    pid = register(client)
    draft = draft_body(memo="가" * 1001, liquid={"liquid_source": "auto", "total_liquid_cc": "9"})

    response = post(client, "/api/prescription", save_body(pid, draft))

    assert response.status_code == 422
    assert "detail" in response.json()
    assert "blocking" not in response.json()


def test_preview_over_threshold_keeps_default_validation_response(client):
    response = post(client, "/api/prescription/preview", draft_body(memo="가" * 1001))

    assert response.status_code == 422
    assert "blocking" not in response.json()


def test_warning_round_trip_returns_409_then_200_when_confirmed(client, db_path):
    pid = register(client)
    draft = draft_body(items=[
        {"herb_name": "황기", "processing": "", "don": "3"},
        {"herb_name": "황기", "processing": "", "don": "3"},
    ])

    first = post(client, "/api/prescription", save_body(pid, draft))
    assert first.status_code == 409
    assert any("같은 약재" in w for w in first.json()["warnings"])
    assert query(db_path, "SELECT COUNT(*) AS n FROM prescription")[0]["n"] == 0

    second = post(client, "/api/prescription", save_body(pid, draft, confirm_warnings=True))

    assert second.status_code == 200
    assert query(db_path, "SELECT COUNT(*) AS n FROM prescription")[0]["n"] == 1


def test_resave_with_another_patient_is_422_and_original_row_is_untouched(client, db_path):
    pid = register(client)
    other = register(client, "0002", "김철수")
    prescription_id = post(client, "/api/prescription", save_body(pid)).json()["prescription"]["id"]

    response = post(
        client, "/api/prescription", save_body(other, prescription_id=prescription_id)
    )

    assert response.status_code == 422
    assert response.json()["blocking"]
    row = query(db_path, "SELECT patient_id, revision FROM prescription")[0]
    assert (row["patient_id"], row["revision"]) == (pid, 1)


def test_resave_returns_revision_two(client):
    pid = register(client)
    first = post(client, "/api/prescription", save_body(pid)).json()["prescription"]["id"]

    response = post(client, "/api/prescription", save_body(pid, prescription_id=first))

    assert response.json()["prescription"]["revision"] == 2


# ── 열기 · 지우기 · 되살리기 ─────────────────────────────────────────────────


def test_get_unknown_prescription_is_404(client):
    assert get(client, "/api/prescription/999").status_code == 404


def test_delete_and_restore_round_trip_keeps_rows(client, db_path):
    pid = register(client)
    rid = post(client, "/api/prescription", save_body(pid)).json()["prescription"]["id"]

    deleted = post(client, f"/api/prescription/{rid}/delete", {"patient_id": pid})
    listed = get(client, "/api/prescription/deleted").json()
    opened = get(client, f"/api/prescription/{rid}").json()

    assert deleted.status_code == 200
    assert listed["total"] == 1 and listed["entries"][0]["id"] == rid
    assert opened["deleted"] is True
    assert query(db_path, "SELECT COUNT(*) AS n FROM prescription_item")[0]["n"] == 2

    restored = post(client, f"/api/prescription/{rid}/restore", {})

    assert restored.status_code == 200
    assert get(client, f"/api/prescription/{rid}").json()["deleted"] is False
    assert [r["action"] for r in query(db_path, "SELECT action FROM prescription_deletion ORDER BY id")] == [
        "delete", "restore",
    ]


def test_delete_with_another_patients_id_is_409_and_nothing_changes(client, db_path):
    pid = register(client)
    other = register(client, "0002", "김철수")
    rid = post(client, "/api/prescription", save_body(pid)).json()["prescription"]["id"]

    response = post(client, f"/api/prescription/{rid}/delete", {"patient_id": other})

    assert response.status_code == 409
    assert query(db_path, "SELECT deleted_at FROM prescription")[0]["deleted_at"] is None
    assert query(db_path, "SELECT COUNT(*) AS n FROM prescription_deletion")[0]["n"] == 0


def test_restore_of_unknown_prescription_is_409(client):
    assert post(client, "/api/prescription/999/restore", {}).status_code == 409


# ── 미리보기 ─────────────────────────────────────────────────────────────────


def test_preview_returns_exact_strings_and_does_not_save(client, db_path):
    draft = draft_body(don_to_gram="3.75", chub_count="1", dose_cc="0", po_count="0",
                       items=[{"herb_name": "황기", "processing": "", "don": "3.75"}])

    response = post(client, "/api/prescription/preview", draft)

    assert response.status_code == 200
    body = response.json()
    assert isinstance(body["liquid_exact"], list) and all(isinstance(v, str) for v in body["liquid_exact"])
    assert body["total_herb_g"] == "14.1"  # 14.0625의 표시용 반올림
    assert query(db_path, "SELECT COUNT(*) AS n FROM prescription")[0]["n"] == 0


def test_preview_liquid_exact_is_null_when_a_don_cell_is_not_a_number(client):
    draft = draft_body(items=[{"herb_name": "황기", "processing": "", "don": "abc"}])

    body = post(client, "/api/prescription/preview", draft).json()

    assert body["liquid_exact"] is None


def test_options_new_draft_carries_setting_default_as_exact_string(client):
    body = get(client, "/api/prescription/options").json()

    assert body["new_draft"]["don_to_gram"] == "4"
    assert [t["key"] for t in body["caution_items"]][:2] == ["alcohol", "coffee"]


def test_ids_beyond_sqlite_integer_range_are_422_not_500(client, db_path):
    pid = register(client)
    rx_id = post(client, "/api/prescription", save_body(pid)).json()["prescription"]["id"]
    huge = 2**70

    responses = {
        "열기": get(client, f"/api/prescription/{huge}"),
        "지우기 경로": post(client, f"/api/prescription/{huge}/delete", {"patient_id": pid}),
        "지우기 환자": post(client, f"/api/prescription/{rx_id}/delete", {"patient_id": huge}),
        "되살리기": post(client, f"/api/prescription/{huge}/restore", {}),
        "발행": post(client, f"/api/prescription/{huge}/export", {}),
        "저장 환자": post(client, "/api/prescription", save_body(huge)),
        "저장 처방": post(client, "/api/prescription", save_body(pid, prescription_id=huge)),
    }

    assert {name: r.status_code for name, r in responses.items()} == dict.fromkeys(responses, 422)
    assert len(query(db_path, "SELECT id FROM prescription")) == 1


def test_patient_list_returns_entries_newest_first_without_deleted_or_others(client):
    pid = register(client)
    other = register(client, "0002", "김철수")
    early = post(client, "/api/prescription", save_body(pid, draft_body(pres_date="2026.1.3"))).json()
    late = post(client, "/api/prescription", save_body(pid, draft_body(pres_date="2026.1.5"))).json()
    gone = post(client, "/api/prescription", save_body(pid, draft_body(pres_date="2026.1.9"))).json()
    post(client, "/api/prescription", save_body(other))
    post(client, f"/api/prescription/{gone['prescription']['id']}/delete", {"patient_id": pid})

    response = get(client, f"/api/prescription/patient/{pid}")

    body = response.json()
    assert response.status_code == 200
    assert body["total"] == 2
    assert [(e["id"], e["date"]) for e in body["entries"]] == [
        (late["prescription"]["id"], "2026.1.5"),
        (early["prescription"]["id"], "2026.1.3"),
    ]


def test_patient_list_of_unknown_patient_is_404_and_zero_is_422(client):
    unknown = get(client, "/api/prescription/patient/999")
    zero = get(client, "/api/prescription/patient/0")

    assert unknown.status_code == 404
    assert unknown.json() == {"message": "환자를 찾지 못했습니다."}
    assert zero.status_code == 422


@pytest.mark.parametrize(("rx_id", "status"), [(0, 422), (2**63, 422), (2**63 - 1, 404)])
def test_prescription_id_range_edges(client, rx_id, status):
    assert get(client, f"/api/prescription/{rx_id}").status_code == status


# ── 토큰·출처 ────────────────────────────────────────────────────────────────


def test_save_without_token_is_401_and_without_origin_headers_is_403(client):
    body = save_body(1)

    no_token = client.post("/api/prescription", json=body, headers={"sec-fetch-site": "same-origin"})
    no_origin = client.post("/api/prescription", json=body, headers={"x-yakdong-token": TOKEN})

    assert no_token.status_code == 401
    assert no_origin.status_code == 403


# ── 환자 API ─────────────────────────────────────────────────────────────────


def test_patient_lookup_register_round_trip_treats_leading_zero_number_as_same_patient(client, db_path):
    assert get(client, "/api/patients/lookup", chart_no="0123").json() == {
        "status": "not_found", "patient": None,
    }
    assert query(db_path, "SELECT COUNT(*) AS n FROM patient")[0]["n"] == 0

    registered = post(client, "/api/patients", {"chart_no": "0123", "name": "홍길동"})
    found = get(client, "/api/patients/lookup", chart_no="0123").json()
    other = get(client, "/api/patients/lookup", chart_no="123").json()

    assert registered.status_code == 201
    assert found["status"] == "found" and found["patient"]["chart_no"] == "123"
    assert other["status"] == "found" and other["patient"] == found["patient"]
    assert query(db_path, "SELECT chart_no FROM patient")[0]["chart_no"] == "123"


def test_patient_lookup_with_different_name_is_name_mismatch(client):
    register(client)

    body = get(client, "/api/patients/lookup", chart_no="0001", name="김철수").json()

    assert body["status"] == "name_mismatch"
    assert body["patient"]["name"] == "홍길동"


def test_patient_register_duplicate_is_422_and_unknown_get_is_404(client):
    register(client)

    duplicate = post(client, "/api/patients", {"chart_no": "0001", "name": "김철수"})

    assert duplicate.status_code == 422
    assert duplicate.json()["message"]
    assert get(client, "/api/patients/999").status_code == 404


# ── 발행 ─────────────────────────────────────────────────────────────────────


@pytest.fixture
def opened_paths(monkeypatch):
    """열기를 가로채 실제 앱이 뜨지 않게 하고 열려던 경로를 모은다."""
    from yakdong_rx import opener

    calls: list[Path] = []
    monkeypatch.setattr(opener, "open_path", lambda path: calls.append(path))
    return calls


@pytest.fixture
def export_dir(client, db_path, tmp_path) -> Path:
    folder = tmp_path / "발행"
    folder.mkdir()
    with db.connect(db_path) as conn:
        settings.save_settings(conn, {"export_dir": str(folder)})
    return folder


def test_export_returns_200_shape_and_places_file(client, db_path, export_dir, opened_paths):
    pid = register(client)
    rid = post(client, "/api/prescription", save_body(pid)).json()["prescription"]["id"]

    response = post(client, f"/api/prescription/{rid}/export", {})

    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"file_name", "warnings", "missing_highlights"}
    assert body["warnings"] == []
    assert (export_dir / body["file_name"]).is_file()
    # 발행 뒤 파일을 열지 않는다 — 종이는 앱 안 인쇄로 찍는다(DEV_PLAN-005 전제 10)
    assert opened_paths == []
    assert query(db_path, "SELECT exported_file, revision FROM prescription")[0]["revision"] == 1


def test_export_of_unknown_prescription_is_409_with_message(client, export_dir, opened_paths):
    response = post(client, "/api/prescription/999/export", {})

    assert response.status_code == 409
    assert response.json()["message"]
    assert opened_paths == []


def test_export_of_deleted_prescription_is_409(client, export_dir, opened_paths):
    pid = register(client)
    rid = post(client, "/api/prescription", save_body(pid)).json()["prescription"]["id"]
    post(client, f"/api/prescription/{rid}/delete", {"patient_id": pid})

    response = post(client, f"/api/prescription/{rid}/export", {})

    assert response.status_code == 409 and response.json()["message"]
    assert list(export_dir.iterdir()) == []


def test_export_folder_open_route_is_gone(client, export_dir, opened_paths):
    response = post(client, "/api/prescription/export-folder/open", {})

    assert response.status_code in (404, 405)
    assert opened_paths == []


# ── 과거 처방 복사 (ADR-004 결정 17-1) ───────────────────────────────────────


def _saved_id(client, pid, **draft_overrides) -> int:
    response = post(client, "/api/prescription", save_body(pid, draft_body(**draft_overrides)))
    assert response.status_code == 200, response.text
    return response.json()["prescription"]["id"]


def test_copy_sets_pres_date_to_today_drops_numbers_and_keeps_other_fields_as_opened(client):
    pid = register(client)
    rid = _saved_id(client, pid, pres_date="2026.1.5", formula_name="가짜탕", memo="가짜메모",
                    payment_amount="550000")
    opened = get(client, f"/api/prescription/{rid}").json()["draft"]
    before = date.today()

    response = get(client, f"/api/prescription/{rid}/copy", patient_id=pid)

    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"patient", "draft"}  # 처방 번호·판 번호가 없다
    # 자정을 넘기는 순간에도 깨지지 않게 호출 앞뒤 날짜를 함께 받는다.
    assert body["draft"]["pres_date"] in {
        rules.format_pres_date(before), rules.format_pres_date(date.today())
    }
    assert opened["pres_date"] == "2026.1.5"
    assert {k: v for k, v in body["draft"].items() if k != "pres_date"} == {
        k: v for k, v in opened.items() if k != "pres_date"
    }


def test_copy_of_another_patients_prescription_is_404_with_message(client):
    pid = register(client)
    other = register(client, "0002", "김철수")
    rid = _saved_id(client, pid)

    response = get(client, f"/api/prescription/{rid}/copy", patient_id=other)

    assert response.status_code == 404
    assert response.json() == {"message": "그 처방을 찾지 못했습니다."}


def test_copy_of_deleted_prescription_is_404(client):
    pid = register(client)
    rid = _saved_id(client, pid)
    post(client, f"/api/prescription/{rid}/delete", {"patient_id": pid})

    response = get(client, f"/api/prescription/{rid}/copy", patient_id=pid)

    assert response.status_code == 404
    assert response.json() == {"message": "그 처방을 찾지 못했습니다."}


def test_copy_of_unknown_prescription_is_404(client):
    pid = register(client)

    assert get(client, "/api/prescription/999/copy", patient_id=pid).status_code == 404


def test_copy_leaves_original_rows_and_row_counts_unchanged(client, db_path):
    pid = register(client)
    rid = _saved_id(client, pid, pres_date="2026.1.5")
    tables = ("prescription", "prescription_item")
    before = {t: [tuple(r) for r in query(db_path, f"SELECT * FROM {t} ORDER BY id")] for t in tables}

    response = get(client, f"/api/prescription/{rid}/copy", patient_id=pid)

    assert response.status_code == 200
    after = {t: [tuple(r) for r in query(db_path, f"SELECT * FROM {t} ORDER BY id")] for t in tables}
    assert after == before
    assert len(after["prescription"]) == 1 and len(after["prescription_item"]) == 2


@pytest.mark.parametrize("params", [{}, {"patient_id": 0}])
def test_copy_without_or_with_zero_patient_id_is_422(client, params):
    pid = register(client)
    rid = _saved_id(client, pid)

    assert get(client, f"/api/prescription/{rid}/copy", **params).status_code == 422


# ── 미발행 표시 (결정 17-2) ──────────────────────────────────────────────────


def test_new_save_and_resave_responses_are_unexported_even_after_export(
    client, export_dir, opened_paths
):
    pid = register(client)
    first = post(client, "/api/prescription", save_body(pid)).json()["prescription"]
    rid = first["id"]
    assert first["unexported"] is True
    exported = post(client, f"/api/prescription/{rid}/export", {"patient_id": pid})
    assert exported.status_code == 200, exported.text

    resaved = post(client, "/api/prescription", save_body(pid, prescription_id=rid))

    assert resaved.status_code == 200, resaved.text
    assert resaved.json()["prescription"]["revision"] == 2
    assert resaved.json()["prescription"]["unexported"] is True


def test_open_and_patient_list_show_unexported_until_export_then_false(
    client, export_dir, opened_paths
):
    pid = register(client)
    rid = _saved_id(client, pid)
    assert get(client, f"/api/prescription/{rid}").json()["unexported"] is True
    assert get(client, f"/api/prescription/patient/{pid}").json()["entries"][0]["unexported"] is True

    exported = post(client, f"/api/prescription/{rid}/export", {"patient_id": pid})

    assert exported.status_code == 200, exported.text
    assert get(client, f"/api/prescription/{rid}").json()["unexported"] is False
    assert get(client, f"/api/prescription/patient/{pid}").json()["entries"][0]["unexported"] is False


# ── 처방일·금액 정리 문자열 (결정 17-3) ──────────────────────────────────────


def _tidy(client, **overrides) -> dict:
    response = post(client, "/api/prescription/preview", draft_body(**overrides))
    assert response.status_code == 200, response.text
    return response.json()["tidy"]


def test_tidy_rewrites_compact_pres_date_and_leaves_others_null(client):
    assert _tidy(client, pres_date="260820")["pres_date"] == "2026.8.20"
    for unchanged in ("8월 20일", "", "2026.8.20"):
        assert _tidy(client, pres_date=unchanged)["pres_date"] is None, unchanged


def test_tidy_adds_thousands_separator_and_leaves_text_blank_or_tidy_amount_null(client):
    assert _tidy(client, payment_amount="550000")["payment_amount"] == "550,000"
    for unchanged in ("건보", "550,000", ""):
        assert _tidy(client, payment_amount=unchanged)["payment_amount"] is None, unchanged


@pytest.mark.parametrize(
    ("typed_date", "typed_amount"),
    [
        ("260820", "550000"),
        ("26.8.20", " 550000 "),
        ("2026-08-20", "1234.5"),
        ("20260820", "550,000"),
        ("2026.8.20", "건보"),
    ],
)
def test_tidy_equals_what_the_saved_draft_returns(client, typed_date, typed_amount):
    pid = register(client)
    tidy = _tidy(client, pres_date=typed_date, payment_amount=typed_amount)

    saved = post(
        client, "/api/prescription",
        save_body(pid, draft_body(pres_date=typed_date, payment_amount=typed_amount)),
    )

    assert saved.status_code == 200, saved.text
    out = saved.json()["prescription"]["draft"]
    assert out["pres_date"] == (tidy["pres_date"] or typed_date)
    assert out["payment_amount"] == (tidy["payment_amount"] or typed_amount)


# ── 최근 처방일 (결정 17-5) ──────────────────────────────────────────────────


def test_latest_date_is_the_later_one_then_the_remaining_one_after_delete(client):
    pid = register(client)
    late = _saved_id(client, pid, pres_date="2026.1.9")  # 늦은 날을 먼저 넣는다 — 번호 순이 아니다
    _saved_id(client, pid, pres_date="2026.1.3")
    assert get(client, f"/api/prescription/patient/{pid}").json()["latest_date"] == "2026.1.9"

    post(client, f"/api/prescription/{late}/delete", {"patient_id": pid})

    assert get(client, f"/api/prescription/patient/{pid}").json()["latest_date"] == "2026.1.3"


def test_latest_date_is_null_without_prescriptions(client):
    pid = register(client)

    body = get(client, f"/api/prescription/patient/{pid}").json()

    assert body["total"] == 0
    assert body["latest_date"] is None
