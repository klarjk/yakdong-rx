"""온라인 백업·회전·잠금 어댑터·기동 백업."""
from __future__ import annotations

import os
import sqlite3
import sys
import time
from pathlib import Path

import pytest

from yakdong_rx import backup, config, db


@pytest.fixture
def live_db(db_file: Path, schema_sql: str) -> Path:
    """스키마와 행 하나가 든 DB."""
    with db.connect(db_file) as conn:
        conn.executescript(schema_sql)
        conn.execute("INSERT INTO patient (chart_no, name) VALUES ('0001', '홍길동')")
        conn.commit()
    return db_file


@pytest.fixture
def backup_root(tmp_path: Path) -> Path:
    root = tmp_path / "backups"
    root.mkdir()
    return root


def _touch_backup(backup_root: Path, name: str, mtime: float | None = None) -> Path:
    """완성된 백업처럼 보이는 파일을 만든다(회전 테스트용)."""
    path = backup_root / name
    path.write_bytes(b"x")
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


# ── 정상 경로: 온라인 백업 ───────────────────────────────────────────────────


def test_backup_copy_passes_integrity_check_and_holds_the_data(live_db: Path, tmp_path: Path):
    # Arrange
    dest = tmp_path / "copy.db"

    # Act
    backup.make_backup(live_db, dest)

    # Assert
    assert backup.verify_integrity(dest)
    with sqlite3.connect(dest) as copy:
        assert copy.execute("SELECT chart_no FROM patient").fetchone()[0] == "0001"


def test_backup_does_not_modify_the_source(live_db: Path, tmp_path: Path):
    """원본은 언제나 읽기 전용으로 연다 — 쓰기 모드면 원본 옆에 사이드카가 생긴다."""
    # Arrange
    before = live_db.stat().st_mtime

    # Act
    backup.make_backup(live_db, tmp_path / "copy.db")

    # Assert
    assert live_db.stat().st_mtime == before


def test_dated_backup_writes_a_timestamped_name(live_db: Path, backup_root: Path):
    # Act
    made = backup.dated_backup(live_db, backup_root, "boot")

    # Assert
    assert made.exists()
    assert backup.list_backups(backup_root, "boot") == [made]
    assert not list(backup_root.glob("*.part"))


def test_verify_integrity_rejects_a_zero_byte_file(tmp_path: Path):
    """0바이트는 sqlite가 "유효한 빈 DB"로 보지만, 백업으로는 잘림의 신호다."""
    # Arrange
    empty = tmp_path / "empty.db"
    empty.touch()

    # Act & Assert
    assert backup.verify_integrity(empty) is False


def test_dated_backup_refuses_a_missing_folder(live_db: Path, tmp_path: Path):
    """폴더를 새로 파면 백업이 마운트 지점의 빈 로컬 폴더에 조용히 쌓인다."""
    # Arrange
    missing = tmp_path / "빠진외장디스크"

    # Act & Assert
    with pytest.raises(backup.BackupError):
        backup.dated_backup(live_db, missing, "boot")
    assert not missing.exists()


def test_label_with_path_separator_is_rejected(live_db: Path, backup_root: Path):
    with pytest.raises(ValueError):
        backup.dated_backup(live_db, backup_root, "../탈출")


# ── 경계: 회전 ───────────────────────────────────────────────────────────────


def test_prune_keeps_the_newest_and_deletes_the_oldest(backup_root: Path):
    # Arrange
    old = _touch_backup(backup_root, "boot-20260101-000000.db", mtime=1_000)
    new = _touch_backup(backup_root, "boot-20260102-000000.db", mtime=2_000)

    # Act
    deleted = backup.prune_backups(backup_root, "boot", keep=1)

    # Assert
    assert deleted == 1
    assert not old.exists()
    assert new.exists()


def test_prune_deletes_nothing_when_count_is_within_keep(backup_root: Path):
    # Arrange
    _touch_backup(backup_root, "boot-20260101-000000.db")

    # Act & Assert
    assert backup.prune_backups(backup_root, "boot", keep=1) == 0
    assert backup.prune_backups(backup_root, "boot", keep=5) == 0


def test_prune_rejects_keep_below_one(backup_root: Path):
    """0이면 방금 만든 백업까지 회전 대상이 되어 백업이 실질적으로 사라진다."""
    with pytest.raises(ValueError):
        backup.prune_backups(backup_root, "boot", keep=0)


