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
    [
        ("get", "/api/import/session"),
        ("post", "/api/import/session"),
        ("post", "/api/import/begin"),
        ("get", "/api/import/next?stage=check"),
        ("get", "/api/import/skipped"),
    ],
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
    assert body["first_sources"] == []
    assert body["counts"] == {
        **_ZERO_KIND,
        "by_kind": {"patient": _ZERO_KIND, "formula": _ZERO_KIND},
        "overwrite_selected": 0,
    }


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


# ── 차례 이어가기·결과 기억 ──────────────────────────────────────────────────


def next_ids(client, stage: str) -> list[int]:
    response = client.get(f"/api/import/next?stage={stage}", headers=HEADERS)
    assert response.status_code == 200, response.text
    return [s["id"] for s in response.json()]


def check_ids(client, ids, restart=False):
    response = client.post("/api/import/check", json={"ids": ids, "restart": restart}, headers=HEADERS)
    assert response.status_code == 200, response.text
    return response.json()["results"]


_ZERO_KIND = {"total": 0, "unchecked": 0, "ok": 0, "skipped": 0, "imported": 0}


def counts_of(client) -> dict:
    """합계 다섯 칸. 환자 파일만 넣은 세션이므로 갈래별 개수(ADR-007)는 환자 = 합계, 서식 = 0이어야 한다."""
    counts = client.get("/api/import/session", headers=HEADERS).json()["counts"]
    by_kind, selected = counts.pop("by_kind"), counts.pop("overwrite_selected")
    assert by_kind == {"patient": counts, "formula": _ZERO_KIND}
    assert selected == 0
    return counts


def commit_ids(client, ids) -> list[dict]:
    batch = client.post("/api/import/begin", headers=HEADERS).json()["batch"]
    response = client.post("/api/import/commit", json={"batch": batch, "ids": ids}, headers=HEADERS)
    assert response.status_code == 200, response.text
    return response.json()["results"]


def test_next_check_hands_out_a_round_at_a_time_and_counts_follow(client, monkeypatch):
    monkeypatch.setattr(importing, "ROUND_SIZE", 2)
    save_app_template(client)
    ids = [
        add_source(client, fake(chart=1), "f0.xlsx"),
        add_source(client, fake(chart=2), "f1.xlsx"),
        add_source(client, b"not zip", "f2.xlsx"),
    ]

    first = next_ids(client, "check")
    check_ids(client, first, restart=True)
    after_first = counts_of(client)
    second = next_ids(client, "check")
    check_ids(client, second)

    assert first == ids[:2]
    assert after_first == {"total": 3, "unchecked": 1, "ok": 2, "skipped": 0, "imported": 0}
    assert second == ids[2:]
    assert counts_of(client) == {"total": 3, "unchecked": 0, "ok": 2, "skipped": 1, "imported": 0}
    assert next_ids(client, "check") == []


def test_session_lists_only_leading_sources_and_reports_round_size(client, monkeypatch):
    monkeypatch.setattr(importing, "LISTED_SOURCES", 2)
    for i in range(3):
        add_source(client, b"x", f"f{i}.xlsx")

    body = client.get("/api/import/session", headers=HEADERS).json()

    assert [s["display"] for s in body["first_sources"]] == ["f0.xlsx", "f1.xlsx"]
    assert body["counts"]["total"] == 3
    assert body["round_size"] == importing.ROUND_SIZE


def test_next_commit_empties_after_import_and_recommit_does_not_duplicate(client, db_path):
    save_app_template(client)
    sid = add_source(client, fake())
    check_ids(client, [sid], restart=True)
    assert next_ids(client, "commit") == [sid]

    first = commit_ids(client, [sid])
    again = commit_ids(client, [sid])

    assert [r["status"] for r in first] == ["imported"]
    assert again == []
    assert next_ids(client, "commit") == []
    assert counts_of(client)["imported"] == 1
    assert counts_of(client)["skipped"] == 0
    assert query(db_path, "SELECT COUNT(*) FROM prescription") == [(1,)]


def test_preview_state_carries_over_between_check_requests(client):
    save_app_template(client)
    a = add_source(client, fake(chart=1), "a.xlsx")
    b = add_source(client, fake(chart="0001"), "b.xlsx")  # 같은 번호·날짜·처방명

    first = check_ids(client, [a], restart=True)
    second = check_ids(client, [b])

    assert first[0]["status"] == "ok"
    assert (second[0]["status"], second[0]["reason"]) == ("skipped", "duplicate")


