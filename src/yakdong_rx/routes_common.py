"""공통 API · 요청 스코프 설정 스냅샷."""
from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from yakdong_rx import db, settings

# 접두·태그 줄은 001-N18이 쓰고 이후 아무도 고치지 않는다(ADR-002 2-2).
router = APIRouter(prefix="/api/common", tags=["common"])


class BootNotice(BaseModel):
    """기동 게이트가 알리는 사실 하나. 문구·표시 자리는 화면이 정한다."""

    code: str
    db_path: str


class BootInfo(BaseModel):
    notices: list[BootNotice]


def _boot_notices(request: Request) -> list[BootNotice]:
    """기동 게이트가 새 DB를 만들었으면 그 사실을 알림 자리에 싣는다.

    문구·표시 위치는 001-N7이 정한다 — 여기서는 사실(코드 + 경로)만 나른다.
    """
    boot_result = getattr(request.app.state, "boot_result", None)
    if boot_result is None or not boot_result.db_created:
        return []
    return [BootNotice(code="db_created", db_path=str(boot_result.db_path))]


@router.get("/boot")
def boot(request: Request) -> BootInfo:
    """첫 화면이 읽는 기동 사실. 새 DB 알림이 여기 실린다(ADR-002 5-1)."""
    return BootInfo(notices=_boot_notices(request))


def settings_snapshot() -> settings.Settings:
    """요청 스코프 설정 스냅샷. ``db.connect()``로 열어 요청당 한 번만 읽는다.

    FastAPI의 의존성 캐시(요청 하나 안에서 같은 의존성은 한 번만 호출된다)가
    "한 요청 안의 일관성"을 지킨다. 프로세스 수명 캐시는 두지 않는다 — 저장이
    커밋되면 다음 요청부터 새 값이다.
    """
    with db.connect() as conn:
        return settings.load_snapshot(conn)
