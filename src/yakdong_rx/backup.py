"""SQLite 온라인 백업과 보존 개수 정리.

**파일 복사를 쓰지 않는다.** 상시 구동 서버가 열어 둔 SQLite를 파일 복사로 뜨면 WAL
상태에 따라 무결하지 않은 사본이 만들어지고, 그 사실은 복원 시점에야 드러난다.
원본은 언제나 ``file:<src>?mode=ro`` URI로 읽기 전용으로 열고 ``conn.backup()`` 온라인
백업 API를 쓴 뒤, 곧바로 ``PRAGMA integrity_check``로 검증한다. 검증에 실패한 사본은
남기지 않는다.

**최종 이름에 직접 쓰지 않는다.** ``{label}-YYYYMMDD-HHMMSS.db.part``에 먼저 쓰고 검증을
통과한 뒤에만 최종 이름으로 원자적 rename한다. 백업 도중 프로세스가 죽어 반쪽 파일이
최종 이름으로 남으면 ⓐ 최소 간격 가드가 "방금 백업됨"으로 오판해 다음 백업을 억제하고
ⓑ 이름이 가장 최신이라 회전에서 보존 대상으로 뽑혀 정상 과거 백업을 밀어낸다.
목록·간격·회전이 쓰는 정규식은 ``.part``에 걸리지 않으므로 미완성 파일은 세 함수
전부에서 자동으로 보이지 않는다.

**라벨 잠금은 맥·윈도우 양쪽 분기를 함께 쓴다.** 한쪽만 만들면 다른 쪽에서 조용히 잠금
없이 돈다 — 그것이 이 분기를 넣는 이유다. 양쪽 다 **비블로킹**으로 잡고 0.1초 간격으로
재시도하며, 타임아웃이면 예외를 낸다. 블로킹 대기를 쓰지 않는다.
"""
from __future__ import annotations

import errno
import logging
import os
import re
import sqlite3
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from yakdong_rx import config

logger = logging.getLogger(__name__)

#: 기동 백업의 라벨. 회전이 라벨별이므로, 크래시 루프가 아무리 돌아도 다른 라벨의
#: 백업을 한 개도 건드리지 못한다.
STARTUP_LABEL = "boot"

#: 마이그레이션 직전 백업의 라벨. 기동 백업과 섞이면 회전이 서로를 밀어낸다.
MIGRATION_LABEL = "migration"

#: 창을 닫을 때의 종료 백업 라벨(ADR-002 7-4). 그날 저장분이 그날 사본을 갖는다.
EXIT_LABEL = "exit"

#: 엑셀 가져오기 직전 백업 라벨(ADR-003 §8). 가져오기마다 뜨고 최소 간격이 없다.
IMPORT_LABEL = "import"

#: 기동 백업의 최소 간격(초). 이 안에 이미 백업이 있으면 건너뛴다.
STARTUP_MIN_INTERVAL_SECONDS = 3600

#: ``.part`` 미완성 사본을 "이전 실행의 잔재"로 판정하는 나이 하한(초).
#: 정상 실행이 ``.part``를 남기는 시간은 초 단위(백업 + 검증 직후 rename)이므로,
#: 이보다 오래 남아 있다는 것은 그 사본을 만들던 프로세스가 죽었다는 뜻이다.
PARTIAL_STALE_AGE_SECONDS = 3600

#: 잠금 경합으로 읽을 ``OSError.errno``. 맥·리눅스의 ``flock``은 ``EAGAIN``(=
#: ``BlockingIOError``)을, 윈도우의 ``msvcrt.locking``은 ``EDEADLOCK``·``EACCES``를 낸다.
#: 그 밖의 ``OSError``(권한·용량·I/O)는 경합이 아니므로 그대로 올려보낸다 — 전부를
#: "경합"으로 접으면 진짜 디스크 오류가 감춰진다.
_CONTENTION_ERRNOS = frozenset(
    getattr(errno, name)
    for name in ("EACCES", "EAGAIN", "EWOULDBLOCK", "EDEADLOCK", "EDEADLK")
    if hasattr(errno, name)
)


class BackupError(Exception):
    """백업을 만들지 못했다. 메시지에 파일명·경로를 싣지 않는다."""


