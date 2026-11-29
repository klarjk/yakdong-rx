"""환자 검색·고치기 HTTP API(001-N8) — 토큰·출처 검사를 지나는 왕복. 가짜 값만 쓴다."""
from __future__ import annotations

from pathlib import Path

import pytest
from starlette.testclient import TestClient

from yakdong_rx import app as app_module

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


def post(client, path, body):
    return client.post(path, json=body, headers=HEADERS)


def put(client, path, body):
    return client.put(path, json=body, headers=HEADERS)


def get(client, path, **params):
    return client.get(path, params=params, headers=HEADERS)


def register(client, chart_no="0001", name="홍길동") -> int:
    response = post(client, "/api/patients", {"chart_no": chart_no, "name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def draft_body() -> dict:
    return {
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


def save_rx(client, patient_id):
    response = post(client, "/api/prescription", {"patient_id": patient_id, "draft": draft_body()})
    assert response.status_code == 200, response.text
    return response.json()["prescription"]


def test_search_returns_last_prescription_date_in_screen_format_without_zero_padding(client):
    pid = register(client)
    other = register(client, "0002", "김철수")
    save_rx(client, pid)

    response = get(client, "/api/patients", q="")

    assert response.status_code == 200
    body = response.json()
    assert body["more"] is False
    assert body["patients"] == [
        {"patient": {"id": pid, "chart_no": "1", "name": "홍길동"}, "last_date": "2026.1.5"},
        {"patient": {"id": other, "chart_no": "2", "name": "김철수"}, "last_date": None},
    ]


def test_put_updates_patient_and_returns_new_ref(client):
    pid = register(client)

    response = put(client, f"/api/patients/{pid}", {"chart_no": "0002", "name": "김철수"})

    assert response.status_code == 200
    assert response.json() == {"id": pid, "chart_no": "2", "name": "김철수"}
    assert get(client, f"/api/patients/{pid}").json()["name"] == "김철수"


def test_put_with_another_patients_chart_no_is_422_with_message_and_changes_nothing(client):
    first = register(client)
    register(client, "0002", "김철수")

    response = put(client, f"/api/patients/{first}", {"chart_no": "0002", "name": "홍길동"})

    assert response.status_code == 422
    assert response.json()["message"]
    assert response.json()["field"] == "chart_no"
    assert get(client, f"/api/patients/{first}").json()["chart_no"] == "1"


def test_put_with_blank_name_is_422_with_message(client):
    pid = register(client)

    response = put(client, f"/api/patients/{pid}", {"chart_no": "0001", "name": "  "})

    assert response.status_code == 422
    assert response.json()["message"]
    assert response.json()["field"] == "name"


def test_post_rejection_names_the_offending_field(client):
    blank_name = post(client, "/api/patients", {"chart_no": "0001", "name": ""})
    long_name = post(client, "/api/patients", {"chart_no": "0001", "name": "가" * 41})
    blank_no = post(client, "/api/patients", {"chart_no": " ", "name": "홍길동"})
    register(client)
    duplicate = post(client, "/api/patients", {"chart_no": "0001", "name": "김철수"})

    assert [r.status_code for r in (blank_name, long_name, blank_no, duplicate)] == [422] * 4
    assert [r.json()["field"] for r in (blank_name, long_name, blank_no, duplicate)] == [
        "name", "name", "chart_no", "chart_no",
    ]


def test_put_for_unknown_patient_is_404(client):
    response = put(client, "/api/patients/999", {"chart_no": "0001", "name": "홍길동"})

    assert response.status_code == 404
    assert response.json()["message"]


def test_patient_id_beyond_sqlite_integer_range_is_422_not_500(client):
    huge = f"/api/patients/{2**70}"

    put_response = put(client, huge, {"chart_no": "0001", "name": "홍길동"})
    get_response = get(client, huge)

    assert put_response.status_code == 422
    assert get_response.status_code == 422


def test_search_and_put_without_token_are_401(client):
    pid = register(client)
    no_token = {"sec-fetch-site": "same-origin"}

    searched = client.get("/api/patients", params={"q": ""}, headers=no_token)
    updated = client.put(
        f"/api/patients/{pid}", json={"chart_no": "0009", "name": "홍길동"}, headers=no_token
    )

    assert searched.status_code == 401
    assert updated.status_code == 401
    assert get(client, f"/api/patients/{pid}").json()["chart_no"] == "1"


def test_leading_zero_chart_no_round_trip_register_lookup_save_and_search(client):
    """ADR-003 §1-5 왕복 — `0123`으로 등록 → 저장값 `"123"` → 세 꼴로 찾아 같은 환자 → 처방 행 `"123"`."""
    # Arrange / Act — 등록 → 조회 → 처방 저장 → 검색
    pid = register(client, "0123", "홍길동")
    looked = [
        get(client, "/api/patients/lookup", chart_no=typed).json()
        for typed in ("123", "0123", "00123")
    ]
    saved = save_rx(client, pid)
    searched = get(client, "/api/patients", q="00123").json()

    # Assert — 문자열 동등 비교
    assert all(item["status"] == "found" and item["patient"]["id"] == pid for item in looked)
    assert looked[0]["patient"]["chart_no"] == "123"
    assert saved["patient_no"] == "123"
    assert [p["patient"]["chart_no"] for p in searched["patients"]] == ["123"]


def test_chart_no_conflicts_is_an_empty_group_list_on_an_empty_database(client):
    response = get(client, "/api/patients/chart-no-conflicts")

    assert response.status_code == 200  # `/{patient_id}`가 먼저 잡았다면 422다
    assert response.json() == {"groups": []}


def test_chart_no_conflicts_lists_pending_group_with_normal_row_first(client, db_path):
    # Arrange — 정리 대기 행은 API로 만들 수 없으므로 원시 INSERT
    import sqlite3

    with sqlite3.connect(db_path) as raw:
        raw.execute("INSERT INTO patient (chart_no, name) VALUES ('123', '김철수')")
        raw.execute("INSERT INTO patient (chart_no, name) VALUES ('0123', '홍길동')")

    # Act
    response = get(client, "/api/patients/chart-no-conflicts")

    # Assert
    assert response.status_code == 200
    groups = response.json()["groups"]
    assert [[p["chart_no"] for p in group] for group in groups] == [["123", "0123"]]
    assert [p["name"] for p in groups[0]] == ["김철수", "홍길동"]


def test_chart_no_conflicts_without_token_is_401(client):
    response = client.get("/api/patients/chart-no-conflicts", headers={"sec-fetch-site": "same-origin"})

    assert response.status_code == 401


def test_validation_error_does_not_echo_submitted_values(client):
    # 모양이 틀린 요청의 422가 보낸 값을 되돌려 주지 않는다 — 환자 이름이 응답·화면 엔진에 다시 실리지 않게(대장 #27)
    response = post(client, "/api/patients", {"chart_no": "0001", "name": ["홍길동"]})

    assert response.status_code == 422
    assert "홍길동" not in response.text
    errors = response.json()["detail"]
    assert errors and all(set(e) == {"type", "loc", "msg"} for e in errors)
    assert errors[0]["loc"][-1] == "name"
