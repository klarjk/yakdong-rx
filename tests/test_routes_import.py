"""엑셀 가져오기 HTTP API — 업로드·샘플·템플릿·미리보기·가져오기 왕복. 가짜 값만 쓴다."""
from __future__ import annotations

import logging
from datetime import datetime
from io import BytesIO
from pathlib import Path
from urllib.parse import quote

import openpyxl
import pytest
from starlette.testclient import TestClient

from yakdong_rx import app as app_module
from yakdong_rx import config, db, importing

TOKEN = "test-token-0123456789"
HEADERS = {"x-yakdong-token": TOKEN, "sec-fetch-site": "same-origin"}
STREAM = {**HEADERS, "content-type": "application/octet-stream"}


def fake(chart=1, name="홍길동", formula="보중익기탕", day=datetime(2026, 1, 5), gram=7.5, extra_sheet_value=None) -> bytes:
    """내장 서식 사본에 가짜 값을 채운 xlsx 바이트 — 시험 픽스처 전용."""
    wb = openpyxl.load_workbook(config.BUNDLED_TEMPLATE_PATH)
    ws = wb.worksheets[0]
    ws["C1"] = chart
    ws["G1"] = day
    ws["B2"] = name
    ws["G3"] = formula
    ws["C5"] = "황기"
    ws["E5"] = 2
    ws["F5"] = gram
    ws["H28"] = gram
    ws["H34"] = 4
    if extra_sheet_value is not None:
        wb.worksheets[1]["A1"] = extra_sheet_value
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "rx.db"


@pytest.fixture
def backup_dir(tmp_path: Path) -> Path:
    path = tmp_path / "backups"
    path.mkdir()
    return path


@pytest.fixture
def client(tmp_path: Path, boot_settings, db_path: Path, backup_dir: Path):
    boot_settings({"db_path": str(db_path), "backup_dir": str(backup_dir)})
    application = app_module.create_app(frozen=False, web_dir=tmp_path / "no-build")
    application.state.api_token = TOKEN
    importing.SESSION.reset()
    with TestClient(application, base_url="http://127.0.0.1") as test_client:
        yield test_client
    importing.SESSION.reset()


def upload(client, path: str, data: bytes, filename: str):
    return client.post(
        path, content=data, headers={**STREAM, "x-yakdong-filename": quote(filename)}
    )


def add_source(client, data: bytes, filename: str = "a.xlsx") -> int:
    response = upload(client, "/api/import/sources/upload", data, filename)
    assert response.status_code == 200, response.text
    return response.json()["id"]


def save_app_template(client) -> dict:
    assert upload(client, "/api/import/sample/upload", fake(), "샘플.xlsx").status_code == 200
    guess = client.get("/api/import/sample", headers=HEADERS).json()["guess"]
    response = client.put("/api/import/template", json={"mapping": guess}, headers=HEADERS)
    assert response.status_code == 200, response.text
    return response.json()


def query(db_path, sql, params=()):
    with db.connect(db_path) as conn:
        return [tuple(r) for r in conn.execute(sql, params).fetchall()]


# ── 토큰 ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "method, path",
    [("get", "/api/import/session"), ("post", "/api/import/session"), ("post", "/api/import/begin")],
)
def test_import_routes_require_token(client, method, path):
    response = getattr(client, method)(path, headers={"sec-fetch-site": "same-origin"})

    assert response.status_code == 401


def test_upload_requires_token(client):
    response = client.post("/api/import/sources/upload", content=b"x", headers={"sec-fetch-site": "same-origin"})

    assert response.status_code == 401


# ── 올리기 ───────────────────────────────────────────────────────────────────


def test_upload_over_20mb_is_413_for_both_sample_and_sources(client):
    body = b"\x00" * (importing.MAX_SOURCE_BYTES + 1)

    sample = upload(client, "/api/import/sample/upload", body, "big.xlsx")
    source = upload(client, "/api/import/sources/upload", body, "big.xlsx")

    assert sample.status_code == 413
    assert source.status_code == 413
    assert importing.SESSION.snapshot() == (None, [])


def test_upload_of_exactly_20mb_is_accepted_into_the_list(client):
    body = b"\x00" * importing.MAX_SOURCE_BYTES

    response = upload(client, "/api/import/sources/upload", body, "edge.xlsx")

    assert response.status_code == 200


def test_upload_shows_only_the_last_path_component_of_the_file_name(client):
    response = upload(client, "/api/import/sources/upload", b"x", "C:\\내 문서\\홍길동_0001.xlsx")

    assert response.json()["display"] == "홍길동_0001.xlsx"


