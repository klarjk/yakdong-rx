"""`app.py` 배선 테스트 — 롤백 판정 1 · 미들웨어 2종.

라우터 5개 등록 + 준비 중 4경로 · `/health` · `/` 전부 200(롤백 판정 1), `base.html`의
내비 4항목·정적 자산 5종(롤백 판정 2), 미들웨어 정상 경로 1개 + 경계 4개.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from starlette.testclient import TestClient

from yakdong_rx.routes_common import confirmed, saved_prescription_id


@pytest.fixture
def app_client(tmp_path: Path, boot_settings):
    """임시 DB·백업 폴더로 앱을 기동한 `TestClient`.

    `base_url`을 `config.ALLOWED_HOSTS`에 있는 값으로 맞춘다 — 기본 `testserver`는
    허용목록 밖이라 모든 요청이 Host 검사에서 거절된다.
    """
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    boot_settings(
        {
            "db_path": str(tmp_path / "rx.db"),
            "backup_dir": str(backup_dir),
        }
    )
    from yakdong_rx.app import app

    with TestClient(app, base_url="http://127.0.0.1") as client:
        yield client


# ── 롤백 판정 1 — 라우터 5개 등록 + 전부 200 ─────────────────────────────────


def test_five_routers_are_registered():
    from yakdong_rx.app import app

    included = [r for r in app.routes if type(r).__name__ == "_IncludedRouter"]
    assert len(included) == 5


@pytest.mark.parametrize(
    "path",
    ["/health", "/", "/prescription", "/prescription/deleted", "/patients", "/settings"],
)
def test_health_root_and_placeholder_routes_return_200(app_client, path):
    response = app_client.get(path)

    assert response.status_code == 200


# ── 롤백 판정 2 — base.html 내비 4항목 + 정적 자산 5종 ───────────────────────


def test_base_html_has_four_nav_items_and_five_static_assets(app_client):
    response = app_client.get("/")
    body = response.text

    for label, path in (
        ("처방전", "/prescription"),
        ("되돌리기", "/prescription/deleted"),
        ("환자", "/patients"),
        ("설정", "/settings"),
    ):
        assert f'href="{path}"' in body
        assert label in body

    for asset in (
        "/static/shell.css",
        "/static/prescription.css",
        "/static/suggest.css",
        "/static/htmx.min.js",
        "/static/prescription.js",
    ):
        assert asset in body
    assert "console-chime.js" not in body


def test_nav_highlights_current_page(app_client):
    response = app_client.get("/settings")

    assert 'href="/settings" class="shell-nav-link is-active"' in response.text


# ── 미들웨어 — 정상 경로 1개 + 경계 4개 ──────────────────────────────────────


def test_same_origin_post_is_not_blocked_by_csrf_middleware(app_client):
    response = app_client.post(
        "/health-does-not-exist", headers={"sec-fetch-site": "same-origin"}
    )

    # CSRF 미들웨어를 통과했다는 것은 403이 아니라는 것으로 확인한다(경로 자체는 없다).
    assert response.status_code != 403


def test_cross_site_post_is_rejected_with_403(app_client):
    response = app_client.post(
        "/prescription", headers={"sec-fetch-site": "cross-site"}
    )

    assert response.status_code == 403


def test_post_without_sec_fetch_site_or_origin_headers_is_rejected_fail_closed(
    app_client,
):
    response = app_client.post("/prescription")

    assert response.status_code == 403


def test_get_is_not_subject_to_csrf_check(app_client):
    response = app_client.get("/", headers={"sec-fetch-site": "cross-site"})

    assert response.status_code == 200


def test_disallowed_host_is_rejected_with_400(app_client):
    response = app_client.get("/health", headers={"host": "evil.example.com"})

    assert response.status_code == 400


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


# ── 정적 파일 no-cache ────────────────────────────────────────────────────────


def test_static_file_response_carries_no_cache_header(tmp_path):
    """공유 패키지 `static/` 디렉터리를 건드리지 않고, 격리된 임시 폴더로 검증한다."""
    from starlette.applications import Starlette
    from starlette.routing import Mount

    from yakdong_rx.app import _RevalidatedStaticFiles

    (tmp_path / "probe.txt").write_text("probe")
    isolated_app = Starlette(
        routes=[Mount("/static", _RevalidatedStaticFiles(directory=tmp_path), name="static")]
    )

    with TestClient(isolated_app) as client:
        response = client.get("/static/probe.txt")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"