def test_restart_check_forgets_the_seen_keys(client):
    save_app_template(client)
    a = add_source(client, fake(chart=1), "a.xlsx")
    b = add_source(client, fake(chart="0001"), "b.xlsx")
    check_ids(client, [a], restart=True)

    again = check_ids(client, [b], restart=True)

    assert again[0]["status"] == "ok"


def test_resaving_template_returns_checked_files_to_unchecked_but_keeps_imported(client):
    save_app_template(client)
    done = add_source(client, fake(chart=1), "a.xlsx")
    pending = add_source(client, fake(chart=2), "b.xlsx")
    check_ids(client, [done, pending], restart=True)
    commit_ids(client, [done])
    assert counts_of(client) == {"total": 2, "unchecked": 0, "ok": 1, "skipped": 0, "imported": 1}

    save_app_template(client)

    assert counts_of(client) == {"total": 2, "unchecked": 1, "ok": 0, "skipped": 0, "imported": 1}
    assert next_ids(client, "check") == [pending]


def test_skipped_collects_across_check_requests_in_listed_order(client):
    save_app_template(client)
    bad1 = add_source(client, b"not zip", "bad1.xlsx")
    good = add_source(client, fake(), "good.xlsx")
    bad2 = add_source(client, fake(chart=3, extra_sheet_value="x"), "bad2.xlsx")

    check_ids(client, [bad2], restart=True)
    check_ids(client, [good])
    check_ids(client, [bad1])
    body = client.get("/api/import/skipped", headers=HEADERS).json()

    assert [(r["display"], r["reason"]) for r in body["results"]] == [
        ("bad1.xlsx", "unreadable"),
        ("bad2.xlsx", "multi_sheet"),
    ]
    assert [r["id"] for r in body["results"]] == [bad1, bad2]


def test_skipped_lists_only_leading_results_but_counts_every_reason(client, monkeypatch):
    monkeypatch.setattr(importing, "LISTED_SKIPPED", 1)
    save_app_template(client)
    ids = [add_source(client, b"not zip", f"bad{i}.xlsx") for i in range(3)]
    check_ids(client, ids, restart=True)

    body = client.get("/api/import/skipped", headers=HEADERS).json()

    assert [r["display"] for r in body["results"]] == ["bad0.xlsx"]
    assert body["by_reason"] == {"unreadable": 3}


def test_check_exception_midway_keeps_judged_files_so_resume_does_not_self_duplicate(client, monkeypatch):
    from yakdong_rx import patients

    save_app_template(client)
    a = add_source(client, fake(chart=1), "a.xlsx")
    b = add_source(client, fake(chart=2), "b.xlsx")
    real = patients.lookup_by_chart_no

    def flaky(conn, chart_no, name):
        if chart_no == "2":
            raise RuntimeError("db locked")
        return real(conn, chart_no, name)

    monkeypatch.setattr(patients, "lookup_by_chart_no", flaky)
    with pytest.raises(RuntimeError):
        check_ids(client, [a, b], restart=True)
    monkeypatch.setattr(patients, "lookup_by_chart_no", real)

    # a는 본 키에 들어간 만큼 결과도 남았다 — 다시 판정하지 않으므로 자기 키에 중복으로 걸리지 않는다.
    assert importing.SESSION.results[a].status == "ok"
    assert check_ids(client, [a]) == []
    assert next_ids(client, "check") == [b]
    assert [r["status"] for r in check_ids(client, [b])] == ["ok"]


def test_imported_file_is_not_rejudged_or_overwritten_by_a_later_check(client):
    save_app_template(client)
    sid = add_source(client, fake())
    check_ids(client, [sid], restart=True)
    commit_ids(client, [sid])

    assert check_ids(client, [sid]) == []
    importing.SESSION.record([importing.FileResult(sid, "x.xlsx", "skipped", "duplicate")])

    assert importing.SESSION.results[sid].status == "imported"
    assert counts_of(client)["imported"] == 1


def test_uploaded_sources_keep_their_own_smaller_limit(client, monkeypatch):
    monkeypatch.setattr(importing, "MAX_UPLOADED_SOURCES", 1)
    add_source(client, b"x", "one.xlsx")

    response = upload(client, "/api/import/sources/upload", b"x", "two.xlsx")

    assert response.status_code == 409
    assert importing.MAX_SOURCES > 1