# ── 운영체제별 파일 잠금 어댑터 ──────────────────────────────────────────────


def _lock_backend() -> str:
    """이 기계에서 쓸 잠금 어댑터의 이름.

    ``sys.platform``을 **호출 시점에** 본다 — 모듈 전역에 굳히면 테스트가 플랫폼을
    모의로 바꿔도 어댑터가 갈리지 않아, 한쪽 분기가 죽어 있어도 아무도 모른다.
    """
    return "windows" if sys.platform == "win32" else "posix"


def _acquire_posix(handle) -> None:
    """맥·리눅스: ``flock``을 **비블로킹**으로 건다."""
    import fcntl

    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _release_posix(handle) -> None:
    import fcntl

    fcntl.flock(handle, fcntl.LOCK_UN)


def _acquire_windows(handle) -> None:
    """윈도우: ``msvcrt.locking``을 **비블로킹**(``LK_NBLCK``)으로 건다.

    ``LK_LOCK``(블로킹 재시도)을 쓰지 않는다 — 맥 쪽과 대기 방식이 갈리면 같은
    타임아웃 규약을 둘 다 지킬 수 없다.
    """
    import msvcrt

    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)


def _release_windows(handle) -> None:
    import msvcrt

    handle.seek(0)
    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def _acquire(handle) -> None:
    if _lock_backend() == "windows":
        _acquire_windows(handle)
    else:
        _acquire_posix(handle)


def _release(handle) -> None:
    if _lock_backend() == "windows":
        _release_windows(handle)
    else:
        _release_posix(handle)


@contextmanager
def _label_lock(backup_dir: Path, label: str, timeout: float):
    """같은 라벨의 백업 실행을 상호 배제한다.

    같은 라벨로 두 백업이 정확히 같은 초에 시작하면 최종 파일명이 겹쳐 뒤엣것이
    앞엣것을 조용히 덮어쓴다. 그리고 ``.part`` 청소가 남의 진행 중 사본을 지운다.

    타임아웃을 넘기면 백업을 건너뛰지 않고 사유 있는 예외를 낸다 — 백업은 데이터
    보호 장치이므로 "잠금 때문에 조용히 안 만들어진다"가 가장 나쁜 결과다.
    """
    lock_path = backup_dir / f".{label}.lock"
    with open(lock_path, "w") as handle:
        deadline = time.monotonic() + timeout
        while True:
            try:
                _acquire(handle)
                break
            except OSError as exc:
                if exc.errno not in _CONTENTION_ERRNOS:
                    raise
                if time.monotonic() >= deadline:
                    raise BackupError(
                        f"같은 라벨의 백업이 이미 진행 중입니다 (label={label})"
                    ) from exc
                time.sleep(0.1)
        try:
            yield
        finally:
            _release(handle)


# ── 백업 만들기 ──────────────────────────────────────────────────────────────


def verify_integrity(path: Path | str) -> bool:
    """``path``에 ``PRAGMA integrity_check``를 돌린다. 예외를 밖으로 흘리지 않는다.

    0바이트 파일은 sqlite3가 "유효한 빈 DB"로 보고 검사를 통과시키지만, 이 모듈이
    만드는 백업은 언제나 스키마를 가진 DB의 사본이므로 0바이트는 잘림의 신호다.
    """
    p = Path(path)
    if not p.exists() or p.stat().st_size == 0:
        return False
    try:
        conn = sqlite3.connect(str(p))
    except sqlite3.Error:
        return False
    try:
        row = conn.execute("PRAGMA integrity_check").fetchone()
        return bool(row) and row[0] == "ok"
    except sqlite3.Error:
        return False
    finally:
        conn.close()


def _create_private(dest_path: Path) -> None:
    """대상 파일을 0600으로 **미리** 만들어 둔다.

    sqlite가 대상을 스스로 만들게 두면 그 파일은 기본 umask 권한으로 태어나고,
    좁히기 전까지 처방 DB 사본이 같은 기계의 다른 사용자에게 읽히는 창이 남는다.
    sqlite는 이미 있는 파일의 권한을 바꾸지 않으므로 먼저 좁게 만들면 창이 없다.
    (윈도우에서 ``chmod``는 읽기 전용 비트만 건드리지만, 실패하지는 않는다.)
    """
    fd = os.open(dest_path, os.O_CREAT | os.O_WRONLY, 0o600)
    os.close(fd)
    os.chmod(dest_path, 0o600)


