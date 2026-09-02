"""설정 라우터. 이 트랙 시점에는 준비 중 화면 하나뿐이다 — 001-N9가 이어받는다."""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from yakdong_rx import shell
from yakdong_rx.templating import templates

router = APIRouter()


@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "base.html", shell.shell_context(page="settings")
    )
