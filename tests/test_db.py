"""스키마 제약, 커넥션 규약, 기동 게이트."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from yakdong_rx import backup, config, db

_TABLES = {
    "patient",
    "prescription",
    "prescription_item",
    "prescription_deletion",
    "prescription_history",
    "formula_template",
    "formula_template_item",
    "user_formula",
    "user_formula_item",
    "app_setting",
    "medicine_kind",
    "import_template",
    "builtin_formula_state",
}


def _table_names(conn: sqlite3.Connection) -> set[str]:
    return {
        row["name"]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    }


def _add_patient(conn: sqlite3.Connection, chart_no: str = "0001", name: str = "홍길동") -> int:
    cursor = conn.execute(
        "INSERT INTO patient (chart_no, name) VALUES (?, ?)", (chart_no, name)
    )
    return int(cursor.lastrowid)


def _add_prescription(conn: sqlite3.Connection, patient_id: int, **overrides) -> int:
    row = {
        "patient_id": patient_id,
        "patient_no": "0001",
        "patient_name": "홍길동",
        "date": "2026-09-02",
    }
    row.update(overrides)
    columns = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    cursor = conn.execute(
        f"INSERT INTO prescription ({columns}) VALUES ({marks})", tuple(row.values())
    )
    return int(cursor.lastrowid)


# ── 스키마: 정상 경로 ────────────────────────────────────────────────────────


def test_schema_creates_thirteen_tables(conn):
    assert _table_names(conn) == _TABLES


def test_schema_is_idempotent(conn, schema_sql):
    # Act — 두 번째 적용.
    conn.executescript(schema_sql)
    conn.commit()

    # Assert — 테이블도 시드도 늘지 않는다.
    assert _table_names(conn) == _TABLES
    assert conn.execute("SELECT COUNT(*) FROM app_setting").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM medicine_kind").fetchone()[0] == 5


def test_schema_declares_version_one(conn):
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION


def test_expected_indexes_exist(conn):
    names = {
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")
    }
    assert {"idx_pres_exported", "idx_item_pres_no", "idx_pres_patient_id"} <= names


# ── 스키마: 경계 — 응용 검증에 구멍이 나도 DB가 막는가 ───────────────────────


def test_app_setting_rejects_a_second_row(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO app_setting (id) VALUES (2)")


def test_don_to_gram_zero_is_rejected_at_the_sql_level(conn):
    """스키마로 막는 것은 절반이지만, 그 절반이 여기다.

    환산 1돈이 `0`으로 저장된 처방은 그램이 전부 틀린 종이를 낸다. 응용 검증
    (`settings.save_settings`)에 구멍이 나도 DB가 막아야 한다.
    """
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE app_setting SET don_to_gram = 0 WHERE id = 1")


def test_don_to_gram_negative_is_rejected(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE app_setting SET don_to_gram = -1 WHERE id = 1")


def test_medicine_kind_has_exactly_five_slots(conn):
    slots = [row["slot"] for row in conn.execute("SELECT slot FROM medicine_kind ORDER BY slot")]
    assert slots == [1, 2, 3, 4, 5]


def test_medicine_kind_rejects_slot_six(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO medicine_kind (slot) VALUES (6)")


def test_flag_columns_reject_values_outside_zero_and_one(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE app_setting SET mono_print = 2 WHERE id = 1")


def test_chart_no_bound_as_int_is_rejected(conn):
    """`0123`과 `123`은 다른 차트번호다. 파이썬이 정수로 바인딩하는 경로를 막는다."""
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO patient (chart_no, name) VALUES (?, ?)", (123, "홍길동"))


def test_chart_no_bound_as_float_is_rejected(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO patient (chart_no, name) VALUES (?, ?)", (1.5, "홍길동"))


def test_chart_no_column_has_no_type_affinity(conn):
    """선언 타입에 `TEXT`가 붙으면 SQLite가 CHECK 평가 **전에** 정수를 문자열로 바꿔
    넣어 위 두 테스트가 조용히 무력해진다. 그 회귀를 이름으로 잡는다."""
    declared = {
        row["name"]: row["type"] for row in conn.execute("PRAGMA table_info(patient)")
    }
    assert declared["chart_no"] == ""


def test_chart_no_keeps_leading_zero(conn):
    # Arrange
    _add_patient(conn, chart_no="0123")

    # Act
    stored = conn.execute("SELECT chart_no FROM patient").fetchone()["chart_no"]

    # Assert — 문자열 동등 비교다.
    assert stored == "0123"


def test_duplicate_chart_no_is_rejected(conn):
    # Arrange
    _add_patient(conn, chart_no="0001", name="홍길동")

    # Act & Assert — 한 번호에 두 사람이 앉는 것이 가장 위험한 실패다.
    with pytest.raises(sqlite3.IntegrityError):
        _add_patient(conn, chart_no="0001", name="임꺽정")


def test_prescription_without_patient_id_is_rejected(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO prescription (patient_no, patient_name, date) VALUES (?, ?, ?)",
            ("0001", "홍길동", "2026-09-02"),
        )


def test_prescription_with_unknown_patient_id_is_rejected(conn):
    """FK가 켜져 있지 않으면 이 삽입이 조용히 성공한다."""
    with pytest.raises(sqlite3.IntegrityError):
        _add_prescription(conn, patient_id=999)


def test_total_liquid_source_defaults_to_auto(conn):
    # Arrange
    patient_id = _add_patient(conn)
    pres_id = _add_prescription(conn, patient_id)

    # Act
    row = conn.execute(
        "SELECT total_liquid_source FROM prescription WHERE id = ?", (pres_id,)
    ).fetchone()

    # Assert
    assert row["total_liquid_source"] == "auto"


def test_total_liquid_source_rejects_other_values(conn):
    # Arrange
    patient_id = _add_patient(conn)

    # Act & Assert
    with pytest.raises(sqlite3.IntegrityError):
        _add_prescription(conn, patient_id, total_liquid_source="guess")


def test_medicine_kind_slot_six_on_prescription_is_rejected(conn):
    # Arrange
    patient_id = _add_patient(conn)

    # Act & Assert
    with pytest.raises(sqlite3.IntegrityError):
        _add_prescription(conn, patient_id, medicine_kind_slot=6)


def test_payment_method_rejects_other_values(conn):
    # Arrange
    patient_id = _add_patient(conn)

    # Act & Assert
    with pytest.raises(sqlite3.IntegrityError):
        _add_prescription(conn, patient_id, payment_method="계좌이체")


def test_exported_file_is_unique_only_among_exported_rows(conn):
    """부분 유니크 인덱스 — 미발행(NULL) 행은 여럿이어도 되고, 발행 경로는 유일하다."""
    # Arrange
    patient_id = _add_patient(conn)
    _add_prescription(conn, patient_id)
    _add_prescription(conn, patient_id)  # NULL 둘은 통과한다
    _add_prescription(conn, patient_id, exported_file="a.xlsx")

    # Act & Assert
    with pytest.raises(sqlite3.IntegrityError):
        _add_prescription(conn, patient_id, exported_file="a.xlsx")


def test_item_no_is_unique_within_a_prescription(conn):
    # Arrange
    patient_id = _add_patient(conn)
    pres_id = _add_prescription(conn, patient_id)
    conn.execute(
        "INSERT INTO prescription_item (prescription_id, item_no, herb_name) VALUES (?, ?, ?)",
        (pres_id, 1, "감초"),
    )

    # Act & Assert
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO prescription_item (prescription_id, item_no, herb_name) VALUES (?, ?, ?)",
            (pres_id, 1, "인삼"),
        )


# ── 커넥션 규약 ──────────────────────────────────────────────────────────────


def test_every_connection_gets_foreign_keys_and_wal(conn, db_file: Path):
    """초기화 커넥션에서만 켜면 앱 커넥션에서 CASCADE가 죽는다 — 커넥션마다 다시 건다."""
    # Arrange — 첫 커넥션(`conn` 픽스처)은 이미 열려 있다.
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1

    # Act — 두 번째 커넥션.
    with db.connect(db_file) as second:
        # Assert
        assert second.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert second.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert isinstance(second.execute("SELECT 1 AS n").fetchone(), sqlite3.Row)


def test_cascade_delete_removes_child_rows(conn):
    """FK가 켜져 있어야 자식 행이 함께 지워진다(고아 행은 총량 계산을 오염시킨다)."""
    # Arrange
    cursor = conn.execute("INSERT INTO user_formula (formula_name) VALUES ('쌍화탕')")
    formula_id = cursor.lastrowid
    conn.execute(
        "INSERT INTO user_formula_item (formula_id, item_no, herb_name) VALUES (?, 1, '감초')",
        (formula_id,),
    )

    # Act
    conn.execute("DELETE FROM user_formula WHERE id = ?", (formula_id,))

    # Assert
    assert conn.execute("SELECT COUNT(*) FROM user_formula_item").fetchone()[0] == 0


# ── 기동 게이트 ──────────────────────────────────────────────────────────────


def _bump_version(path: Path, version: int) -> None:
    with db.connect(path) as conn:
        conn.execute(f"PRAGMA user_version = {version}")
        conn.commit()


def test_open_or_die_creates_a_new_database(db_file: Path):
    # Act
    result = db.open_or_die(db_file)

    # Assert
    assert result.db_created is True
    assert result.migrated_from is None
    assert result.backup_path is None
    with db.connect(db_file) as conn:
        assert _table_names(conn) == _TABLES
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION


def test_open_or_die_leaves_a_current_database_alone(db_file: Path):
    # Arrange
    db.open_or_die(db_file)

    # Act
    result = db.open_or_die(db_file)

    # Assert
    assert result.db_created is False
    assert result.migrated_from is None


def test_open_or_die_treats_zero_byte_file_as_new(db_file: Path):
    # Arrange — 유효한 빈 DB지만 스키마가 없다.
    db_file.touch()

    # Act
    result = db.open_or_die(db_file)

    # Assert
    assert result.db_created is True


def test_open_or_die_refuses_a_newer_schema(db_file: Path):
    """새 판이 만든 DB를 옛 판이 컬럼을 모른 채 여는 것이 가장 위험하다."""
    # Arrange
    db.open_or_die(db_file)
    _bump_version(db_file, db.SCHEMA_VERSION + 1)

    # Act & Assert
    with pytest.raises(db.SchemaTooNewError):
        db.open_or_die(db_file)


def test_open_or_die_refuses_a_file_that_is_not_a_database(tmp_path: Path):
    # Arrange
    target = tmp_path / "사진.jpg"
    target.write_bytes(b"\xff\xd8\xff\xe0" + b"0" * 200)

    # Act & Assert
    with pytest.raises(db.NotADatabaseError):
        db.open_or_die(target)


def test_open_or_die_refuses_when_no_migration_path_reaches_current_version(db_file: Path):
    """남의 SQLite 파일을 DB 자리로 지정한 경우가 여기 걸린다(0 → 1 단계는 없다)."""
    # Arrange
    db.open_or_die(db_file)
    _bump_version(db_file, 0)

    # Act & Assert
    with pytest.raises(db.SchemaError):
        db.open_or_die(db_file)


def _make_v1(path: Path) -> None:
    """001-N19로 깔린 v1 DB의 모양 — v2의 `name_format` 칸과 v3의 칸·표가 없다."""
    db.open_or_die(path)
    with db.connect(path) as conn:
        conn.execute("UPDATE app_setting SET don_to_gram = 3.75")
        conn.execute("ALTER TABLE app_setting DROP COLUMN name_format")
        conn.execute("ALTER TABLE prescription DROP COLUMN import_batch")
        conn.execute("DROP TABLE import_template")
        conn.execute("ALTER TABLE user_formula DROP COLUMN caution_kept")
        conn.execute("PRAGMA user_version = 1")
        conn.commit()


def test_v1_database_is_migrated_to_v2_with_the_default_name_format(
    db_file: Path, backup_root: Path
):
    # Arrange
    _make_v1(db_file)

    # Act
    result = db.open_or_die(db_file)

    # Assert — 백업을 뜬 뒤 칸이 스키마와 같은 기본값으로 생기고, 기존 설정은 그대로다.
    assert result.migrated_from == 1
    assert result.backup_path is not None and result.backup_path.exists()
    with db.connect(db_file) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        row = conn.execute("SELECT don_to_gram, name_format FROM app_setting").fetchone()
    assert row["don_to_gram"] == 3.75
    with db.connect(db_file.with_name("fresh.db")) as fresh:
        fresh.executescript(config.SCHEMA_PATH.read_text(encoding="utf-8"))
        expected = fresh.execute("SELECT name_format FROM app_setting").fetchone()[0]
    assert row["name_format"] == expected == "{날짜}_{차트번호}_{이름}"


# ── 기동 게이트: 마이그레이션(가짜 단계 주입) ────────────────────────────────


@pytest.fixture
def backup_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "backups"
    root.mkdir()
    monkeypatch.setattr(config, "backup_dir", lambda: root)
    return root


def test_migration_runs_after_a_backup_is_taken(
    db_file: Path, backup_root: Path, monkeypatch: pytest.MonkeyPatch
):
    """백업이 마이그레이션보다 **먼저** 떠야 한다 — 되돌릴 사본 없이 DB를 고치지 않는다."""
    # Arrange
    db.open_or_die(db_file)
    _bump_version(db_file, 0)
    seen: list[int] = []

    def apply(conn):
        seen.append(len(backup.list_backups(backup_root, backup.MIGRATION_LABEL)))
        conn.execute("ALTER TABLE patient ADD COLUMN memo TEXT")

    # 가짜 단계 하나로 0 → 1을 시험한다 — 목표 버전도 1로 맞춘다.
    monkeypatch.setattr(db, "SCHEMA_VERSION", 1)
    monkeypatch.setattr(db, "MIGRATIONS", (db.Migration(1, apply),))

    # Act
    result = db.open_or_die(db_file)

    # Assert — 적용 시점에 이미 백업본이 하나 있었다.
    assert seen == [1]
    assert result.migrated_from == 0
    assert result.backup_path is not None and result.backup_path.exists()
    with db.connect(db_file) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(patient)")}
    assert "memo" in columns


def test_migration_does_not_start_when_the_backup_fails(
    db_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # Arrange — 백업 폴더에 접근할 수 없다(외장 디스크가 빠진 상황).
    db.open_or_die(db_file)
    _bump_version(db_file, 0)
    monkeypatch.setattr(config, "backup_dir", lambda: tmp_path / "없는폴더")
    called: list[str] = []

    def apply(conn):
        called.append("applied")

    # 가짜 단계 하나로 0 → 1을 시험한다 — 목표 버전도 1로 맞춘다.
    monkeypatch.setattr(db, "SCHEMA_VERSION", 1)
    monkeypatch.setattr(db, "MIGRATIONS", (db.Migration(1, apply),))

    # Act
    with pytest.raises(db.MigrationBackupError):
        db.open_or_die(db_file)

    # Assert — 시작조차 하지 않았고 버전도 그대로다.
    assert called == []
    with db.connect(db_file) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 0


def test_failed_migration_leaves_version_and_data_untouched(
    db_file: Path, backup_root: Path, monkeypatch: pytest.MonkeyPatch
):
    """마이그레이션 하나가 트랜잭션 하나다 — 실패하면 절반 적용된 DB가 남지 않는다."""
    # Arrange
    db.open_or_die(db_file)
    with db.connect(db_file) as conn:
        _add_patient(conn)
        conn.commit()
    _bump_version(db_file, 0)

    def apply(conn):
        conn.execute("INSERT INTO patient (chart_no, name) VALUES ('0002', '임꺽정')")
        raise RuntimeError("중간에 죽는다")

    # 가짜 단계 하나로 0 → 1을 시험한다 — 목표 버전도 1로 맞춘다.
    monkeypatch.setattr(db, "SCHEMA_VERSION", 1)
    monkeypatch.setattr(db, "MIGRATIONS", (db.Migration(1, apply),))

    # Act
    with pytest.raises(RuntimeError):
        db.open_or_die(db_file)

    # Assert
    with db.connect(db_file) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 0
        chart_nos = [row["chart_no"] for row in conn.execute("SELECT chart_no FROM patient")]
    assert chart_nos == ["0001"]


def test_apply_migrations_runs_steps_in_order(conn, monkeypatch: pytest.MonkeyPatch):
    """마이그레이션 적용부는 따로 부를 수 있다 — `open_or_die`의 공개 인자를 늘리지 않는다."""
    # Arrange
    order: list[int] = []
    steps = (
        db.Migration(2, lambda c: order.append(2)),
        db.Migration(1, lambda c: order.append(1)),
    )
    monkeypatch.setattr(db, "SCHEMA_VERSION", 1)

    # Act — 이번 판의 목표 버전을 넘는 단계(2)는 적용하지 않는다.
    reached = db._apply_migrations(conn, 0, steps)

    # Assert
    assert order == [1]
    assert reached == db.SCHEMA_VERSION


# ── v2 → v3: 차트번호 앞 0 정리 · import_batch · import_template ──────────────


def _make_v2(path: Path) -> None:
    """v2 DB의 모양 — v3의 `import_batch` 칸과 `import_template` 표가 없다."""
    db.open_or_die(path)
    with db.connect(path) as conn:
        conn.execute("ALTER TABLE prescription DROP COLUMN import_batch")
        conn.execute("DROP TABLE import_template")
        conn.execute("ALTER TABLE user_formula DROP COLUMN caution_kept")
        conn.execute("PRAGMA user_version = 2")
        conn.commit()


def _raw_patient(path: Path, chart_no: str, name: str = "홍길동") -> int:
    with db.connect(path) as conn:
        patient_id = _add_patient(conn, chart_no, name)
        conn.commit()
    return patient_id


def _raw_prescription(path: Path, patient_id: int, patient_no: str) -> int:
    with db.connect(path) as conn:
        pres_id = _add_prescription(conn, patient_id, patient_no=patient_no)
        conn.execute(
            "INSERT INTO prescription_history "
            "(prescription_id, revision, schema_version, snapshot_json, saved_at) "
            "VALUES (?, 1, 1, ?, '2026-09-02T09:00:00')",
            (pres_id, f'{{"patient_no": "{patient_no}"}}'),
        )
        conn.commit()
    return pres_id


def test_v3_migration_strips_leading_zero_of_a_lone_patient_and_its_prescriptions(
    db_file: Path, backup_root: Path
):
    # Arrange
    _make_v2(db_file)
    patient_id = _raw_patient(db_file, "0123")
    pres_id = _raw_prescription(db_file, patient_id, "0123")

    # Act
    result = db.open_or_die(db_file)

    # Assert — 환자·처방 행은 고치고, 발행 당시 스냅샷(이력)은 그대로 둔다.
    assert result.migrated_from == 2
    with db.connect(db_file) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        assert conn.execute("SELECT chart_no FROM patient").fetchone()[0] == "123"
        assert (
            conn.execute("SELECT patient_no FROM prescription WHERE id = ?", (pres_id,)).fetchone()[0]
            == "123"
        )
        snapshot = conn.execute("SELECT snapshot_json FROM prescription_history").fetchone()[0]
    assert snapshot == '{"patient_no": "0123"}'


def test_v3_migration_leaves_both_rows_untouched_when_a_group_collides(
    db_file: Path, backup_root: Path
):
    # Arrange — 정규화하면 같은 번호가 되는 두 환자
    _make_v2(db_file)
    zero = _raw_patient(db_file, "0123", "홍길동")
    plain = _raw_patient(db_file, "123", "김철수")
    zero_rx = _raw_prescription(db_file, zero, "0123")

    # Act
    db.open_or_die(db_file)

    # Assert — 합치지 않고 둘 다 그대로 남긴다(정리 대기).
    with db.connect(db_file) as conn:
        stored = {r["id"]: r["chart_no"] for r in conn.execute("SELECT id, chart_no FROM patient")}
        rx_no = conn.execute(
            "SELECT patient_no FROM prescription WHERE id = ?", (zero_rx,)
        ).fetchone()[0]
    assert stored == {zero: "0123", plain: "123"}
    assert rx_no == "0123"


def test_v3_migration_keeps_two_zero_padded_variants_and_blocks_registering_that_number(
    db_file: Path, backup_root: Path
):
    # Arrange — 정상 행 없이 앞 0만 다른 두 환자
    from yakdong_rx import patients

    _make_v2(db_file)
    _raw_patient(db_file, "0123", "홍길동")
    _raw_patient(db_file, "00123", "김철수")

    # Act
    db.open_or_die(db_file)

    # Assert
    with db.connect(db_file) as conn:
        stored = sorted(r["chart_no"] for r in conn.execute("SELECT chart_no FROM patient"))
        assert stored == ["00123", "0123"]
        with pytest.raises(patients.PatientRejected) as raised:
            patients.register(conn, "123", "박영희")
        assert str(raised.value) == patients.PENDING_CONFLICT_MESSAGE
        assert conn.execute("SELECT COUNT(*) FROM patient").fetchone()[0] == 2


def test_v3_migration_adds_import_batch_column_and_import_template_table(
    db_file: Path, backup_root: Path
):
    # Arrange
    _make_v2(db_file)

    # Act
    db.open_or_die(db_file)

    # Assert
    with db.connect(db_file) as conn:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(prescription)")}
        assert "import_batch" in columns
        assert _table_names(conn) == _TABLES


def test_v3_migration_runs_after_the_migration_backup_is_taken(
    db_file: Path, backup_root: Path, monkeypatch: pytest.MonkeyPatch
):
    # Arrange — 실제 v2·v3 단계를 쓰되 v3만 감싸 적용 시점의 백업 개수를 기록한다.
    _make_v2(db_file)
    seen: list[int] = []

    def wrapped(conn):
        seen.append(len(backup.list_backups(backup_root, backup.MIGRATION_LABEL)))
        db._v3_import(conn)

    monkeypatch.setattr(
        db,
        "MIGRATIONS",
        (
            db.Migration(2, db._v2_name_format),
            db.Migration(3, wrapped),
            db.Migration(4, db._v4_caution_kept),
            db.Migration(5, db._v5_builtin_state),
        ),
    )

    # Act
    result = db.open_or_die(db_file)

    # Assert
    assert seen == [1]
    assert result.backup_path is not None and result.backup_path.exists()


# ── v3 → v4: 내 서식 「복용주의를 건드리지 않음」 칸(ADR-007 6-5) ─────────────


def _make_v3(path: Path) -> None:
    """v3 DB의 모양 — v4의 `user_formula.caution_kept` 칸이 없다."""
    db.open_or_die(path)
    with db.connect(path) as conn:
        conn.execute("ALTER TABLE user_formula DROP COLUMN caution_kept")
        conn.execute(
            "INSERT INTO user_formula (formula_name, caution_tags) VALUES ('가짜서식', 'coffee')"
        )
        conn.execute("PRAGMA user_version = 3")
        conn.commit()


def test_v4_migration_adds_caution_kept_as_zero_and_keeps_existing_cautions(
    db_file: Path, backup_root: Path
):
    # Arrange
    _make_v3(db_file)

    # Act
    result = db.open_or_die(db_file)

    # Assert — 기존 서식은 0(지금 동작 그대로)이고 얹을 때 저장된 복용주의를 그대로 낸다.
    from yakdong_rx import userformula

    assert result.migrated_from == 3
    with db.connect(db_file) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        row = conn.execute("SELECT id, caution_kept FROM user_formula").fetchone()
        assert row["caution_kept"] == 0
        assert userformula.applied(conn, row["id"]).caution_tags == ("coffee",)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE user_formula SET caution_kept = 2")


# ── v4 → v5: 기본 서식 적재 상태 표(ADR-008 2-2) ─────────────────────────────


def _make_v4(path: Path) -> None:
    """v4 DB의 모양 — v5의 `builtin_formula_state` 표가 없다. 기존 기본 서식 행 하나를 둔다."""
    db.open_or_die(path)
    with db.connect(path) as conn:
        conn.execute("DROP TABLE builtin_formula_state")
        conn.execute("INSERT INTO formula_template (formula_name) VALUES ('가짜처방갑')")
        conn.execute("PRAGMA user_version = 4")
        conn.commit()


def test_v5_migration_creates_the_state_table_only_and_keeps_existing_rows(
    db_file: Path, backup_root: Path
):
    # Arrange
    _make_v4(db_file)

    # Act
    result = db.open_or_die(db_file)

    # Assert — 표와 빈 지문 한 행만 생기고, 자료는 싣지 않는다(싣는 일은 builtinformula.sync).
    assert result.migrated_from == 4
    with db.connect(db_file) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 5
        assert _table_names(conn) == _TABLES
        assert [tuple(r) for r in conn.execute("SELECT id, fingerprint FROM builtin_formula_state")] == [(1, "")]
        assert [r[0] for r in conn.execute("SELECT formula_name FROM formula_template")] == ["가짜처방갑"]
