"""처방전 라우터. 이 트랙 시점에는 준비 중 화면 둘뿐이다.

담당 파일 표에는 없었으나(계획서 발견 사항 ①) `app.py`가 완결 상태로 끝나려면
이 자리가 필요하다 — 001-N7이 이어받아 채운다.
"""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from yakdong_rx import shell
from yakdong_rx.templating import templates

router = APIRouter()


@router.get("/prescription", response_class=HTMLResponse)
def prescription(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "base.html", shell.shell_context(page="prescription")
    )


@router.get("/prescription/deleted", response_class=HTMLResponse)
def prescription_deleted(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "base.html", shell.shell_context(page="deleted")
    )