def test_upload_beyond_list_limit_is_409(client, monkeypatch):
    monkeypatch.setattr(importing, "MAX_SOURCES", 1)
    add_source(client, b"x", "one.xlsx")

    response = upload(client, "/api/import/sources/upload", b"x", "two.xlsx")

    assert response.status_code == 409


def test_session_post_clears_list_and_sample(client):
    add_source(client, b"x")
    upload(client, "/api/import/sample/upload", fake(), "샘플.xlsx")

    body = client.post("/api/import/session", headers=HEADERS).json()

    assert body["sample"] is None
    assert body["sources"] == []


# ── 샘플·템플릿 ──────────────────────────────────────────────────────────────


def test_sample_without_upload_is_409(client):
    assert client.get("/api/import/sample", headers=HEADERS).status_code == 409


def test_app_form_sample_is_recognised_as_app_with_all_fields(client):
    upload(client, "/api/import/sample/upload", fake(), "샘플.xlsx")

    body = client.get("/api/import/sample", headers=HEADERS).json()

    assert body["guess_source"] == "app"
    assert body["problem"] is None
    assert len(body["guess"]["fields"]) == 13
    assert body["guess"]["items"]["herb_name"] == "C"


def test_unreadable_sample_gives_problem_and_no_guess(client):
    upload(client, "/api/import/sample/upload", b"not zip", "샘플.xlsx")

    body = client.get("/api/import/sample", headers=HEADERS).json()

    assert body["guess_source"] == "none"
    assert body["problem"]


def test_sample_with_only_a_chart_sheet_gives_problem_not_500(client, monkeypatch):
    # 엑셀이 만든 차트 시트 전용 통합문서는 워크시트 목록이 빈 채로 열린다.
    upload(client, "/api/import/sample/upload", fake(), "샘플.xlsx")
    monkeypatch.setattr(importing, "open_workbook", lambda source: type("Wb", (), {"worksheets": []})())

    response = client.get("/api/import/sample", headers=HEADERS)

    assert response.status_code == 200
    assert response.json()["problem"]


def test_sample_with_a_value_in_second_sheet_reports_problem(client):
    upload(client, "/api/import/sample/upload", fake(extra_sheet_value="다른 처방"), "샘플.xlsx")

    body = client.get("/api/import/sample", headers=HEADERS).json()

    assert "시트" in body["problem"]


def test_resolve_echoes_revision_and_returns_read_values(client):
    upload(client, "/api/import/sample/upload", fake(), "샘플.xlsx")
    guess = client.get("/api/import/sample", headers=HEADERS).json()["guess"]

    body = client.post("/api/import/sample/resolve", json={"mapping": guess, "revision": 7}, headers=HEADERS).json()

    assert body["revision"] == 7
    values = {f["key"]: f["value"] for f in body["fields"]}
    assert values["chart_no"] == "1"
    assert values["date"] == "2026-01-05"


def test_template_save_stores_and_session_returns_it(client):
    saved = save_app_template(client)

    session = client.get("/api/import/session", headers=HEADERS).json()

    assert session["template"]["saved_at"] == saved["saved_at"]
    assert session["template_broken"] is False
    assert any(lb["text"] == "차트번호" for lb in session["template"]["labels"])


def test_template_save_without_sample_is_409(client):
    body = {"mapping": {"fields": {"date": "G1", "chart_no": "C1", "name": "B2", "formula_name": "G3"}}}

    assert client.put("/api/import/template", json=body, headers=HEADERS).status_code == 409


def sample_then_put(client, mapping):
    upload(client, "/api/import/sample/upload", fake(), "샘플.xlsx")
    return client.put("/api/import/template", json={"mapping": mapping}, headers=HEADERS)


def test_template_without_required_field_is_422_with_problem_list(client):
    mapping = {"fields": {"date": "G1", "name": "B2", "formula_name": "G3"}}

    response = sample_then_put(client, mapping)

    assert response.status_code == 422
    assert any("차트번호" in p for p in response.json()["problems"])


def test_template_with_two_fields_on_one_cell_is_422(client):
    mapping = {"fields": {"date": "G1", "chart_no": "C1", "name": "C1", "formula_name": "G3"}}

    response = sample_then_put(client, mapping)

    assert response.status_code == 422
    assert any("겹칩니다" in p for p in response.json()["problems"])