def make_backup(src_path: Path | str, dest_path: Path | str) -> Path:
    """``src_path``를 읽기 전용으로 열어 ``dest_path``로 온라인 백업한다.

    쓰기 모드로 열면 원본 옆에 ``-wal``/``-shm``이 생기거나 저널이 회수되며 원본이
    변경된다. 백업 직후 무결성을 검증하고, 실패하면(또는 백업 자체가 예외를 던지면)
    대상 파일을 지운 뒤 예외를 올린다 — 불완전한 사본을 "백업"으로 남기지 않는다.
    """
    src_path = Path(src_path)
    dest_path = Path(dest_path)
    try:
        _create_private(dest_path)
        src_conn = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True)
        try:
            dest_conn = sqlite3.connect(str(dest_path))
            try:
                src_conn.backup(dest_conn)
            finally:
                dest_conn.close()
        finally:
            src_conn.close()
    except Exception:
        dest_path.unlink(missing_ok=True)
        raise

    if not verify_integrity(dest_path):
        dest_path.unlink(missing_ok=True)
        raise BackupError("백업 무결성 검증에 실패했습니다")
    dest_path.chmod(0o600)
    return dest_path


def _validate_label(label: str) -> None:
    """``label``이 경로 구분자·상위 참조 없는 단일 세그먼트인지 확인한다.

    라벨은 파일명과 잠금 파일 이름에 그대로 쓰이므로, 검증이 없으면 ``../``가 섞여
    지정한 폴더 밖으로 경로가 탈출한다.
    """
    if not label or "/" in label or "\\" in label or label in {".", ".."}:
        raise ValueError(f"잘못된 백업 라벨입니다: {label!r}")


def _backup_name_pattern(label: str) -> re.Pattern[str]:
    """완성된 백업 파일명에 **완전 일치**하는 정규식.

    ``re.escape``가 필수다 — 라벨에 정규식 메타문자가 섞이면 패턴이 넓어져 엉뚱한
    파일이 회전 대상으로 잡힌다.
    """
    return re.compile(rf"^{re.escape(label)}-\d{{8}}-\d{{6}}\.db$")


def _partial_name_pattern(label: str) -> re.Pattern[str]:
    return re.compile(rf"^{re.escape(label)}-\d{{8}}-\d{{6}}\.db\.part$")


def _cleanup_stale_partial_backups(backup_dir: Path, label: str) -> None:
    """이전 실행이 완성하지 못하고 남긴 ``.part``를 지운다.

    **나이 하한이 이 청소의 안전장치다.** 없으면 같은 라벨로 두 백업이 겹쳐 돌 때
    나중에 시작한 쪽의 청소가 먼저 시작한 쪽의 **진행 중** 사본을 지운다. 개별 삭제
    실패는 넘어간다 — 청소 실패가 백업 자체를 막으면 안 된다.
    """
    if not backup_dir.exists():
        return
    pattern = _partial_name_pattern(label)
    cutoff = time.time() - PARTIAL_STALE_AGE_SECONDS
    for p in backup_dir.iterdir():
        if not pattern.fullmatch(p.name) or not p.is_file() or p.is_symlink():
            continue
        try:
            if p.stat().st_mtime >= cutoff:
                continue
            p.unlink(missing_ok=True)
        except OSError:
            continue


