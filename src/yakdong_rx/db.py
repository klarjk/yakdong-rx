"""SQLite 커넥션 규약과 기동 게이트.

**모든 커넥션은 이 모듈의 :func:`connect`로만 연다.** 커넥션은 스레드 간 공유하지 않고
사용 지점마다 단명 생성한다.

반례(하지 말 것): 초기화 커넥션에서만 ``foreign_keys=ON``을 켜는 것 — 앱 커넥션에서
꺼져 있으면 ``ON DELETE CASCADE``가 죽어 고아 약재 행이 약재총량 계산을 오염시킨다.
그래서 :func:`connect`가 여는 **모든** 커넥션에 매번 다시 적용한다.

기동 게이트(:func:`open_or_die`)는 스키마 버전을 ``PRAGMA user_version``으로 다룬다.
버전을 테이블에 두지 않는 이유는 순환이다 — 마이그레이션 대상인 테이블이 자기 버전을
들고 있으면, 그 테이블을 읽기 위해 이미 그 테이블의 모양을 알아야 한다.
``user_version``은 파일 헤더의 정수 하나라 테이블이 어떤 모양이든, 심지어 없어도 읽힌다.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Callable, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from yakdong_rx import backup, config, textnorm

#: 이 판이 요구하는 스키마 버전. ``resources/schema.sql`` 끝의 ``PRAGMA user_version``과 같아야 한다.
SCHEMA_VERSION = 5


class Migration(NamedTuple):
    """버전 하나를 올리는 단계. ``apply``는 **트랜잭션 안에서** 불린다.

    ``apply``가 커밋하지 않는다 — 마이그레이션 하나가 트랜잭션 하나이고, 그 경계는
    :func:`_apply_migrations`가 쥔다. 안에서 커밋하면 실패했을 때 버전만 안 오른 채
    절반 적용된 DB가 남는다.
    """

    version: int
    apply: Callable[[sqlite3.Connection], None]


def _v2_name_format(conn: sqlite3.Connection) -> None:
    """v1 → v2: 발행 파일 이름 형식 칸(001-N9). 001-N19로 깔린 v1 DB가 있다.

    기본값 글자는 ``resources/schema.sql``의 같은 칸과 같아야 한다 — 새 DB와 올린 DB가 다른
    이름으로 발행하지 않게.
    """
    conn.execute(
        "ALTER TABLE app_setting ADD COLUMN name_format TEXT NOT NULL "
        "DEFAULT '{날짜}_{차트번호}_{이름}'"
    )


def _v3_import(conn: sqlite3.Connection) -> None:
    """v2 → v3: 엑셀 가져오기(ADR-003 §2). 한 단계에 셋이다.

    1. 차트번호 앞 0 정리(§1-3) — 정규화 묶음에 행이 **하나**일 때만 고친다. 둘 이상이면 어느
       행도 고치지 않는다(합치지 않는다 — 정리 대기). 고친 환자의 처방 행 ``patient_no``도 함께
       고친다. 이력 스냅샷은 고치지 않는다.
    2. ``prescription.import_batch`` 칸 — 가져온 묶음 번호. ``NULL`` = 앱에서 쓴 처방.
    3. 샘플 템플릿 표 ``import_template``.

    정규화는 공용 ``textnorm.chart_no``를 그대로 부른다 — 함수를 바꾸는 일이 곧 이 단계를 다시
    보는 일이다(§1-3).
    """
    groups: dict[str, list[sqlite3.Row]] = {}
    for row in conn.execute("SELECT id, chart_no FROM patient").fetchall():
        groups.setdefault(textnorm.chart_no(row[1]), []).append(row)
    for key, rows in groups.items():
        if len(rows) != 1:
            continue
        patient_id, stored = rows[0][0], rows[0][1]
        if stored == key:
            continue
        conn.execute("UPDATE patient SET chart_no = ? WHERE id = ?", (key, patient_id))
        for pres_id, patient_no in conn.execute(
            "SELECT id, patient_no FROM prescription WHERE patient_id = ?", (patient_id,)
        ).fetchall():
            normalized = textnorm.chart_no(patient_no)
            if normalized != patient_no:
                conn.execute(
                    "UPDATE prescription SET patient_no = ? WHERE id = ?", (normalized, pres_id)
                )

    conn.execute("ALTER TABLE prescription ADD COLUMN import_batch TEXT")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS import_template ("
        "id INTEGER PRIMARY KEY CHECK(id = 1), body TEXT NOT NULL, saved_at TEXT NOT NULL)"
    )


def _v4_caution_kept(conn: sqlite3.Connection) -> None:
    """v3 → v4: 내 서식 「복용주의를 건드리지 않음」 칸(ADR-007 6-5). 기존 행은 0 — 지금 동작 그대로다.

    칸 정의 글자는 ``resources/schema.sql``의 같은 칸과 같아야 한다.
    """
    conn.execute(
        "ALTER TABLE user_formula ADD COLUMN caution_kept INTEGER NOT NULL DEFAULT 0 "
        "CHECK (caution_kept IN (0, 1))"
    )


def _v5_builtin_state(conn: sqlite3.Connection) -> None:
    """v4 → v5: 기본 서식 적재 상태 표(ADR-008 2-2). **표만 만들고 자료를 싣지 않는다** — 싣는 일은 언제나
    ``builtinformula.sync``다. 글자는 ``resources/schema.sql``의 같은 표와 같아야 한다.
    """
    conn.execute(
        "CREATE TABLE IF NOT EXISTS builtin_formula_state ("
        "id INTEGER PRIMARY KEY CHECK(id = 1), fingerprint TEXT NOT NULL)"
    )
    conn.execute("INSERT OR IGNORE INTO builtin_formula_state (id, fingerprint) VALUES (1, '')")


#: 새 DB는 ``resources/schema.sql`` 하나로 완전한 모양을 한 번에 만들므로 이 목록을 지나지
#: 않는다. 이미 쓰던 DB만 여기를 지난다 — 이것이 없으면 업데이트에서 사용자에게 "DB를 지우고
#: 다시 시작하라"고 말해야 하고, 이 앱에서 그 말은 "처방 기록을 버려라"와 같다.
MIGRATIONS: tuple[Migration, ...] = (
    Migration(2, _v2_name_format),
    Migration(3, _v3_import),
    Migration(4, _v4_caution_kept),
    Migration(5, _v5_builtin_state),
)


class SchemaError(Exception):
    """DB가 앱이 요구하는 모양이 아니다. 메시지는 스키마 사유만 담는다."""


class NotADatabaseError(SchemaError):
    """그 자리의 파일이 SQLite DB가 아니다."""


class SchemaTooNewError(SchemaError):
    """DB의 스키마 버전이 이 판보다 높다.

    새 판이 만든 DB를 옛 판이 컬럼을 모른 채 여는 것이 가장 위험하다 — 조용히 절반만
    읽고 저장하면 새 판이 쓴 값이 사라진다. 그래서 뜨지 않고 멈춘다.
    """


class MigrationBackupError(SchemaError):
    """마이그레이션 직전 백업에 실패했다.

    백업 실패는 보통 기동을 막지 않지만(진료가 먼저다) **여기서는 무게가 뒤집힌다** —
    DB를 고치는 중이라 되돌릴 사본이 없으면 실패가 곧 복구 불가다.
    """


@dataclass(frozen=True)
class BootResult:
    """기동 게이트가 무엇을 했는지.

    ``db_created``가 기동 화면 알림의 원천이다 — DB 파일 위치를 잘못 지정하고 재시작하면
    빈 DB가 새로 생기고, 사용자에게는 **처방이 전부 사라진 것으로 보인다.** "처방이
    사라졌다"와 "다른 DB를 보고 있다"는 화면에서 구분돼야 한다.
    """

    db_path: Path
    db_created: bool
    migrated_from: int | None
    backup_path: Path | None


@contextmanager
def connect(path: Path | str | None = None, *, create: bool = True):
    """SQLite 커넥션을 컨텍스트 매니저로 연다.

    ``path``를 생략하면 ``config.db_path()``를 쓴다. ``sqlite3.Row`` row factory ·
    WAL 저널 · 외래키 강제를 **매 커넥션마다** 다시 적용한다.
    커밋은 호출자 책임이다(이 함수는 커밋하지 않는다).

    ``create``가 거짓이면 폴더도 파일도 만들지 않는다 — 파일이 없으면 ``sqlite3.OperationalError``.
    창 밖에서 DB를 여는 확장 입구가 쓴다(ADR-004 6-3).
    """
    db_file = Path(path) if path is not None else config.db_path()
    if create:
        db_file.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(db_file)
    else:
        conn = sqlite3.connect(f"{db_file.resolve().as_uri()}?mode=rw", uri=True)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        yield conn
    finally:
        conn.close()


#: SQLite 파일의 머리글 16바이트.
_SQLITE_MAGIC = b"SQLite format 3\x00"


def _assert_sqlite_file(db_file: Path) -> None:
    """엉뚱한 파일을 DB 자리로 지정했는지 **열기 전에** 본다.

    ``sqlite3.connect``는 파일 내용을 보지 않으므로 그냥 두면 첫 질의(커넥션 규약의
    ``PRAGMA journal_mode``)에서 영문 오류로 터진다. 사유를 사람이 읽을 말로 바꿔
    돌려주는 자리를 하나 둔다 — 이 실패는 "DB 파일 위치를 잘못 지정했다"의 신호이고,
    그것이 이 앱에서 가장 무서운 화면(처방이 전부 사라진 것처럼 보인다)의 원인이다.
    """
    with open(db_file, "rb") as handle:
        header = handle.read(len(_SQLITE_MAGIC))
    if header != _SQLITE_MAGIC:
        raise NotADatabaseError(
            "그 자리의 파일이 처방 DB가 아닙니다 (SQLite 파일이 아닙니다)"
        )


def _init_schema(conn: sqlite3.Connection) -> None:
    """``resources/schema.sql``을 적용한다. 멱등이다(전부 ``IF NOT EXISTS``·``INSERT OR IGNORE``)."""
    conn.executescript(config.SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.commit()


def _pending_migrations(
    current: int, migrations: Sequence[Migration]
) -> list[Migration]:
    """``current``에서 :data:`SCHEMA_VERSION`까지 올리는 단계를 순서대로 고른다.

    빠짐없이 이어지지 않으면 거절한다 — 남의 SQLite 파일을 DB 자리로 지정한 경우가
    여기 걸린다(버전 0인데 0→1 단계가 없다). 조용히 아무것도 안 하고 뜨면 이후 모든
    조회가 ``no such table``로 죽고, 사유는 그 영문 메시지가 된다.
    """
    pending = sorted(
        (m for m in migrations if current < m.version <= SCHEMA_VERSION),
        key=lambda m: m.version,
    )
    reached = current
    for step in pending:
        if step.version != reached + 1:
            break
        reached = step.version
    if reached != SCHEMA_VERSION:
        raise SchemaError(
            f"스키마 버전 {current}에서 {SCHEMA_VERSION}으로 올리는 경로가 없습니다"
        )
    return pending


def _apply_migrations(
    conn: sqlite3.Connection, current: int, migrations: Sequence[Migration]
) -> int:
    """마이그레이션을 순서대로 적용하고 도달한 버전을 돌려준다.

    **하나가 트랜잭션 하나다.** 실패하면 그 단계를 되돌리고 버전이 오르지 않으므로,
    DB는 실패 직전 버전의 온전한 모양으로 남는다. 예외는 그대로 올려보낸다 —
    호출자가 기동을 멈춘다.

    ``migrations``를 인자로 받는 것은 테스트를 위해서다. :func:`open_or_die`의 공개
    인자를 늘리지 않고 이 함수에 가짜 단계를 직접 주입한다.
    """
    pending = _pending_migrations(current, migrations)
    reached = current
    for step in pending:
        conn.execute("BEGIN")
        try:
            step.apply(conn)
            # `user_version`은 PRAGMA지만 트랜잭션에 포함된다 — 롤백하면 함께 되돌아간다.
            conn.execute(f"PRAGMA user_version = {int(step.version)}")
        except Exception:
            conn.rollback()
            raise
        conn.commit()
        reached = step.version
    return reached


def _backup_before_migration(db_file: Path) -> Path:
    """마이그레이션 직전 백업. 실패하면 :class:`MigrationBackupError`를 낸다."""
    try:
        backup_root = config.backup_dir()
        backup.ensure_default_backup_dir(backup_root)
        return backup.dated_backup(db_file, backup_root, backup.MIGRATION_LABEL)
    except Exception as exc:
        raise MigrationBackupError(
            f"마이그레이션 직전 백업에 실패해 DB를 고치지 않았습니다 (reason={type(exc).__name__})"
        ) from exc


def open_or_die(path: Path | str | None = None) -> BootResult:
    """기동 게이트. DB를 열 수 있는 모양으로 만들거나, 사유를 붙여 거절한다.

    순서가 곧 규칙이다.

    1. DB 파일이 **있었는지** 먼저 기록한다(스키마를 적용하면 그 사실이 사라진다).
    2. 있었다면 SQLite 파일인지 본다. 아니면 사유를 붙여 거절한다.
    3. 열고 ``PRAGMA user_version``을 읽는다.
    4. 파일이 없었으면 스키마를 만들고 ``db_created=True``로 알린다.
    5. 버전이 낮으면 **백업을 먼저 뜨고**(실패하면 마이그레이션을 시작하지 않는다)
       순서대로 적용한다.
    6. 같으면 그대로 연다.
    7. 높으면 뜨지 않는다.

    0바이트 파일은 "없었다"로 본다 — 유효한 빈 DB이지만 스키마가 없으므로, 마이그레이션
    대상이 아니라 새로 만들 자리다.
    """
    db_file = Path(path) if path is not None else config.db_path()
    existed = db_file.exists() and db_file.stat().st_size > 0
    if existed:
        _assert_sqlite_file(db_file)

    with connect(db_file) as conn:
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])

        if not existed:
            _init_schema(conn)
            return BootResult(
                db_path=db_file, db_created=True, migrated_from=None, backup_path=None
            )

        if version == SCHEMA_VERSION:
            return BootResult(
                db_path=db_file, db_created=False, migrated_from=None, backup_path=None
            )

        if version > SCHEMA_VERSION:
            raise SchemaTooNewError(
                f"이 처방 DB는 더 새로운 판이 만들었습니다 "
                f"(DB 버전 {version} · 이 판 {SCHEMA_VERSION}). 앱을 최신판으로 올려 주세요."
            )

        # 올릴 경로가 있는지 **백업보다 먼저** 확인한다 — 없는 경로 때문에 남의
        # SQLite 파일을 백업 폴더에 복사해 두지 않는다.
        _pending_migrations(version, MIGRATIONS)
        backup_path = _backup_before_migration(db_file)
        _apply_migrations(conn, version, MIGRATIONS)
        return BootResult(
            db_path=db_file,
            db_created=False,
            migrated_from=version,
            backup_path=backup_path,
        )