def test_template_with_no_label_found_is_422(client):
    mapping = {"fields": {"date": "Z1", "chart_no": "Z2", "name": "Z3", "formula_name": "Z4"}}

    response = sample_then_put(client, mapping)

    assert response.status_code == 422
    assert any("이름표" in p for p in response.json()["problems"])


def test_template_request_with_label_text_from_client_is_ignored_for_storage(client):
    upload(client, "/api/import/sample/upload", fake(), "샘플.xlsx")
    guess = client.get("/api/import/sample", headers=HEADERS).json()["guess"]
    body = {"mapping": guess, "labels": [{"for": "name", "cell": "A2", "text": "조작"}]}

    response = client.put("/api/import/template", json=body, headers=HEADERS)

    assert response.status_code == 200
    assert all(lb["text"] != "조작" for lb in response.json()["labels"])


def test_template_with_malformed_cell_is_rejected_by_request_validation(client):
    mapping = {"fields": {"date": "G1; DROP", "chart_no": "C1", "name": "B2", "formula_name": "G3"}}

    assert sample_then_put(client, mapping).status_code == 422


# ── 미리보기·가져오기 ────────────────────────────────────────────────────────


def test_check_and_commit_without_template_are_409(client):
    sid = add_source(client, fake())

    assert client.post("/api/import/check", json={"ids": [sid], "restart": True}, headers=HEADERS).status_code == 409
    assert client.post("/api/import/begin", headers=HEADERS).status_code == 409


def test_commit_with_wrong_batch_is_409_and_writes_nothing(client, db_path):
    save_app_template(client)
    sid = add_source(client, fake())
    client.post("/api/import/begin", headers=HEADERS)

    response = client.post("/api/import/commit", json={"batch": "other", "ids": [sid]}, headers=HEADERS)

    assert response.status_code == 409
    assert query(db_path, "SELECT COUNT(*) FROM prescription") == [(0,)]


def test_commit_before_begin_is_409(client):
    save_app_template(client)
    sid = add_source(client, fake())

    response = client.post("/api/import/commit", json={"batch": "x", "ids": [sid]}, headers=HEADERS)

    assert response.status_code == 409


def test_ids_over_request_limit_are_rejected(client):
    ids = list(range(1, importing.MAX_IDS_PER_REQUEST + 2))

    response = client.post("/api/import/check", json={"ids": ids, "restart": True}, headers=HEADERS)

    assert response.status_code == 422


def test_full_round_trip_check_begin_commit_with_mixed_files(client, db_path):
    save_app_template(client)
    ids = [
        add_source(client, fake(chart=1), "f0.xlsx"),
        add_source(client, fake(chart="0001"), "f1.xlsx"),  # 같은 번호·날짜·처방명
        add_source(client, fake(chart=1, name="김철수", formula="다른탕"), "f2.xlsx"),
        add_source(client, fake(chart=2, gram=99), "f3.xlsx"),
        add_source(client, fake(extra_sheet_value="x"), "f4.xlsx"),
        add_source(client, b"not zip", "f5.xlsx"),
    ]

    preview = client.post("/api/import/check", json={"ids": ids, "restart": True}, headers=HEADERS).json()["results"]
    batch = client.post("/api/import/begin", headers=HEADERS).json()["batch"]
    done = client.post("/api/import/commit", json={"batch": batch, "ids": ids}, headers=HEADERS).json()["results"]

    expected = [
        ("ok", None), ("skipped", "duplicate"), ("skipped", "name_mismatch"),
        ("ok", None), ("skipped", "multi_sheet"), ("skipped", "unreadable"),
    ]
    assert [(r["status"], r["reason"]) for r in preview] == expected
    assert [(r["status"].replace("imported", "ok"), r["reason"]) for r in done] == expected
    rows = query(db_path, "SELECT patient_no, import_batch, total_liquid_source, don_to_gram FROM prescription ORDER BY id")
    assert rows == [("1", batch, "manual", 4.0), ("2", batch, "manual", 4.0)]
    assert query(db_path, "SELECT gram FROM prescription_item ORDER BY id") == [(7.5,), (99.0,)]


def test_responses_carry_display_names_but_no_patient_data_or_paths(client):
    save_app_template(client)
    sid = add_source(client, fake(chart="0555", name="홍길동"), "파일.xlsx")

    check = client.post("/api/import/check", json={"ids": [sid], "restart": True}, headers=HEADERS)
    session = client.get("/api/import/session", headers=HEADERS)

    for text in (check.text, session.text):
        assert "홍길동" not in text
        assert "0555" not in text
        assert "/tmp" not in text and "/private" not in text


