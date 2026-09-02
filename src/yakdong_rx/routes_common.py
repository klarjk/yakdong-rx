"""공통 라우트 · 처방전/처방 서식 라우터가 나눠 쓰는 헬퍼 · 요청 스코프 설정 스냅샷.

``confirmed``·``saved_prescription_id``는 원본 `main.py`의 `_confirmed`·
`_saved_prescription_id`를 그대로 옮긴다(값·경로 없는 순수 판독 함수). 응답 조립
헬퍼 넷(`_save_response`·`_delete_response`·`_export_response`·
`_formula_apply_response`)은 교차 사용이 없어 각 라우터에 귀속되고 여기 두지 않는다.
"""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from yakdong_rx import db, settings, shell
from yakdong_rx.templating import templates

router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


def _boot_notices(request: Request) -> tuple[dict, ...]:
    """기동 게이트가 새 DB를 만들었으면 그 사실을 알림 자리에 싣는다.

    문구·표시 위치는 001-N7이 정한다 — 여기서는 사실(코드 + 경로)만 나른다.
    """
    boot_result = getattr(request.app.state, "boot_result", None)
    if boot_result is None or not boot_result.db_created:
        return ()
    return ({"code": "db_created", "db_path": str(boot_result.db_path)},)


@router.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "base.html", shell.shell_context(notices=_boot_notices(request))
    )


def confirmed(value: str | None) -> bool:
    """"1"·"true"·"on"만 참이다. 그 밖은 전부 거짓(빈 값·오타·다른 문자열)."""
    return str(value or "").strip() in ("1", "true", "on")


def saved_prescription_id(raw) -> int | None:
    """hidden ``prescription_id``를 정수로 읽는다. 비었거나 숫자가 아니면 ``None``.

    ``isdigit()``이 아니라 ``isdecimal()``을 쓴다 — 윗첨자류(``"²"``)는
    ``isdigit()``을 통과시키지만 ``int()``가 ``ValueError``로 터진다.
    """
    text = "" if raw is None else str(raw).strip()
    if not text.isdecimal():
        return None
    return int(text)


def settings_snapshot() -> settings.Settings:
    """요청 스코프 설정 스냅샷. ``db.connect()``로 열어 요청당 한 번만 읽는다.

    FastAPI의 의존성 캐시(요청 하나 안에서 같은 의존성은 한 번만 호출된다)가
    "한 요청 안의 일관성"을 지킨다. 프로세스 수명 캐시는 두지 않는다 — 저장이
    커밋되면 다음 요청부터 새 값이다.
    """
    with db.connect() as conn:
        return settings.load_snapshot(conn)
