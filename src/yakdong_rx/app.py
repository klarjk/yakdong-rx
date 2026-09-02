"""FastAPI 앱 진입점 — 배선이 여기서 끝난다.

001-N8·N9·N10은 이 파일을 고치지 않는다. 라우터 5개가 이미 `include_router`돼 있고,
각 노드는 자기 라우터 파일에만 라우트를 더한다(ADR-001 결정 4-1).
"""
from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import PlainTextResponse

from yakdong_rx import (
    backup,
    config,
    db,
    routes_common,
    routes_formula,
    routes_patient,
    routes_rx,
    routes_settings,
)

_STATIC_DIR = Path(__file__).parent / "static"

# 상태를 바꿀 수 있는 메서드. GET·HEAD는 이 앱에서 쓰기를 하지 않는다.
_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class _RevalidatedStaticFiles(StaticFiles):
    """정적 파일에 `Cache-Control: no-cache`를 붙인다.

    헤더가 없으면 브라우저는 휴리스틱 캐싱으로 서버에 묻지도 않고 옛 파일을 쓴다.
    """

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["cache-control"] = "no-cache"
        return response


def _is_same_origin(request: Request) -> bool:
    """이 요청이 우리 화면에서 온 것인가. **판정 근거가 없으면 아니다**(fail-closed).

    `Sec-Fetch-Site`를 먼저 본다. `same-origin`만 통과한다. 없으면 `Origin`이 자기
    자신(`scheme://netloc`)과 같을 때만 통과한다. **둘 다 없으면 거절한다.**
    """
    site = request.headers.get("sec-fetch-site")
    if site is not None:
        return site == "same-origin"
    origin = request.headers.get("origin")
    if origin is None:
        return False
    return origin == f"{request.url.scheme}://{request.url.netloc}"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """기동 게이트 → 기동 백업. 라우트별 예외를 만들지 않는다.

    기동 게이트(`db.open_or_die`)가 예외를 내면 사유를 stderr에 남기고 그대로
    전파한다 — 앱을 띄우지 않는다. `sys.exit()`이 아닌 이유는 uvicorn이
    "Application startup failed"로 정상 종료 경로를 타게 하기 위해서다.

    기동 백업(`backup.run_startup_backup`)은 실패해도 기동을 막지 않는다 — 백업이
    안 된다고 진료를 못 보면 안 된다. 실패는 결과 코드로만 남는다.
    """
    try:
        app.state.boot_result = db.open_or_die()
    except Exception as exc:
        print(f"처방 DB를 열지 못해 기동을 중단합니다: {exc}", file=sys.stderr)
        raise
    app.state.backup_result = backup.run_startup_backup()
    yield


app = FastAPI(lifespan=lifespan)
app.mount("/static", _RevalidatedStaticFiles(directory=_STATIC_DIR), name="static")


@app.middleware("http")
async def block_cross_site_writes(request: Request, call_next):
    """브라우저발 교차 출처 쓰기를 끊는다(CSRF 방어). 라우트별 예외를 만들지 않는다."""
    if request.method in _UNSAFE_METHODS and not _is_same_origin(request):
        return PlainTextResponse("교차 출처 요청은 처리하지 않습니다.", status_code=403)
    return await call_next(request)


# ⚠ **등록 순서 = 바깥쪽 순서.** `add_middleware`는 나중에 등록한 것이 바깥이다(스택은
# 등록 역순으로 감싼다). 위조 `Host` 요청은 CSRF 판정에 도달하기 전에 끊어야 하므로,
# 이 등록이 `block_cross_site_writes` **아래**에 있어야 Host 검사가 CSRF 검사보다
# 바깥(먼저) 돈다.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(config.ALLOWED_HOSTS))

app.include_router(routes_common.router)
app.include_router(routes_rx.router)
app.include_router(routes_patient.router)
app.include_router(routes_settings.router)
app.include_router(routes_formula.router)
