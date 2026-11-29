"""FastAPI 앱 진입점 — 배선이 여기서 끝난다.

001-N7~N10은 이 파일을 고치지 않는다(ADR-002 2-6 #2). 라우터 5개가 이미 등록돼 있고,
각 노드는 자기 라우터 파일에 `/api` 라우트만 더한다.

요청이 지나는 겹(바깥 → 안):

1. Host 허용목록(400) — DNS 리바인딩.
2. 실행별 토큰(401) — **기본 거절.** 토큰 없이 열리는 것은 `/health`·`/`·빌드 화면에 실제로
   있는 정적 파일의 GET·HEAD뿐이다(ADR-002 4-3).
3. 쓰기 출처 검사(403) — 브라우저발 교차 출처 쓰기. 토큰 뒤의 둘째 겹이다.
"""
from __future__ import annotations

import hmac
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Sequence

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response

from yakdong_rx import (
    backup,
    builtinformula,
    config,
    db,
    exthost,
    routes_common,
    routes_ext,
    routes_formula,
    routes_import,
    routes_patient,
    routes_rx,
    routes_settings,
)

logger = logging.getLogger(__name__)

#: 빌드된 화면 자리. Vite가 `build.outDir`로 여기 쓴다(ADR-002 6-3).
WEB_DIR = Path(__file__).parent / "web"

#: 화면이 토큰을 싣는 헤더.
TOKEN_HEADER = "x-yakdong-token"

# 상태를 바꿀 수 있는 메서드. GET·HEAD는 이 앱에서 쓰기를 하지 않는다.
_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_READ_METHODS = frozenset({"GET", "HEAD"})

#: `/`의 `index.html`에 붙는 머리글. 토큰이 창 다리에만 있으므로 화면에 스크립트가
#: 끼어드는 것이 토큰 유출의 남은 길이고, 이 머리글이 그것을 좁힌다. 스크립트 출처는 넓히지 않는다.
#: ``'unsafe-eval'`` 하나는 pywebview 6.2.1 때문이다 — 창 다리를 ``new Function``으로 만들고 다리 호출의
#: 반환값을 ``eval``로 돌려준다. 없으면 다리가 생기지 않아 토큰을 못 받는다(맥 실측, 2026-10-03 원장님 승인).
#: 화면 코드는 ``eval``을 쓰지 않는다.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self'; connect-src 'self'; "
    "img-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
    "frame-ancestors 'none'"
)

#: 화면 파일(`/`와 빌드 정적 파일)에 붙는 머리글.
_PAGE_HEADERS = {
    "content-security-policy": CONTENT_SECURITY_POLICY,
    "x-content-type-options": "nosniff",
    "cache-control": "no-cache",
}


class _RevalidatedStaticFiles(StaticFiles):
    """정적 파일에 `Cache-Control: no-cache`와 화면 응답 머리글을 붙인다.

    헤더가 없으면 브라우저는 휴리스틱 캐싱으로 서버에 묻지도 않고 옛 파일을 쓴다.
    CSP를 여기에도 붙인다 — `index.html`이 `/index.html`로 열려도 `/`와 같은 보안 수준이다.
    """

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers.update(_PAGE_HEADERS)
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


def _token_matches(request: Request) -> bool:
    """헤더의 토큰이 서버 토큰과 같은가. 서버 토큰이 비었으면 언제나 아니다(fail-closed)."""
    expected = getattr(request.app.state, "api_token", None)
    if not expected:
        return False
    supplied = request.headers.get(TOKEN_HEADER, "")
    return hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))


def _is_open_without_token(request: Request, web_files: StaticFiles | None) -> bool:
    """토큰 없이 열어 두는 셋인가(ADR-002 4-3). `/health`만은 서버 토큰이 비어도 열린다."""
    if request.method not in _READ_METHODS:
        return False
    path = request.url.path
    if path == "/health":
        return True
    if not getattr(request.app.state, "api_token", None):
        return False
    if path == "/":
        return True
    if web_files is None or path.startswith("/api"):
        return False
    # 경로 문자열이 아니라 "정적 서빙이 그 파일을 찾았는가"로 판정한다 — 빌드가 루트에
    # 내놓는 아이콘이 깨지지 않고, 없는 경로·폴더 밖 경로는 거절된다.
    # 파일 시스템이 이름으로 받지 못하는 경로(널 문자, 윈도우의 금지 문자·다른 드라이브)는
    # 찾기 자체가 예외를 낸다 — 그것도 "없음"이다.
    try:
        full_path, stat = web_files.lookup_path(path.lstrip("/"))
        return stat is not None and Path(full_path).is_file()
    except (ValueError, OSError):
        return False


def _operation_id(route: APIRoute) -> str:
    """오퍼레이션 ID = `<태그>_<함수 이름>`. 태그가 없으면 함수 이름(ADR-002 2-2)."""
    if route.tags:
        return f"{route.tags[0]}_{route.name}"
    return route.name