def dated_backup(
    src_path: Path | str,
    backup_dir: Path | str,
    label: str,
    lock_timeout: float = 30.0,
) -> Path:
    """``{label}-YYYYMMDD-HHMMSS.db``로 백업을 만들고 그 경로를 돌려준다.

    **백업 폴더를 만들지 않는다.** 없으면 거절한다 — 외장 디스크가 빠졌거나 네트워크
    드라이브가 끊긴 상황에서 폴더를 새로 파면, 백업은 "성공"하면서 실제로는 마운트
    지점의 빈 로컬 폴더에 쌓이고 그 사실은 회복 시점에야 드러난다. 앱 기본 폴더만은
    :func:`ensure_default_backup_dir`가 미리 만든다.

    ``_validate_label``은 잠금보다 **먼저** 돈다 — 라벨에 경로 구분자가 섞이면 잠금
    파일 자체가 지정한 폴더 밖으로 탈출하기 때문이다.
    """
    _validate_label(label)
    src_path = Path(src_path)
    backup_dir = Path(backup_dir)
    if not backup_dir.is_dir():
        raise BackupError("백업 폴더에 접근할 수 없습니다")

    with _label_lock(backup_dir, label, lock_timeout):
        _cleanup_stale_partial_backups(backup_dir, label)
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        final_name = f"{label}-{timestamp}.db"
        dest_path = backup_dir / final_name
        tmp_path = backup_dir / f"{final_name}.part"
        make_backup(src_path, tmp_path)
        try:
            tmp_path.replace(dest_path)
        except FileNotFoundError as exc:
            # 검증까지 통과한 사본이 rename 직전에 사라졌다 — 같은 라벨로 겹쳐 도는
            # 다른 프로세스의 청소가 유일하게 알려진 원인이다.
            raise BackupError(
                f"미완성 백업 파일이 완료 직전에 사라졌습니다 (label={label})"
            ) from exc
    return dest_path


def ensure_default_backup_dir(backup_dir: Path) -> None:
    """백업 폴더가 **앱 기본 자리일 때만** 만든다.

    사용자가 지정한 폴더는 만들지 않는다(``config.validate_dir``와 같은 규칙) —
    그 자리는 저장 시점에 이미 존재를 확인했고, 지금 없다는 것은 접근할 수 없게
    됐다는 뜻이지 만들어야 한다는 뜻이 아니다.
    """
    if backup_dir == config.APP_DIR / "backups":
        backup_dir.mkdir(parents=True, exist_ok=True)


# ── 목록·회전·간격 ───────────────────────────────────────────────────────────


def list_backups(backup_dir: Path | str, label: str) -> list[Path]:
    """``label``의 완성된 백업을 **이름 오름차순**으로 돌려준다.

    ``st_mtime``이 아니라 이름으로 정렬한다 — 복사·동기화가 mtime을 건드릴 수 있지만
    ``YYYYMMDD-HHMMSS`` 이름은 사전순이 곧 시간순이라 흔들리지 않는다.
    하위 폴더로 내려가지 않고, 심링크는 세지 않는다.
    """
    _validate_label(label)
    backup_dir = Path(backup_dir)
    if not backup_dir.exists():
        return []
    pattern = _backup_name_pattern(label)
    matches = [
        p
        for p in backup_dir.iterdir()
        if pattern.fullmatch(p.name) and p.is_file() and not p.is_symlink()
    ]
    return sorted(matches, key=lambda p: p.name)


def _newest_by_mtime(backups: list[Path]) -> Path | None:
    """가장 최근에 쓰인 파일. 판정할 수 없으면 ``None``."""
    newest: Path | None = None
    newest_mtime = float("-inf")
    for p in backups:
        try:
            mtime = p.stat().st_mtime
        except OSError:
            continue
        if mtime > newest_mtime:
            newest, newest_mtime = p, mtime
    return newest


def prune_backups(backup_dir: Path | str, label: str, keep: int) -> int:
    """최신 ``keep``개만 남기고 지운다. 삭제 건수를 돌려준다.

    ``keep < 1``은 거절한다 — 호출자 실수를 조용히 삼키면 방금 만든 백업까지 회전
    대상이 되어 백업이 실질적으로 사라진다.

    **가장 최근에 쓰인 파일은 이름 순서와 무관하게 남긴다.** 이름 오름차순의 전제는
    "사전순 = 시간순"인데 시계가 되감기면 그 전제가 깨져 가장 최신 데이터를 담은
    사본이 가장 오래된 이름을 갖는다. 가드가 없으면 회전이 방금 만든 그 사본을
    1순위로 지운다 — 백업이 있는데 내용이 뒤로 가는, 가장 피해야 할 결과다.
    mtime을 정렬이 아니라 **삭제 제외 조건으로만** 쓰는 이유는 잘못 써도 최악이
    보존 개수 하나가 느는 것뿐이기 때문이다(보존 쪽으로 틀리는 판정이다).

    로그는 건수만 남긴다 — 파일명·경로는 남기지 않는다.
    """
    if keep < 1:
        raise ValueError(f"keep은 1 이상이어야 합니다: {keep!r}")
    backups = list_backups(backup_dir, label)
    excess = len(backups) - keep
    if excess <= 0:
        return 0
    protected = _newest_by_mtime(backups)
    deleted = 0
    for p in backups[:excess]:
        if p == protected:
            continue
        try:
            p.unlink(missing_ok=True)
            deleted += 1
        except OSError:
            continue
    logger.info("백업 회전: %d건 삭제", deleted)
    return deleted