def test_commit_with_unknown_ids_imports_nothing(client, db_path):
    save_app_template(client)
    client.post("/api/import/begin", headers=HEADERS)
    batch = importing.SESSION.batch

    response = client.post("/api/import/commit", json={"batch": batch, "ids": [424242]}, headers=HEADERS)

    assert response.json() == {"results": []}
    assert query(db_path, "SELECT COUNT(*) FROM prescription") == [(0,)]


# ── 백업 ─────────────────────────────────────────────────────────────────────


def test_begin_makes_import_backup_taken_before_any_import(client, backup_dir, db_path):
    save_app_template(client)
    sid = add_source(client, fake())

    batch = client.post("/api/import/begin", headers=HEADERS).json()["batch"]
    backups = sorted(backup_dir.glob("import-*.db"))
    client.post("/api/import/commit", json={"batch": batch, "ids": [sid]}, headers=HEADERS)

    assert len(backups) == 1
    assert query(backups[0], "SELECT COUNT(*) FROM prescription") == [(0,)]
    assert query(db_path, "SELECT COUNT(*) FROM prescription") == [(1,)]


def test_begin_fails_with_503_and_no_batch_when_backup_fails(client, monkeypatch):
    from yakdong_rx import backup

    save_app_template(client)

    def fail(*args, **kwargs):
        raise backup.BackupError("백업 폴더에 접근할 수 없습니다")

    monkeypatch.setattr(backup, "dated_backup", fail)

    response = client.post("/api/import/begin", headers=HEADERS)

    assert response.status_code == 503
    assert importing.SESSION.batch is None


# ── 재저장 ───────────────────────────────────────────────────────────────────


def test_resaving_imported_prescription_keeps_batch_and_clears_imported_original(client, db_path):
    save_app_template(client)
    sid = add_source(client, fake(chart=1))
    batch = client.post("/api/import/begin", headers=HEADERS).json()["batch"]
    client.post("/api/import/commit", json={"batch": batch, "ids": [sid]}, headers=HEADERS)
    patient_id, prescription_id = query(db_path, "SELECT patient_id, id FROM prescription")[0]
    opened = client.get(f"/api/prescription/{prescription_id}", headers=HEADERS).json()
    assert opened["imported_original"] is True

    draft = {
        "pres_date": "2026.1.5",
        "chub_count": "2",
        "dose_cc": "100",
        "po_count": "3",
        "don_to_gram": "4",
        "items": [{"herb_name": "황기", "processing": "", "don": "2"}],
        "liquid": {"liquid_source": "auto"},
    }
    saved = client.post(
        "/api/prescription",
        json={"patient_id": patient_id, "prescription_id": prescription_id, "draft": draft},
        headers=HEADERS,
    )

    assert saved.status_code == 200, saved.text
    assert saved.json()["prescription"]["imported_original"] is False
    assert query(db_path, "SELECT import_batch, revision FROM prescription") == [(batch, 2)]


def test_prescription_saved_from_screen_is_never_marked_imported_original(client, db_path):
    patient = client.post("/api/patients", json={"chart_no": "0001", "name": "홍길동"}, headers=HEADERS).json()
    draft = {
        "pres_date": "2026.1.5",
        "chub_count": "2",
        "dose_cc": "100",
        "po_count": "3",
        "don_to_gram": "4",
        "items": [{"herb_name": "황기", "processing": "", "don": "2"}],
        "liquid": {"liquid_source": "auto"},
    }

    saved = client.post("/api/prescription", json={"patient_id": patient["id"], "draft": draft}, headers=HEADERS)

    assert saved.json()["prescription"]["imported_original"] is False
    assert query(db_path, "SELECT import_batch FROM prescription") == [(None,)]


# ── 로그 ─────────────────────────────────────────────────────────────────────


def test_logs_do_not_contain_uploaded_file_names_or_patient_names(client, caplog):
    caplog.set_level(logging.DEBUG)
    save_app_template(client)
    ids = [
        add_source(client, fake(chart="0777"), "홍길동_0777.xlsx"),
        add_source(client, b"not zip", "홍길동_0778.xlsx"),
    ]
    client.post("/api/import/check", json={"ids": ids, "restart": True}, headers=HEADERS)
    batch = client.post("/api/import/begin", headers=HEADERS).json()["batch"]
    client.post("/api/import/commit", json={"batch": batch, "ids": ids}, headers=HEADERS)

    assert caplog.records
    for needle in ("홍길동", "0777", "0778", ".xlsx"):
        assert needle not in caplog.text