def test_prune_protects_the_newest_mtime_regardless_of_name_order(backup_root: Path):
    """시계가 되감기면 가장 최신 데이터를 담은 사본이 가장 오래된 이름을 갖는다."""
    # Arrange — 이름은 가장 오래됐지만 실제로는 방금 쓴 파일이다.
    rewound = _touch_backup(backup_root, "boot-20250101-000000.db", mtime=time.time())
    older = _touch_backup(backup_root, "boot-20260101-000000.db", mtime=1_000)
    _touch_backup(backup_root, "boot-20260102-000000.db", mtime=2_000)

    # Act
    backup.prune_backups(backup_root, "boot", keep=1)

    # Assert
    assert rewound.exists()
    assert not older.exists()


def test_prune_ignores_other_labels_and_partials(backup_root: Path):
    # Arrange
    other = _touch_backup(backup_root, "migration-20260101-000000.db")
    partial = _touch_backup(backup_root, "boot-20260101-000000.db.part")
    _touch_backup(backup_root, "boot-20260102-000000.db")
    _touch_backup(backup_root, "boot-20260103-000000.db")

    # Act
    backup.prune_backups(backup_root, "boot", keep=1)

    # Assert
    assert other.exists()
    assert partial.exists()


# ── 경계: 미완성 사본 청소 ───────────────────────────────────────────────────


def test_stale_partial_is_cleaned_by_the_next_run(live_db: Path, backup_root: Path):
    # Arrange — 1시간보다 오래된 `.part`는 죽은 프로세스의 잔재다.
    stale_age = time.time() - backup.PARTIAL_STALE_AGE_SECONDS - 60
    stale = _touch_backup(backup_root, "boot-20260101-000000.db.part", mtime=stale_age)

    # Act
    backup.dated_backup(live_db, backup_root, "boot")

    # Assert
    assert not stale.exists()


def test_fresh_partial_is_left_alone(live_db: Path, backup_root: Path):
    """나이 하한이 없으면 겹쳐 도는 다른 실행의 **진행 중** 사본을 지운다."""
    # Arrange
    fresh = _touch_backup(backup_root, "boot-20260101-000000.db.part", mtime=time.time())

    # Act
    backup.dated_backup(live_db, backup_root, "boot")

    # Assert
    assert fresh.exists()


# ── 경계: 잠금 ───────────────────────────────────────────────────────────────


def test_lock_times_out_without_blocking(live_db: Path, backup_root: Path):
    """블로킹 대기를 쓰지 않는다 — 타임아웃이 실제로 걸리는지 시간으로 확인한다."""
    # Arrange — 다른 실행이 같은 라벨의 잠금을 쥐고 있다.
    lock_path = backup_root / ".boot.lock"
    with open(lock_path, "w") as holder:
        backup._acquire(holder)
        started = time.monotonic()

        # Act
        with pytest.raises(backup.BackupError):
            backup.dated_backup(live_db, backup_root, "boot", lock_timeout=0.3)
        elapsed = time.monotonic() - started
        backup._release(holder)

    # Assert
    assert elapsed < 3.0
    assert backup.list_backups(backup_root, "boot") == []


def test_lock_backend_is_chosen_per_platform(monkeypatch: pytest.MonkeyPatch):
    """한쪽만 만들면 다른 쪽에서 조용히 잠금 없이 돈다 — 그것이 이 분기의 이유다."""
    # Act & Assert
    monkeypatch.setattr(sys, "platform", "win32")
    assert backup._lock_backend() == "windows"
    monkeypatch.setattr(sys, "platform", "darwin")
    assert backup._lock_backend() == "posix"
    monkeypatch.setattr(sys, "platform", "linux")
    assert backup._lock_backend() == "posix"


def test_windows_adapter_is_used_when_the_platform_says_so(
    live_db: Path, backup_root: Path, monkeypatch: pytest.MonkeyPatch
):
    """호출 대상만 확인한다 — 맥에서 실제 윈도우 API를 부를 수는 없다."""
    # Arrange
    called: list[str] = []
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(backup, "_acquire_windows", lambda handle: called.append("acquire"))
    monkeypatch.setattr(backup, "_release_windows", lambda handle: called.append("release"))
    monkeypatch.setattr(
        backup, "_acquire_posix", lambda handle: pytest.fail("맥 어댑터가 불렸다")
    )
    monkeypatch.setattr(
        backup, "_release_posix", lambda handle: pytest.fail("맥 어댑터가 불렸다")
    )

    # Act
    backup.dated_backup(live_db, backup_root, "boot")

    # Assert
    assert called == ["acquire", "release"]


def test_posix_adapter_is_used_on_mac(
    live_db: Path, backup_root: Path, monkeypatch: pytest.MonkeyPatch
):
    # Arrange
    called: list[str] = []
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(backup, "_acquire_posix", lambda handle: called.append("acquire"))
    monkeypatch.setattr(backup, "_release_posix", lambda handle: called.append("release"))
    monkeypatch.setattr(
        backup, "_acquire_windows", lambda handle: pytest.fail("윈도우 어댑터가 불렸다")
    )

    # Act
    backup.dated_backup(live_db, backup_root, "boot")

    # Assert
    assert called == ["acquire", "release"]