def seconds_since_latest_backup(backup_dir: Path | str, label: str) -> float | None:
    """가장 최근 완성 백업 이후 경과 시간(초). 없으면 ``None``.

    값이 음수면(시계 되감김) **그대로 음수로** 돌려준다. 호출자는 그것을 "방금
    백업했다고 확신할 수 없다"로 읽고 건너뛰지 않는다 — 확신할 수 없을 때 백업하는
    쪽이 데이터 보호 방향이다.
    """
    backups = list_backups(backup_dir, label)
    if not backups:
        return None
    return time.time() - backups[-1].stat().st_mtime


def run_labeled_backup(label: str, min_interval_seconds: int | None) -> str:
    """``label``로 1회 백업을 시도한다. 사유 코드 넷 중 하나를 돌려준다.

    - ``"no-db"`` — DB 파일이 아직 없다(첫 기동)
    - ``"skipped"`` — 직전 백업이 최소 간격 안이다(``min_interval_seconds``가 ``None``이면 없음)
    - ``"ok"`` — 백업과 회전 성공
    - ``"failed"`` — 그 밖의 실패

    **어떤 예외도 밖으로 내지 않는다.** 이 함수는 기동·종료 경로에서 불린다 — 백업이 안
    된다고 진료를 못 보거나 창이 안 닫히면 안 된다. 실패는 결과값과 경고 로그로만 알리고,
    예외 메시지 본문(경로가 섞일 수 있다)은 싣지 않는다.

    회전이 실패해도 ``"ok"``를 뒤집지 않는다. 백업본은 이미 만들어졌고, 그것을 실패로
    보고하면 사용자가 "백업이 없다"고 읽는다.
    """
    try:
        db_file = config.db_path()
        backup_root = config.backup_dir()
        keep = config.backup_keep()
    except Exception as exc:  # noqa: BLE001 - 기동·종료 경로: 예외를 내보내지 않는다
        logger.warning(
            "백업 설정을 읽지 못했습니다 (label=%s, reason=%s)", label, type(exc).__name__
        )
        return "failed"

    if not db_file.exists():
        return "no-db"

    try:
        ensure_default_backup_dir(backup_root)
        if min_interval_seconds is not None:
            elapsed = seconds_since_latest_backup(backup_root, label)
            if elapsed is not None and 0 <= elapsed < min_interval_seconds:
                return "skipped"
        dated_backup(db_file, backup_root, label)
    except Exception as exc:  # noqa: BLE001 - 기동·종료 경로: 예외를 내보내지 않는다
        logger.warning("백업 실패 (label=%s, reason=%s)", label, type(exc).__name__)
        return "failed"

    try:
        prune_backups(backup_root, label, keep)
    except Exception as exc:  # noqa: BLE001 - 회전 실패는 "ok"를 뒤집지 않는다
        logger.warning("백업 회전 실패 (label=%s, reason=%s)", label, type(exc).__name__)
    return "ok"


def run_startup_backup() -> str:
    """기동 백업. 직전 기동 백업이 1시간 안이면 건너뛴다."""
    return run_labeled_backup(STARTUP_LABEL, STARTUP_MIN_INTERVAL_SECONDS)


def run_exit_backup() -> str:
    """종료 백업. **건너뛰기가 없다** — 한 시간 안에 두 번 닫아도 마지막 닫기 이후의
    저장분이 사본을 갖는다. 라벨별 보존 개수가 개수를 묶는다(ADR-002 7-4)."""
    return run_labeled_backup(EXIT_LABEL, None)
