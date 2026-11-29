"""오류 보고 파일(003-N10) — 넣는 것은 넷뿐이고 환자·처방·경로는 한 글자도 실리지 않는다. 가짜 값만 쓴다."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from yakdong_rx import app as app_module
from yakdong_rx import config, db, opener, report, settings

TOKEN = "test-token-0123456789"
HEADERS = {"x-yakdong-token": TOKEN, "sec-fetch-site": "same-origin"}

FAKE_NAME = "홍길동"
FAKE_CHART = "98765"
FAKE_HERB = "황기"


@pytest.fixture
def folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    logs = tmp_path / "로그"
    reports = tmp_path / "보고"
    logs.mkdir()
    monkeypatch.setattr(config, "LOG_DIR", logs)
    monkeypatch.setattr(config, "REPORT_DIR", reports)
    return {"logs": logs, "reports": reports}


@pytest.fixture
def client(tmp_path: Path, boot_settings, folders):
    db_path = tmp_path / "rx.db"
    backup_dir = tmp_path / "보관소"
    backup_dir.mkdir()
    boot_settings({"db_path": str(db_path), "backup_dir": str(backup_dir)})
    application = app_module.create_app(frozen=False, web_dir=tmp_path / "no-build")
    application.state.api_token = TOKEN
    with TestClient(application, base_url="http://127.0.0.1") as test_client:
        test_client.db_path = db_path  # type: ignore[attr-defined]
        yield test_client


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    calls: list[Path] = []
    monkeypatch.setattr(opener, "open_path", lambda path: calls.append(path))
    return calls


def _post(client, path, body=None):
    return client.post(path, json=body or {}, headers=HEADERS)


def _fill_with_patient_data(client, tmp_path: Path) -> Path:
    """환자 등록·처방 저장·발행까지 해 DB·발행 폴더·로그에 가짜 환자 값이 들어 있게 한다."""
    export_dir = tmp_path / "발행폴더"
    export_dir.mkdir()
    with db.connect(client.db_path) as conn:
        settings.save_settings(conn, {"export_dir": str(export_dir)})
    pid = _post(client, "/api/patients", {"chart_no": FAKE_CHART, "name": FAKE_NAME}).json()["id"]
    draft = {
        "pres_date": "2026.1.5", "chub_count": "2", "dose_cc": "100", "po_count": "3",
        "don_to_gram": "4", "items": [{"herb_name": FAKE_HERB, "processing": "", "don": "3.75"}],
        "liquid": {"liquid_source": "auto"},
    }
    rid = _post(client, "/api/prescription", {"patient_id": pid, "draft": draft}).json()["prescription"]["id"]
    exported = _post(client, f"/api/prescription/{rid}/export")
    assert exported.status_code == 200, exported.text
    return export_dir / exported.json()["file_name"]


def _write_log(logs: Path, exported_file: Path) -> None:
    """로그 규칙이 어긋난 날을 흉내 낸다 — 문구와 가짜 예외 줄에 환자 값·경로가 섞여 있다."""
    (logs / "app.log").write_text(
        "\n".join([
            f"2026-11-19 10:00:00,001 ERROR yakdong_rx.publish: 발행 실패 {FAKE_NAME} {FAKE_CHART} {exported_file}",
            "KeyError at export.py:120 <- publish.py:88",
            f"2026-11-19 10:00:01,002 ERROR yakdong_rx.publish: {FAKE_HERB}",
            f"ValueError at {FAKE_NAME}.py:3",
            f"ValueError at export.py:3 {FAKE_CHART}",
            "2026-11-19 10:00:02,003 WARNING yakdong_rx.app: 토큰 없는 요청 거절 (method=GET)",
        ]) + "\n",
        encoding="utf-8",
    )


def test_report_file_has_no_patient_prescription_or_path_values(client, tmp_path, folders):
    # Arrange
    exported_file = _fill_with_patient_data(client, tmp_path)
    _write_log(folders["logs"], exported_file)

    # Act
    response = _post(client, "/api/common/error-report")

    # Assert
    assert response.status_code == 200, response.text
    name = response.json()["file_name"]
    assert set(response.json()) == {"file_name"}
    text = (folders["reports"] / name).read_text(encoding="utf-8")
    for forbidden in (FAKE_NAME, FAKE_CHART, FAKE_HERB, exported_file.name, str(tmp_path), "발행폴더", "보관소", "rx.db"):
        assert forbidden not in text, forbidden
    # 예외 줄 중 종류·자리만으로 된 것 하나만 옮겨진다.
    assert "2026-11-19 10:00:00 yakdong_rx.publish: KeyError at export.py:120 <- publish.py:88" in text
    assert "ValueError" not in text


def test_report_file_lists_exactly_what_the_card_shows(client, folders):
    contents = client.get("/api/common/error-report", headers=HEADERS).json()

    name = _post(client, "/api/common/error-report").json()["file_name"]
    text = (folders["reports"] / name).read_text(encoding="utf-8")

    assert {k: contents[k] for k in ("included", "excluded")} == {
        "included": list(report.INCLUDED),
        "excluded": list(report.EXCLUDED),
    }
    for item in report.INCLUDED:
        assert f"- {item}" in text and f"[{item}]" in text
    for item in report.EXCLUDED:
        assert f"- {item}" in text
    assert "(없음)" in text  # 로그가 비었으면 오류 칸은 「없음」


def test_free_text_settings_are_not_copied(client, folders):
    """파일 이름 형식 사이에 친 글자와 약종 이름은 사람이 친 글자라 옮기지 않는다."""
    with db.connect(client.db_path) as conn:
        settings.save_settings(conn, {"name_format": f"{FAKE_NAME}한의원_{{날짜}}_{{이름}}"})
        conn.execute("UPDATE medicine_kind SET name = ? WHERE slot = 1", (f"{FAKE_HERB}환",))
        conn.commit()

    text = report.render(datetime(2026, 11, 19, 12, 0, 0))

    assert FAKE_NAME not in text and FAKE_HERB not in text
    assert "파일 이름 형식의 자리표시: {날짜} {이름}" in text
    assert "약종 1: 이름 있음" in text


def test_report_is_made_even_when_settings_cannot_be_read(client, folders, monkeypatch):
    def broken(*_args, **_kwargs):
        raise RuntimeError(f"{FAKE_NAME} 잠김")

    monkeypatch.setattr(settings, "load_snapshot", broken)

    name = _post(client, "/api/common/error-report").json()["file_name"]

    text = (folders["reports"] / name).read_text(encoding="utf-8-sig")
    assert "(읽지 못함 — RuntimeError)" in text
    assert FAKE_NAME not in text


def test_recent_errors_read_rotated_logs_oldest_first_and_keep_the_latest_only(folders):
    def record(second: int, where: str) -> str:
        return f"2026-11-19 10:00:{second:02d},000 ERROR yakdong_rx.app: x\nKeyError at {where}:1\n"

    (folders["logs"] / "app.log.1").write_text(
        "".join(record(s, f"old{s}.py") for s in range(15)), encoding="utf-8"
    )
    (folders["logs"] / "app.log").write_text(
        "".join(record(s, f"new{s}.py") for s in range(15, 30))
        # 머리와 예외 줄 사이에 다른 줄이 끼면(문구가 여러 줄) 받지 않는다.
        + "2026-11-19 10:00:59,000 ERROR yakdong_rx.app: a\nb\nKeyError at tail.py:1\n",
        encoding="utf-8",
    )

    errors = report.recent_errors()

    assert len(errors) == 20
    assert errors[0].endswith("KeyError at old10.py:1")
    assert errors[-1].endswith("KeyError at new29.py:1")
    assert not any("tail.py" in line for line in errors)


def test_same_second_report_does_not_overwrite(folders, client):
    stamp = datetime(2026, 11, 19, 12, 0, 0)
    report.make(stamp)

    with pytest.raises(report.ReportFailed):
        report.make(stamp)


def test_contents_lists_the_server_channel_table_with_https_urls(client):
    response = client.get("/api/common/error-report", headers=HEADERS)

    channels = response.json()["channels"]
    assert channels == [
        {"key": c.key, "label": c.label, "url": c.url, "note": c.note} for c in report.CHANNELS
    ]
    assert channels and all(c["url"].startswith("https://") for c in channels)


def test_account_free_google_form_channel_comes_first():
    # 계정 없는 창구가 앞이다 — 소개 웹페이지 신고 칸과 같은 순서(011-N21)
    first = report.CHANNELS[0]
    assert first.key == "google-form"
    assert first.url.startswith("https://forms.gle/")
    assert [c.key for c in report.CHANNELS] == ["google-form", "github"]


def test_channel_open_passes_only_the_table_url_even_if_body_carries_another(client, monkeypatch):
    urls: list[str] = []
    monkeypatch.setattr(opener, "open_url", lambda url: urls.append(url) or True)
    expected = next(c.url for c in report.CHANNELS if c.key == "github")

    response = _post(client, "/api/common/error-report/channel/github/open", {"url": "https://evil.example"})

    assert response.json() == {"opened": True}
    assert urls == [expected]


def test_channel_open_unknown_key_is_404_and_opens_nothing(client, monkeypatch):
    urls: list[str] = []
    monkeypatch.setattr(opener, "open_url", lambda url: urls.append(url) or True)

    response = _post(client, "/api/common/error-report/channel/nope/open")

    assert response.status_code == 404
    assert urls == []


def test_channel_open_reports_not_opened_when_browser_call_raises(client, monkeypatch):
    def broken(url):
        raise OSError("브라우저 없음")

    monkeypatch.setattr(opener, "open_url", broken)

    response = _post(client, "/api/common/error-report/channel/github/open")

    assert response.status_code == 200
    assert response.json() == {"opened": False}


def test_channel_open_without_token_is_rejected(client, monkeypatch):
    urls: list[str] = []
    monkeypatch.setattr(opener, "open_url", lambda url: urls.append(url) or True)

    response = client.post("/api/common/error-report/channel/github/open", json={})

    assert response.status_code == 401
    assert urls == []


def test_open_folder_opens_only_the_report_folder(client, folders, opened):
    assert _post(client, "/api/common/error-report/folder/open").json() == {"opened": False}
    _post(client, "/api/common/error-report")

    response = _post(client, "/api/common/error-report/folder/open", {"path": "/etc"})

    assert response.json() == {"opened": True}
    assert opened == [folders["reports"]]
