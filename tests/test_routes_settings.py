"""설정 HTTP API — 토큰·출처 검사를 지나는 왕복. 가짜 값만 쓴다."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from yakdong_rx import app as app_module
from yakdong_rx import __version__, config, update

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


def get(client, path):
    return client.get(path, headers=HEADERS)


def put(client, body):
    return client.put("/api/settings", json=body, headers=HEADERS)


def put_body(client, **overrides) -> dict:
    """지금 GET 응답을 PUT 본문 모양으로 되돌린 것 — 화면이 하는 그대로."""
    current = get(client, "/api/settings").json()
    body = {
        key: current[key]
        for key in (
            "don_to_gram", "liquid1_coef", "liquid1_const", "liquid2_coef", "liquid2_const",
            "liquid2_enabled", "auto_calc_default", "payment_print", "mono_print",
            "export_dir", "template_path", "name_format",
        )
    }
    body["kinds"] = [
        {k: kind[k] for k in ("slot", "name", "chub_count", "dose_cc", "po_count")}
        for kind in current["kinds"]
    ]
    body["backup_dir"] = None if current["boot"]["backup_dir_is_default"] else current["boot"]["backup_dir"]
    body["backup_keep"] = current["boot"]["backup_keep"]
    body["auto_update"] = current["boot"]["auto_update"]
    body.update(overrides)
    return body


def kind_rows(*rows: tuple[str, str, str, str]) -> list[dict]:
    """(이름, 첩수, 용량, 포수) 행들을 슬롯 1부터 채우고 나머지 슬롯은 비운다."""
    out = [
        {"slot": i, "name": n, "chub_count": c, "dose_cc": d, "po_count": p}
        for i, (n, c, d, p) in enumerate(rows, start=1)
    ]
    out += [
        {"slot": i, "name": "", "chub_count": "", "dose_cc": "", "po_count": ""}
        for i in range(len(rows) + 1, 6)
    ]
    return out


# ── 저장 왕복 ────────────────────────────────────────────────────────────────


def test_saved_settings_flow_into_prescription_options(client):
    """설정에서 저장한 환산·식·약종이 처방전 화면 첫 읽기에 그대로 나온다(J4)."""
    # Arrange
    five = [
        ("한재", "20", "120", "42"),
        ("반재", "10", "120", "21"),
        ("삼재", "7", "100", "14"),
        ("사재", "5", "90", "10"),
        ("오재", "3", "80", "6"),
    ]
    body = put_body(
        client,
        don_to_gram="3.75",
        liquid1_coef="1.35",
        liquid1_const="800",
        liquid2_coef="2",
        liquid2_const="300",
        kinds=kind_rows(*five),
    )

    # Act
    saved = put(client, body)
    options = get(client, "/api/prescription/options").json()
    after = get(client, "/api/settings").json()

    # Assert
    assert saved.status_code == 200, saved.text
    assert saved.json() == after
    assert (after["liquid1_coef"], after["liquid1_const"]) == ("1.35", "800")
    assert (after["liquid2_coef"], after["liquid2_const"]) == ("2", "300")
    assert options["new_draft"]["don_to_gram"] == "3.75"
    assert [(k["name"], k["chub_count"], k["dose_cc"], k["po_count"]) for k in options["kinds"]] == five


def test_filling_only_two_kinds_shows_only_two_in_options(client):
    # Arrange
    two = [("한재", "20", "120", "42"), ("반재", "10", "120", "21")]

    # Act
    response = put(client, put_body(client, kinds=kind_rows(*two)))
    options = get(client, "/api/prescription/options").json()
    after = get(client, "/api/settings").json()

    # Assert
    assert response.status_code == 200, response.text
    assert [k["name"] for k in options["kinds"]] == ["한재", "반재"]
    # 비운 약종은 설정 화면에서 빈 문자열로 돌아온다(0이 아니다).
    assert after["kinds"][2]["chub_count"] == ""


def test_options_follow_liquid2_enabled_setting(client):
    # Arrange — 기본값은 켬
    before = get(client, "/api/prescription/options").json()

    # Act
    response = put(client, put_body(client, liquid2_enabled=False))
    after = get(client, "/api/prescription/options").json()

    # Assert
    assert response.status_code == 200, response.text
    assert before["liquid2_enabled"] is True
    assert after["liquid2_enabled"] is False


def test_options_follow_print_settings(client):
    # Arrange — 앱 안 인쇄도 발행과 같은 두 설정을 따른다(결제 정보 인쇄·흑백 인쇄)
    before = get(client, "/api/prescription/options").json()

    # Act
    response = put(client, put_body(client, payment_print=not before["payment_print"], mono_print=not before["mono_print"]))
    after = get(client, "/api/prescription/options").json()

    # Assert
    assert response.status_code == 200, response.text
    assert after["payment_print"] is (not before["payment_print"])
    assert after["mono_print"] is (not before["mono_print"])


def test_payment_print_false_persists(client):
    # Arrange
    assert get(client, "/api/settings").json()["payment_print"] is True

    # Act
    response = put(client, put_body(client, payment_print=False))

    # Assert
    assert response.status_code == 200, response.text
    assert get(client, "/api/settings").json()["payment_print"] is False


def test_export_dir_saves_absolute_path_and_null_returns_to_app_default(client, tmp_path):
    # Arrange
    out = tmp_path / "out"
    out.mkdir()

    # Act
    saved = put(client, put_body(client, export_dir=str(out)))
    after_save = get(client, "/api/settings").json()
    reset = put(client, put_body(client, export_dir=None))
    after_reset = get(client, "/api/settings").json()

    # Assert
    assert saved.status_code == 200, saved.text
    assert after_save["export_dir"] == str(out.resolve())
    assert reset.status_code == 200, reset.text
    assert after_reset["export_dir"] is None
    assert after_reset["default_export_dir"] == str(config.DEFAULT_EXPORT_DIR)


def test_stale_template_path_does_not_block_saving_settings(client, db_path, tmp_path):
    # Arrange — 서식 파일 칸은 화면에서 숨겼다. 예전에 저장한 서식이 지워져도 설정 저장이 막히면 안 된다.
    gone = tmp_path / "지워진서식.xlsx"
    with sqlite3.connect(db_path) as raw:
        raw.execute("UPDATE app_setting SET template_path = ?", (str(gone),))

    # Act
    response = put(client, put_body(client, payment_print=False))

    # Assert
    assert response.status_code == 200, response.text
    assert get(client, "/api/settings").json()["payment_print"] is False
    with sqlite3.connect(db_path) as raw:
        assert raw.execute("SELECT template_path FROM app_setting").fetchone()[0] == str(gone)


# ── 거절 ─────────────────────────────────────────────────────────────────────


def test_rejection_lists_every_bad_field_and_saves_nothing(client):
    # Arrange
    before = get(client, "/api/settings").json()
    kinds = kind_rows(("한재", "20", "120", "4.5"))
    body = put_body(client, don_to_gram="", payment_print=False, kinds=kinds)

    # Act
    response = put(client, body)
    after = get(client, "/api/settings").json()

    # Assert
    assert response.status_code == 422
    errors = response.json()["errors"]
    fields = [e["field"] for e in errors]
    assert "don_to_gram" in fields
    assert any("po_count" in f for f in fields)
    assert all(e["reason"] and e["message"] for e in errors)
    # 하나라도 걸리면 같이 보낸 다른 칸도 저장되지 않는다.
    assert after == before


def test_unknown_key_in_put_body_is_rejected_and_boot_db_path_unchanged(client, boot_settings, db_path):
    # Arrange
    boot_file = config.boot_settings_path()
    before = json.loads(boot_file.read_text(encoding="utf-8"))
    body = put_body(client)
    body["db_path"] = "/tmp/elsewhere.db"

    # Act
    response = put(client, body)

    # Assert
    assert response.status_code == 422
    assert json.loads(boot_file.read_text(encoding="utf-8")) == before
    assert before["db_path"] == str(db_path)
    assert get(client, "/api/settings").json()["boot"]["db_path"] == str(db_path)


def test_boot_carries_running_version(client):
    # Act
    boot = get(client, "/api/settings").json()["boot"]

    # Assert
    assert boot["version"] == __version__


# ── 파일 이름 예시 ───────────────────────────────────────────────────────────


def test_name_preview_returns_example_with_fake_values(client):
    # Arrange
    body = {"name_format": "{날짜}_{차트번호}_{이름}"}

    # Act
    response = client.post("/api/settings/name-preview", json=body, headers=HEADERS)

    # Assert
    assert response.status_code == 200
    data = response.json()
    assert data["error"] is None
    assert data["example"].endswith(".xlsx")
    assert "0001" in data["example"]
    assert "홍길동" in data["example"]


def test_name_preview_without_placeholder_reports_name_format_field(client):
    # Act
    response = client.post(
        "/api/settings/name-preview", json={"name_format": "처방전"}, headers=HEADERS
    )

    # Assert
    assert response.status_code == 200
    data = response.json()
    assert data["example"] is None
    assert data["error"]["field"] == "name_format"


# ── 인증 ─────────────────────────────────────────────────────────────────────


def test_get_settings_without_token_is_unauthorized(client):
    # Act
    response = client.get("/api/settings", headers={"sec-fetch-site": "same-origin"})

    # Assert
    assert response.status_code == 401


# ── 받기 알림 창구(008-N2) ───────────────────────────────────────────────────


def test_update_status_without_token_is_unauthorized(client):
    # Act
    response = client.get("/api/settings/update-status", headers={"sec-fetch-site": "same-origin"})

    # Assert
    assert response.status_code == 401


def test_update_status_returns_only_three_fields_from_counters(client, monkeypatch):
    # Arrange
    monkeypatch.setattr(update, "enabled_here", lambda: True)
    monkeypatch.setattr(update, "_notice_started", 4)
    monkeypatch.setattr(update, "_notice_ready", 2)

    # Act
    response = get(client, "/api/settings/update-status")

    # Assert
    assert response.status_code == 200
    assert response.json() == {"active": True, "started": 4, "ready": 2}


def test_update_status_is_false_zero_zero_when_not_windows_installer(client, monkeypatch):
    # Arrange
    monkeypatch.setattr(update, "enabled_here", lambda: False)
    monkeypatch.setattr(update, "_notice_started", 4)
    monkeypatch.setattr(update, "_notice_ready", 2)

    # Act
    response = get(client, "/api/settings/update-status")

    # Assert
    assert response.json() == {"active": False, "started": 0, "ready": 0}


def test_update_status_is_false_zero_zero_when_auto_update_is_off(client, boot_settings, monkeypatch):
    # Arrange
    monkeypatch.setattr(update, "enabled_here", lambda: True)
    monkeypatch.setattr(update, "_notice_started", 4)
    monkeypatch.setattr(update, "_notice_ready", 2)
    monkeypatch.setattr(config, "auto_update", lambda: False)

    # Act
    response = get(client, "/api/settings/update-status")

    # Assert
    assert response.json() == {"active": False, "started": 0, "ready": 0}


def test_update_status_is_false_zero_zero_when_boot_settings_are_broken(client, monkeypatch):
    # Arrange
    monkeypatch.setattr(update, "enabled_here", lambda: True)
    monkeypatch.setattr(update, "_notice_started", 4)
    monkeypatch.setattr(update, "_notice_ready", 2)

    def broken():
        raise config.BootSettingsError("깨짐")

    monkeypatch.setattr(config, "auto_update", broken)

    # Act
    response = get(client, "/api/settings/update-status")

    # Assert
    assert response.status_code == 200
    assert response.json() == {"active": False, "started": 0, "ready": 0}


def test_update_status_touches_no_fetch_and_no_state_file(client, tmp_path, monkeypatch):
    # Arrange
    monkeypatch.setattr(update, "enabled_here", lambda: True)
    monkeypatch.setattr(config, "UPDATE_DIR", tmp_path / "update")

    def forbidden(*args, **kwargs):
        raise AssertionError("창구가 업데이트 동작을 불렀다")

    monkeypatch.setattr(update, "_fetch", forbidden)
    monkeypatch.setattr(update, "save_state", forbidden)
    monkeypatch.setattr(update, "load_state", forbidden)

    # Act
    response = get(client, "/api/settings/update-status")

    # Assert
    assert response.status_code == 200
    assert not (tmp_path / "update").exists()


def test_update_status_ignores_query_and_body(client, monkeypatch):
    # Arrange
    monkeypatch.setattr(update, "enabled_here", lambda: True)
    monkeypatch.setattr(update, "_notice_started", 4)
    monkeypatch.setattr(update, "_notice_ready", 2)
    plain = get(client, "/api/settings/update-status").json()

    # Act
    response = client.request(
        "GET", "/api/settings/update-status?active=false&started=99&ready=99",
        json={"active": False, "started": 99, "ready": 99}, headers=HEADERS,
    )

    # Assert
    assert response.status_code == 200
    assert response.json() == plain == {"active": True, "started": 4, "ready": 2}