@asynccontextmanager
async def lifespan(app: FastAPI):
    """기동 게이트 → 기본 서식 적재 → 기동 백업 → 확장 상주 작업 → (요청 처리) → 확장 멈춤 → 종료 백업.

    기동 게이트(`db.open_or_die`)가 예외를 내면 **그 예외를 `app.state.startup_error`에
    남기고** 그대로 전파한다 — 앱을 띄우지 않는다. 설치본은 콘솔 창이 없어 표준 오류가
    보이지 않으므로, 실행기가 이 자리를 읽어 메시지 상자로 보인다(ADR-002 1-4).

    기동·종료 백업은 실패해도 앱을 막지 않는다 — 실패는 결과 코드로만 남는다.
    """
    app.state.startup_error = None
    try:
        app.state.boot_result = db.open_or_die()
    except Exception as exc:
        app.state.startup_error = exc
        logger.error("기동 게이트 실패 (reason=%s)", type(exc).__name__)
        raise
    logger.info("기동 게이트 통과 (db_created=%s)", app.state.boot_result.db_created)
    # 기본 서식은 요청을 받기 전에만 갈아끼운다 — 실행 중 formula_template이 바뀌지 않는다(ADR-008 결정 5).
    builtinformula.sync()
    app.state.backup_result = backup.run_startup_backup()
    logger.info("기동 백업 결과=%s", app.state.backup_result)
    # 게이트가 실패하면 위에서 끝나므로 여기 닿지 않는다 — 확장 작업은 게이트 뒤에만 뜬다(ADR-004 1-8).
    app.state.ext.start()
    yield
    # 확장이 멈추지 않아도 3초 뒤 돌아온다 — 종료 백업은 언제나 돈다.
    await app.state.ext.stop()
    app.state.exit_backup_result = backup.run_exit_backup()
    logger.info("종료 백업 결과=%s", app.state.exit_backup_result)


def create_app(
    *,
    frozen: bool = config.FROZEN,
    web_dir: Path | None = WEB_DIR,
    extensions: Sequence[object] = (),
) -> FastAPI:
    """앱을 조립한다. 시험이 설치본 모드·빌드 화면 자리를 바꿔 끼울 수 있게 함수로 둔다.

    ``extensions``는 실행 진입점이 건넨 확장 목록이다. 본체는 확장을 찾지 않는다(ADR-004 1-1).
    어긋난 확장은 빼고 상태로 남긴다 — 확장 하나의 등록 실패가 기동을 막지 않는다.

    설치본(``frozen``)에서는 문서 경로(`/openapi.json`·`/docs`·`/redoc`)를 끈다 — 진료 기록
    API의 지도를 줄 이유가 없다. `app.openapi()`는 그대로 돈다(타입 생성이 쓴다).
    """
    docs = {} if not frozen else {"openapi_url": None, "docs_url": None, "redoc_url": None}
    application = FastAPI(
        lifespan=lifespan,
        generate_unique_id_function=_operation_id,
        title="yakdong-rx",
        **docs,
    )
    # 서버 토큰. 실행기가 기동마다 덮어쓴다. 개발 실행은 환경 변수 토큰(묶음 아닐 때만).
    application.state.api_token = config.dev_token()
    application.state.ext = exthost.Registry(extensions)

    web_files: StaticFiles | None = None
    if web_dir is not None and web_dir.is_dir():
        web_files = _RevalidatedStaticFiles(directory=web_dir)

    @application.api_route("/health", methods=["GET", "HEAD"], include_in_schema=False)
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    def index() -> Response:
        index_file = web_dir / "index.html" if web_dir is not None else None
        if index_file is None or not index_file.is_file():
            return PlainTextResponse(
                "화면 빌드가 없습니다. frontend에서 npm run build를 먼저 실행하세요.",
                status_code=503,
            )
        return FileResponse(index_file, headers=_PAGE_HEADERS)

    @application.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        """모양이 틀린 요청의 422. 기본 응답은 보낸 값(``input``)을 되돌려 준다 — 환자 이름이 실릴 수 있어
        종류·자리·문장만 남긴다."""
        errors = [{"type": e["type"], "loc": e["loc"], "msg": e["msg"]} for e in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": jsonable_encoder(errors)})

    application.include_router(routes_common.router)
    application.include_router(routes_rx.router)
    application.include_router(routes_patient.router)
    application.include_router(routes_settings.router)
    application.include_router(routes_formula.router)
    application.include_router(routes_import.router)  # ADR-003이 허락한 한 줄(002-N4)
    application.include_router(routes_ext.router)  # 확장이 없어도 언제나 둔다(ADR-004 3-1)

    if web_files is not None:
        # 라우트 뒤에 둔다 — 위의 경로가 먼저 맞고, 남은 GET만 빌드 화면 파일로 간다.
        application.mount("/", web_files, name="web")

    @application.middleware("http")
    async def block_cross_site_writes(request: Request, call_next):
        """브라우저발 교차 출처 쓰기를 끊는다(CSRF 방어). 라우트별 예외를 만들지 않는다."""
        if request.method in _UNSAFE_METHODS and not _is_same_origin(request):
            return PlainTextResponse("교차 출처 요청은 처리하지 않습니다.", status_code=403)
        return await call_next(request)

    @application.middleware("http")
    async def require_token(request: Request, call_next):
        """기본 거절. 응답 본문에 환자 정보가 실릴 자리가 없다."""
        if _is_open_without_token(request, web_files) or _token_matches(request):
            response = await call_next(request)
            if request.url.path.startswith("/api"):
                # 진료 기록 응답을 화면 엔진의 캐시에 남기지 않는다.
                response.headers["cache-control"] = "no-store"
            return response
        logger.warning("토큰 없는 요청 거절 (method=%s)", request.method)
        return PlainTextResponse("앱을 다시 시작하세요.", status_code=401)

    # ⚠ **등록 순서 = 바깥쪽 순서.** 나중에 등록한 미들웨어가 바깥이다. 위조 `Host` 요청은
    # 토큰·CSRF 판정에 닿기 전에 끊어야 하므로 이 등록이 맨 아래에 있어야 한다.
    application.add_middleware(TrustedHostMiddleware, allowed_hosts=list(config.ALLOWED_HOSTS))
    return application


app = create_app()