# ── 기동 백업 ────────────────────────────────────────────────────────────────


@pytest.fixture
def startup_config(monkeypatch: pytest.MonkeyPatch):
    """`run_startup_backup`이 읽는 설정을 임시 자리로 돌린다."""

    def apply(db_file: Path, backup_root: Path, keep: int = 30) -> None:
        monkeypatch.setattr(config, "db_path", lambda: db_file)
        monkeypatch.setattr(config, "backup_dir", lambda: backup_root)
        monkeypatch.setattr(config, "backup_keep", lambda: keep)

    return apply


def test_startup_backup_makes_a_copy_and_prunes(
    live_db: Path, backup_root: Path, startup_config
):
    # Arrange
    startup_config(live_db, backup_root, keep=1)
    _touch_backup(backup_root, "boot-20200101-000000.db", mtime=1_000)

    # Act
    result = backup.run_startup_backup()

    # Assert
    assert result == "ok"
    assert len(backup.list_backups(backup_root, backup.STARTUP_LABEL)) == 1


def test_startup_backup_skips_within_the_minimum_interval(
    live_db: Path, backup_root: Path, startup_config
):
    # Arrange
    startup_config(live_db, backup_root)
    _touch_backup(backup_root, "boot-20260101-000000.db", mtime=time.time())

    # Act & Assert
    assert backup.run_startup_backup() == "skipped"
    assert len(backup.list_backups(backup_root, backup.STARTUP_LABEL)) == 1


def test_startup_backup_reports_no_db_on_first_run(
    db_file: Path, backup_root: Path, startup_config
):
    # Arrange — DB 파일이 아직 없다.
    startup_config(db_file, backup_root)

    # Act & Assert
    assert backup.run_startup_backup() == "no-db"


def test_startup_backup_returns_failed_without_raising_when_folder_is_gone(
    live_db: Path, tmp_path: Path, startup_config
):
    """백업이 안 된다고 진료를 못 보면 안 된다 — 실패는 결과값으로만 나간다."""
    # Arrange
    startup_config(live_db, tmp_path / "빠진외장디스크")

    # Act
    result = backup.run_startup_backup()

    # Assert
    assert result == "failed"


def test_startup_backup_swallows_broken_boot_settings(
    boot_settings, backup_root: Path, monkeypatch: pytest.MonkeyPatch
):
    # Arrange — 부트 설정 파일이 깨졌다.
    boot_settings("{ 깨진 파일")

    # Act
    result = backup.run_startup_backup()

    # Assert
    assert result == "failed"


def test_exit_backup_does_not_skip_even_right_after_a_previous_one(
    live_db: Path, backup_root: Path, startup_config
):
    """종료 백업은 건너뛰기가 없다 — 마지막 닫기 이후의 저장분도 사본을 갖는다."""
    # Arrange
    startup_config(live_db, backup_root)
    _touch_backup(backup_root, "exit-20200101-000000.db", mtime=time.time())

    # Act
    result = backup.run_exit_backup()

    # Assert
    assert result == "ok"
    assert len(backup.list_backups(backup_root, backup.EXIT_LABEL)) == 2


def test_labeled_backup_without_interval_never_skips(
    live_db: Path, backup_root: Path, startup_config
):
    # Arrange
    startup_config(live_db, backup_root)
    _touch_backup(backup_root, "boot-20200101-000000.db", mtime=time.time())

    # Act
    result = backup.run_labeled_backup("boot", None)

    # Assert
    assert result == "ok"
    assert len(backup.list_backups(backup_root, "boot")) == 2


def test_exit_backup_reports_no_db_when_db_is_absent(
    db_file: Path, backup_root: Path, startup_config
):
    # Arrange
    startup_config(db_file, backup_root)

    # Act & Assert
    assert backup.run_exit_backup() == "no-db"


def test_exit_backup_returns_failed_without_raising_when_settings_unreadable(
    boot_settings,
):
    """창 닫기 경로에서 예외가 나가면 창이 안 닫힌다."""
    # Arrange
    boot_settings("{ 깨진 파일")

    # Act & Assert
    assert backup.run_exit_backup() == "failed"


def test_startup_backup_does_not_create_a_user_specified_folder(
    live_db: Path, tmp_path: Path, startup_config
):
    # Arrange
    missing = tmp_path / "사용자가지정한폴더"
    startup_config(live_db, missing)

    # Act
    backup.run_startup_backup()

    # Assert
    assert not missing.exists()
