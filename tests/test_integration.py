"""통합 테스트 — 트랙 A(데이터층)·B(시트 대응표)·C(배선)의 결합부.

단위 트랙은 각자 자기 파일만 덮었다. 여기서는 그 파일들이 실제로 한 줄로 이어지는지를
확인한다: ``config``(부트 설정) → ``db.open_or_die``(기동 게이트) →
``backup``(기동·종료 백업) → ``settings.load_snapshot``(앱 설정) → ``app`` lifespan →
``routes_common``(요청 스코프) → ``GET /api/common/boot`` 응답.

`03_plan.md` Testing Strategy의 "Integration(설계도)" 절이 이 파일의 지시문이다.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from starlette.testclient import TestClient

from yakdong_rx import backup, config, db, routes_common, settings

_TOKEN = "integration-token"
_AUTH = {"x-yakdong-token": _TOKEN}


@pytest.fixture(autouse=True)
def _app_token(monkeypatch):
    from yakdong_rx.app import app

    monkeypatch.setattr(app.state, "api_token", _TOKEN, raising=False)


@pytest.fixture
def wired_boot_settings(tmp_path: Path, boot_settings):
    """DB 자리와 쓰기 가능한 백업 폴더를 가리키는 부트 설정. 백업 폴더는 미리 만든다."""
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    db_file = tmp_path / "rx.db"
    boot_settings({"db_path": str(db_file), "backup_dir": str(backup_dir)})
    return db_file, backup_dir


# ── ② 새 DB를 만들면 알림이 실린다 — config → open_or_die → lifespan → /api/common/boot ──


def test_new_db_notice_reaches_boot_api_through_a_real_request(wired_boot_settings):
    """조용히 빈 목록을 주지 않는다 — `db_created` 사실이 실제 HTTP 요청 경로를 타고
    첫 화면이 읽는 `GET /api/common/boot` 응답까지 실제로 도달하는지 확인한다."""
    db_file, _ = wired_boot_settings
    assert not db_file.exists()  # 기동 전에는 아직 없다 — 이번 기동이 새로 만든다

    from yakdong_rx.app import app

    with TestClient(app, base_url="http://127.0.0.1") as client:
        response = client.get("/api/common/boot", headers=_AUTH)

    assert response.status_code == 200
    assert db_file.exists()
    assert response.json()["notices"] == [{"code": "db_created", "db_path": str(db_file)}]


def test_existing_db_carries_no_notice(wired_boot_settings):
    """이미 있는 DB로 다시 기동하면 알림이 실리지 않는다 — 매번 알림이 뜨는 회귀를 잡는다."""
    db_file, _ = wired_boot_settings
    db.open_or_die(db_file)  # 먼저 한 번 만들어 둔다

    from yakdong_rx.app import app

    with TestClient(app, base_url="http://127.0.0.1") as client:
        response = client.get("/api/common/boot", headers=_AUTH)

    assert response.status_code == 200
    assert response.json()["notices"] == []


# ── ④ user_version이 높으면 앱이 뜨지 않고 사유가 남는다 ─────────────────────────


def test_schema_too_new_prevents_the_app_from_starting(wired_boot_settings):
    db_file, _ = wired_boot_settings
    with db.connect(db_file) as conn:
        conn.executescript(config.SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.execute("PRAGMA user_version = 999")
        conn.commit()

    from yakdong_rx.app import app

    with pytest.raises(db.SchemaTooNewError):
        with TestClient(app, base_url="http://127.0.0.1"):
            pass
    # 설치본은 표준 오류가 보이지 않는다 — 실행기가 이 자리를 읽어 상자로 보인다(ADR-002 1-4).
    assert isinstance(app.state.startup_error, db.SchemaTooNewError)


# ── 백업이 기동 시점에 실제로 한 번 돌고 사본이 만들어진다(정상 경로) ─────────────


def test_startup_backup_actually_runs_once_and_leaves_a_copy(wired_boot_settings):
    db_file, backup_dir = wired_boot_settings

    from yakdong_rx.app import app

    with TestClient(app, base_url="http://127.0.0.1") as client:
        response = client.get("/health")
        backup_result = app.state.backup_result

    assert response.status_code == 200
    assert backup_result == "ok"
    assert len(backup.list_backups(backup_dir, backup.STARTUP_LABEL)) == 1


# ── 종료 백업 — 창을 닫으면(lifespan 종료) 정상 종료마다 사본이 생긴다(ADR-002 7-4) ──


def test_exit_backup_runs_on_every_shutdown_without_interval_skip(
    wired_boot_settings, monkeypatch
):
    _, backup_dir = wired_boot_settings

    from datetime import datetime

    from yakdong_rx.app import app

    # 백업 이름은 초 단위라 같은 초 안의 두 번째 닫기가 이름을 덮는다 — 시각을 1분 띄운다.
    stamps = iter([datetime(2026, 10, 3, 9, m) for m in range(10)])
    monkeypatch.setattr(
        backup, "datetime", type("_Clock", (), {"now": staticmethod(lambda: next(stamps))})
    )

    for _ in range(2):  # 한 시간 안에 두 번 닫아도 둘 다 뜬다
        with TestClient(app, base_url="http://127.0.0.1") as client:
            client.get("/health")
        assert app.state.exit_backup_result == "ok"

    assert len(backup.list_backups(backup_dir, backup.EXIT_LABEL)) == 2
    assert len(backup.list_backups(backup_dir, backup.STARTUP_LABEL)) == 1  # 기동은 건너뛰기 유지


# ── ③ 백업 폴더에 접근할 수 없으면 기동 백업이 실패하지만 앱은 뜬다 ────────────────


def test_unreachable_backup_folder_fails_backup_without_blocking_boot(
    tmp_path: Path, boot_settings
):
    db_file = tmp_path / "rx.db"
    missing_backup_dir = tmp_path / "does-not-exist"
    boot_settings({"db_path": str(db_file), "backup_dir": str(missing_backup_dir)})

    from yakdong_rx.app import app

    with TestClient(app, base_url="http://127.0.0.1") as client:
        response = client.get("/health")
        backup_result = app.state.backup_result

    assert response.status_code == 200
    assert db_file.exists()  # 기동 게이트는 정상적으로 DB를 만들었다
    assert backup_result == "failed"


# ── ⑤ 설정을 저장하면 다음 요청부터 새 값이고 재시작이 필요 없다 ──────────────────


def test_saved_setting_is_visible_to_the_next_snapshot_without_restart(
    wired_boot_settings,
):
    db_file, _ = wired_boot_settings
    db.open_or_die(db_file)

    before = routes_common.settings_snapshot()
    assert before.don_to_gram == 4.0

    with db.connect(db_file) as conn:
        settings.save_settings(conn, {"don_to_gram": "5.5"})

    after = routes_common.settings_snapshot()

    assert after.don_to_gram == 5.5
    assert before.don_to_gram == 4.0  # 앞서 만든 스냅샷은 불변이라 그대로다
