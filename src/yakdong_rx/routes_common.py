"""공통 API · 요청 스코프 설정 스냅샷."""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from yakdong_rx import db, report, settings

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


class ReportChannel(BaseModel):
    """신고 창구. 화면은 ``key``로 열기를 요청한다 — 주소를 보내지 않는다. ``url``은 직접 입력용으로 보인다."""

    key: str
    label: str
    url: str
    note: str


class ErrorReportContents(BaseModel):
    """보고 파일에 들어가는 것·들어가지 않는 것과 신고 창구. 설정 화면 카드가 이 글자를 그대로 보인다."""

    included: list[str]
    excluded: list[str]
    channels: list[ReportChannel]


class ErrorReportMade(BaseModel):
    """만든 파일의 이름만. 폴더 경로는 싣지 않는다 — 「폴더 열기」가 서버 쪽에서 연다."""

    file_name: str


class ErrorReportFailed(BaseModel):
    message: str


class ErrorReportOpened(BaseModel):
    opened: bool


@router.get("/error-report")
def error_report_contents() -> ErrorReportContents:
    return ErrorReportContents(
        included=list(report.INCLUDED),
        excluded=list(report.EXCLUDED),
        channels=[ReportChannel(key=c.key, label=c.label, url=c.url, note=c.note) for c in report.CHANNELS],
    )


@router.post("/error-report", responses={409: {"model": ErrorReportFailed}})
def make_error_report() -> ErrorReportMade:
    """오류 보고 파일을 이 컴퓨터에 만든다. 앱은 이 파일을 어디로도 보내지 않는다(003-N10)."""
    try:
        made = report.make()
    except report.ReportFailed as exc:
        return JSONResponse(  # type: ignore[return-value]
            status_code=409, content=ErrorReportFailed(message=str(exc)).model_dump()
        )
    return ErrorReportMade(file_name=made.file_name)


@router.post("/error-report/folder/open")
def open_error_report_folder() -> ErrorReportOpened:
    """보고 폴더를 연다. 화면이 경로를 보내는 자리가 없다(ADR-002 7-1)."""
    return ErrorReportOpened(opened=report.open_folder())


@router.post("/error-report/channel/{key}/open", responses={404: {"model": ErrorReportFailed}})
def open_report_channel(key: str) -> ErrorReportOpened:
    """신고 창구를 브라우저로 연다. 여는 주소는 서버 표(``report.CHANNELS``)의 값뿐이다(DEV_PLAN-011 011-N7)."""
    opened = report.open_channel(key)
    if opened is None:
        return JSONResponse(  # type: ignore[return-value]
            status_code=404, content=ErrorReportFailed(message="없는 신고 창구입니다.").model_dump()
        )
    return ErrorReportOpened(opened=opened)


def settings_snapshot() -> settings.Settings:
    """요청 스코프 설정 스냅샷. ``db.connect()``로 열어 요청당 한 번만 읽는다.

    FastAPI의 의존성 캐시(요청 하나 안에서 같은 의존성은 한 번만 호출된다)가
    "한 요청 안의 일관성"을 지킨다. 프로세스 수명 캐시는 두지 않는다 — 저장이
    커밋되면 다음 요청부터 새 값이다.
    """
    with db.connect() as conn:
        return settings.load_snapshot(conn)
