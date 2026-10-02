"""`app.py` 배선 테스트 — 라우트 규칙(ADR-002 2-2) · 토큰 기본 거절(4-3·4-5) · Host/출처 검사 ·
빌드 화면 서빙과 CSP(4-6) · 설치본 문서 끄기(2-4).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from starlette.testclient import TestClient

from yakdong_rx import app as app_module
from yakdong_rx.routes_common import confirmed, saved_prescription_id

TOKEN = "test-token-0123456789"
AUTH = {"x-yakdong-token": TOKEN}

_TAGS = ("common", "prescription", "patients", "settings", "formula")


@pytest.fixture
def web_dir(tmp_path: Path) -> Path:
    """빌드된 화면 자리의 흉내. 실제 `npm run build` 산출물에 기대지 않는다."""
    root = tmp_path / "web"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<!doctype html><title>약동 처방전</title>", encoding="utf-8")
    (root / "assets" / "index-abc.js").write_text("console.log(1)", encoding="utf-8")
    (root / "favicon.ico").write_bytes(b"\x00\x00\x01\x00")
    return root


@pytest.fixture
def make_client(tmp_path: Path, boot_settings, web_dir: Path):
    """임시 DB·백업 폴더로 기동한 앱의 `TestClient`를 만드는 함수.

    `base_url`을 `config.ALLOWED_HOSTS`에 있는 값으로 맞춘다 — 기본 `testserver`는
    허용목록 밖이라 모든 요청이 Host 검사에서 거절된다.
    """
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    boot_settings({"db_path": str(tmp_path / "rx.db"), "backup_dir": str(backup_dir)})
    clients: list[TestClient] = []

    def make(*, token: str | None = TOKEN, frozen: bool = False, web: Path | None = web_dir):
        application = app_module.create_app(frozen=frozen, web_dir=web)
        application.state.api_token = token
        client = TestClient(application, base_url="http://127.0.0.1")
        client.__enter__()
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.__exit__(None, None, None)


@pytest.fixture
def client(make_client):
    return make_client()


# ── 라우트 규칙 — 001-N8·N9·N10 병렬의 전제(ADR-002 2-2·2-7 판정 1) ─────────────


def _api_routes(application):
    return [r for r in application.routes if isinstance(r, APIRoute)]


def test_five_routers_declare_their_fixed_prefix_and_tag():
    from yakdong_rx import (
        routes_common,
        routes_formula,
        routes_patient,
        routes_rx,
        routes_settings,
    )

    declared = {
        (m.router.prefix, tuple(m.router.tags))
        for m in (routes_common, routes_rx, routes_patient, routes_settings, routes_formula)
    }

    assert declared == {
        ("/api/common", ("common",)),
        ("/api/prescription", ("prescription",)),
        ("/api/patients", ("patients",)),
        ("/api/settings", ("settings",)),
        ("/api/formula", ("formula",)),
    }


def test_every_api_route_has_exactly_one_known_tag():
    for route in _api_routes(app_module.app):
        if not route.path.startswith("/api"):
            continue
        assert len(route.tags) == 1, route.path
        assert route.tags[0] in _TAGS, route.path


def test_api_operation_ids_follow_tag_prefix_rule_and_are_unique():
    schema = app_module.app.openapi()
    ids = [
        op["operationId"]
        for path, item in schema["paths"].items()
        if path.startswith("/api")
        for op in item.values()
    ]

    pattern = re.compile(r"^(common|prescription|patients|settings|formula)_[a-z0-9_]+$")
    assert ids, "API 경로가 하나도 없으면 규칙 시험이 비어 통과한다"
    assert all(pattern.fullmatch(i) for i in ids), ids
    assert len(ids) == len(set(ids))


def test_only_health_and_root_live_outside_api():
    """`/api` 밖에 데이터 경로가 생기면 이 시험이 깬다(토큰 기본 거절과 짝)."""
    outside = {
        r.path
        for r in app_module.app.routes
        if getattr(r, "path", None) is not None
        and r.name != "web"
        and r.path not in ("/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc")
        and not r.path.startswith("/api")
    }

    assert outside == {"/health", "/"}


def test_openapi_is_still_generated_when_docs_are_turned_off():
    """설치본에서 문서 경로를 꺼도 `app.openapi()`는 돈다 — 타입 생성이 이것에 기댄다."""
    frozen_app = app_module.create_app(frozen=True)

    schema = frozen_app.openapi()

    assert "/api/common/boot" in schema["paths"]


def test_frozen_app_does_not_serve_docs(make_client):
    client = make_client(frozen=True)

    for path in ("/openapi.json", "/docs", "/redoc"):
        assert client.get(path, headers=AUTH).status_code in (401, 404)


# ── 토큰 — 기본 거절, 열어 둔 셋(ADR-002 4-3·4-5) ─────────────────────────────


def test_api_get_with_right_token_returns_200(client):
    response = client.get("/api/common/boot", headers=AUTH)

    assert response.status_code == 200
    assert "notices" in response.json()


def test_api_get_without_token_is_401(client):
    response = client.get("/api/common/boot")

    assert response.status_code == 401
    assert "notices" not in response.text


def test_api_get_with_wrong_token_is_401(client):
    response = client.get("/api/common/boot", headers={"x-yakdong-token": TOKEN + "x"})

    assert response.status_code == 401


def test_unknown_path_outside_api_is_401_without_token(client):
    """없는 경로를 404로 알려 주지 않는다 — 기본 거절이다."""
    response = client.get("/prescription")

    assert response.status_code == 401


@pytest.mark.parametrize("path", ["/health", "/", "/assets/index-abc.js", "/favicon.ico"])
def test_open_paths_need_no_token(client, path):
    response = client.get(path)

    assert response.status_code == 200


def test_head_on_open_path_needs_no_token(client):
    assert client.head("/health").status_code == 200


def test_missing_static_file_is_401_not_404(client):
    response = client.get("/assets/does-not-exist.js")

    assert response.status_code == 401


def test_path_traversal_out_of_web_dir_is_not_served(client, web_dir: Path):
    (web_dir.parent / "secret.txt").write_text("x", encoding="utf-8")

    response = client.get("/assets/../../secret.txt")

    assert response.status_code in (401, 404)


def test_path_the_file_system_cannot_name_is_401_not_500(client):
    # 널 문자는 정적 파일 찾기에서 ValueError가 된다 — 토큰 검사 전에 터지면 안 된다.
    response = client.get("/%00")

    assert response.status_code == 401


def test_post_to_open_path_still_needs_token(client):
    """열어 둔 셋은 GET·HEAD만이다."""
    response = client.post("/health", headers={"sec-fetch-site": "same-origin"})

    assert response.status_code == 401


@pytest.mark.parametrize("empty", [None, ""])
def test_empty_server_token_rejects_everything_except_health(make_client, empty):
    """토큰 설정이 빠졌으면 fail-closed — 빈 헤더가 빈 토큰과 같다고 통과하지 않는다."""
    client = make_client(token=empty)

    assert client.get("/health").status_code == 200
    assert client.get("/").status_code == 401
    assert client.get("/assets/index-abc.js").status_code == 401
    assert client.get("/api/common/boot", headers={"x-yakdong-token": ""}).status_code == 401


# ── Host·출처 검사 — 토큰과 함께 둘째 겹으로 남는다 ─────────────────────────────


def test_same_origin_post_passes_csrf_check(client):
    response = client.post(
        "/api/common/does-not-exist", headers={**AUTH, "sec-fetch-site": "same-origin"}
    )

    # 토큰·출처 검사를 통과했다는 것은 401·403이 아니라는 것으로 확인한다(경로 자체는 없다).
    assert response.status_code not in (401, 403)


def test_cross_site_post_is_rejected_with_403(client):
    response = client.post(
        "/api/common/boot", headers={**AUTH, "sec-fetch-site": "cross-site"}
    )

    assert response.status_code == 403


def test_post_without_sec_fetch_site_or_origin_headers_is_rejected_fail_closed(client):
    response = client.post("/api/common/boot", headers=AUTH)

    assert response.status_code == 403


def test_vite_dev_proxy_shape_without_sec_fetch_site_passes(client):
    """개발 실행(ADR-002 4-4 개발 행): 프록시가 `changeOrigin: false`면 Host와 Origin이 둘 다 5173."""
    response = client.post(
        "/api/common/does-not-exist",
        headers={**AUTH, "host": "127.0.0.1:5173", "origin": "http://127.0.0.1:5173"},
    )

    assert response.status_code not in (401, 403)


def test_vite_dev_proxy_with_change_origin_would_be_rejected(client):
    """`changeOrigin: true`였다면 Host가 서버 포트로 바뀌어 헤더 없는 쓰기가 막힌다(이 설정을 쓰지 않는 근거)."""
    response = client.post(
        "/api/common/does-not-exist",
        headers={**AUTH, "host": "127.0.0.1:8600", "origin": "http://127.0.0.1:5173"},
    )

    assert response.status_code == 403


def test_disallowed_host_is_rejected_with_400(client):
    response = client.get("/health", headers={"host": "evil.example.com"})

    assert response.status_code == 400


# ── 빌드 화면 서빙·CSP(ADR-002 4-6) ────────────────────────────────────────────


def test_root_serves_built_index_with_csp_and_no_cache(client):
    response = client.get("/")

    assert response.status_code == 200
    assert "약동 처방전" in response.text
    csp = response.headers["content-security-policy"]
    for directive in (
        "default-src 'self'",
        "script-src 'self'",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "frame-ancestors 'none'",
    ):
        assert directive in csp
    # 스크립트 출처는 자기 출처뿐이다. 'unsafe-eval'만은 pywebview 창 다리가 요구한다 — 인라인은 막는다.
    script_src = csp.split("script-src", 1)[1].split(";", 1)[0].split()
    assert script_src == ["'self'", "'unsafe-eval'"]
    assert response.headers["cache-control"] == "no-cache"


def test_root_without_build_says_so(make_client, tmp_path: Path):
    client = make_client(web=tmp_path / "no-build")

    response = client.get("/")

    assert response.status_code == 503
    assert "npm run build" in response.text


def test_static_file_response_carries_no_cache_header(client):
    response = client.get("/assets/index-abc.js")

    assert response.headers["cache-control"] == "no-cache"


def test_index_html_by_its_own_name_carries_the_same_csp(client):
    # 같은 화면이 `/index.html`로 열려도 보안 수준이 같아야 한다.
    root = client.get("/")
    direct = client.get("/index.html")

    assert direct.status_code == 200
    assert direct.headers["content-security-policy"] == root.headers["content-security-policy"]
    assert direct.headers["x-content-type-options"] == "nosniff"


def test_api_responses_are_not_stored_in_cache(client):
    response = client.get("/api/common/boot", headers=AUTH)

    assert response.headers["cache-control"] == "no-store"


def test_root_never_carries_the_token(client):
    assert TOKEN not in client.get("/").text


# ── `confirmed` · `saved_prescription_id` ────────────────────────────────────


@pytest.mark.parametrize("value", ["1", "true", "on"])
def test_confirmed_accepts_only_the_three_truthy_strings(value):
    assert confirmed(value) is True


@pytest.mark.parametrize("value", [None, "", "0", "false", "yes"])
def test_confirmed_rejects_everything_else(value):
    assert confirmed(value) is False


def test_confirmed_strips_surrounding_whitespace_before_matching():
    assert confirmed(" 1 ") is True


def test_saved_prescription_id_parses_decimal_digits():
    assert saved_prescription_id("42") == 42


def test_saved_prescription_id_rejects_non_decimal_digits_instead_of_raising():
    """`isdigit()`이면 통과했을 윗첨자(`"²"`)가 `isdecimal()`에서는 `None`이 된다."""
    assert saved_prescription_id("²") is None
    assert saved_prescription_id(None) is None
    assert saved_prescription_id("") is None