def test_rolled_back_commit_names_the_file_and_sets_it_aside(client, db_path, monkeypatch):
    from yakdong_rx import prescriptions

    save_app_template(client)
    sid = add_source(client, fake())
    check_ids(client, [sid], restart=True)

    def boom(*args, **kwargs):
        raise RuntimeError("insert failed")

    monkeypatch.setattr(prescriptions, "insert_imported", boom)
    batch = client.post("/api/import/begin", headers=HEADERS).json()["batch"]
    response = client.post("/api/import/commit", json={"batch": batch, "ids": [sid]}, headers=HEADERS)

    assert response.status_code == 500
    assert "「a.xlsx」" in response.json()["message"]  # 원인 파일을 화면에 알린다
    assert query(db_path, "SELECT COUNT(*) FROM prescription") == [(0,)]
    assert importing.SESSION.results[sid].reason == "import_failed"
    assert counts_of(client)["imported"] == 0
    assert next_ids(client, "commit") == []  # 다시 눌러도 같은 파일에서 또 실패하지 않는다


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


# ── 서식 갈래(ADR-007) ───────────────────────────────────────────────────────


def formula_file(name="가상탕", herb="황기", don=2) -> bytes:
    """서식용 xlsx(처방명·약재만) — 가짜 값."""
    wb = openpyxl.load_workbook(config.BUNDLED_TEMPLATE_PATH)
    ws = wb.worksheets[0]
    ws["G3"] = name
    ws["C5"] = herb
    ws["E5"] = don
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def add_formula(client, data: bytes, filename: str = "f.xlsx") -> dict:
    response = upload(client, "/api/import/sources/upload?kind=formula", data, filename)
    assert response.status_code == 200, response.text
    return response.json()


def seed_formula(db_path, name="가상탕", herb="감초"):
    from yakdong_rx import settings as settings_module
    from yakdong_rx import userformula
    from yakdong_rx.prescriptions import DraftItem

    with db.connect(db_path) as conn:
        userformula.save(
            conn,
            userformula.Draft(
                formula_name=name, formula_source="", chub_count="", dose_cc="", po_count="", don_to_gram="",
                items=(DraftItem(herb_name=herb, processing="", don="1"),), caution_tags=(),
            ),
            settings=settings_module.load_snapshot(conn),
            overwrite=False,
        )


def test_upload_with_kind_formula_marks_source_formula_and_default_is_patient(client):
    # Act
    formula = add_formula(client, formula_file())
    patient = upload(client, "/api/import/sources/upload", fake(), "p.xlsx").json()
    session = client.get("/api/import/session", headers=HEADERS).json()

    # Assert
    assert (formula["kind"], patient["kind"]) == ("formula", "patient")
    assert [(s["kind"]) for s in session["first_sources"]] == ["formula", "patient"]
    assert session["counts"]["by_kind"]["formula"]["total"] == 1
    assert session["counts"]["by_kind"]["patient"]["total"] == 1


def test_overwrite_route_all_true_selects_every_name_taken_and_skips_unqualified_ids(client, db_path):
    # Arrange
    save_app_template(client)
    seed_formula(db_path, "가상탕")
    seed_formula(db_path, "가상환")
    taken1 = add_formula(client, formula_file("가상탕"))["id"]
    taken2 = add_formula(client, formula_file("가상환"))["id"]
    fresh = add_formula(client, formula_file("새처방"))["id"]
    client.post("/api/import/check", json={"ids": [taken1, taken2, fresh], "restart": True}, headers=HEADERS)

    # Act — 번호 지정: 조건 안 맞는 번호는 응답에서 빠진다
    some = client.post(
        "/api/import/overwrite", json={"ids": [taken1, fresh, 9999], "on": True}, headers=HEADERS
    ).json()
    everything = client.post("/api/import/overwrite", json={"on": True, "all": True}, headers=HEADERS).json()
    session = client.get("/api/import/session", headers=HEADERS).json()
    undone = client.post("/api/import/overwrite", json={"on": False, "all": True}, headers=HEADERS).json()

    # Assert
    assert [r["id"] for r in some["results"]] == [taken1] and some["changed"] == 1
    assert some["results"][0]["overwrite"] is True and some["results"][0]["status"] == "ok"
    assert everything["changed"] == 1 and [r["id"] for r in everything["results"]] == [taken2]  # 이미 고른 것은 그대로
    assert session["counts"]["overwrite_selected"] == 2
    assert undone["changed"] == 2 and all(r["overwrite"] is False for r in undone["results"])


def test_skipped_route_lists_checked_name_taken_with_by_kind_reason(client, db_path):
    # Arrange
    save_app_template(client)
    seed_formula(db_path, "가상탕")
    taken = add_formula(client, formula_file("가상탕"))["id"]
    bad = add_source(client, b"not a zip", "bad.xlsx")
    client.post("/api/import/check", json={"ids": [taken, bad], "restart": True}, headers=HEADERS)
    client.post("/api/import/overwrite", json={"ids": [taken], "on": True}, headers=HEADERS)

    # Act
    body = client.get("/api/import/skipped", headers=HEADERS).json()

    # Assert
    assert [r["id"] for r in body["results"]] == [taken, bad]
    assert body["by_reason"] == {"name_taken": 1, "unreadable": 1}
    assert body["by_kind_reason"] == {"patient": {"unreadable": 1}, "formula": {"name_taken": 1}}


def test_formula_import_round_trip_saves_formula_and_replaces_chosen_one(client, db_path):
    # Arrange
    save_app_template(client)
    seed_formula(db_path, "가상탕", herb="감초")
    replace_id = add_formula(client, formula_file("가상탕", herb="황기"))["id"]
    new_id = add_formula(client, formula_file("새처방", herb="인삼"))["id"]
    patient_id = add_source(client, fake(), "p.xlsx")
    client.post("/api/import/check", json={"ids": [replace_id, new_id, patient_id], "restart": True}, headers=HEADERS)
    client.post("/api/import/overwrite", json={"ids": [replace_id], "on": True}, headers=HEADERS)
    batch = client.post("/api/import/begin", headers=HEADERS).json()["batch"]

    # Act
    response = client.post(
        "/api/import/commit", json={"batch": batch, "ids": [replace_id, new_id, patient_id]}, headers=HEADERS
    )

    # Assert
    assert response.status_code == 200, response.text
    by_id = {r["id"]: r for r in response.json()["results"]}
    assert by_id[replace_id]["status"] == "imported" and by_id[replace_id]["replaced"] is True
    assert by_id[new_id]["status"] == "imported" and by_id[new_id]["replaced"] is False
    assert by_id[new_id]["kind"] == "formula" and by_id[patient_id]["kind"] == "patient"
    assert query(
        db_path,
        "SELECT f.formula_name, i.herb_name FROM user_formula f JOIN user_formula_item i ON i.formula_id = f.id "
        "ORDER BY f.formula_name",
    ) == [("가상탕", "황기"), ("새처방", "인삼")]
    assert query(db_path, "SELECT COUNT(*) FROM prescription") == [(1,)]


def test_formula_flags_route_lists_flagged_formula_results_regardless_of_status(client):
    # Arrange — 도형 없는 파일은 복용주의 unknown 표시, 환자 갈래 파일은 싣지 않는다
    save_app_template(client)
    flagged = add_formula(client, formula_file("가상탕"))["id"]
    patient_id = add_source(client, fake(), "p.xlsx")
    client.post("/api/import/check", json={"ids": [flagged, patient_id], "restart": True}, headers=HEADERS)

    # Act
    body = client.get("/api/import/formula-flags", headers=HEADERS).json()

    # Assert
    assert [r["id"] for r in body["results"]] == [flagged]
    assert body["results"][0]["caution"] == "unknown" and body["results"][0]["caution_note"]
    assert body["truncated"] is False


def test_session_route_reports_hold_note_while_unchecked_formula_remains(client):
    # Arrange
    save_app_template(client)
    first = add_formula(client, formula_file("가상탕"))["id"]
    add_formula(client, formula_file("가상환"))
    client.post("/api/import/check", json={"ids": [first], "restart": True}, headers=HEADERS)

    # Act
    held = client.get("/api/import/session", headers=HEADERS).json()
    nxt = client.get("/api/import/next?stage=commit", headers=HEADERS).json()

    # Assert
    assert held["formula_hold_note"] == importing.FORMULA_HOLD_MESSAGE
    assert nxt == []


def test_formula_import_does_not_log_names(client, caplog):
    # Arrange
    caplog.set_level(logging.DEBUG)
    save_app_template(client)
    ids = [add_formula(client, formula_file("특이한처방명", herb="특이약재"), "특이파일.xlsx")["id"]]
    client.post("/api/import/check", json={"ids": ids, "restart": True}, headers=HEADERS)
    batch = client.post("/api/import/begin", headers=HEADERS).json()["batch"]

    # Act
    client.post("/api/import/commit", json={"batch": batch, "ids": ids}, headers=HEADERS)

    # Assert
    for secret in ("특이한처방명", "특이약재", "특이파일"):
        assert secret not in caplog.text
