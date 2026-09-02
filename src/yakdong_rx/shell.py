"""화면 껍데기(``base.html``) 컨텍스트 골격.

이 모듈은 도메인을 담지 않는다. 표시용 사전 조립 7종(`patient`~`userform`이 실제
값을 갖는 것)은 001-N7 몫이다 — 여기서는 그 여섯 자리를 ``None``으로 비워 둔다.

**시그니처는 키워드 전용이다.** 원본(`console.shell_context`)은 대기실 스냅샷을
첫 번째 필수 위치 인자로 받았고, 그 자리가 라우터 셋을 전부 대기실 모듈에 묶던
지점이었다. 이 판에는 대기실이 없으므로 그 인자 자체를 만들지 않는다.
"""
from __future__ import annotations

from collections.abc import Sequence

#: 반환 dict가 갖는 키. 이 목록이 정본이다 — 개수(10개)가 아니라 이름이 기준이다.
_KEYS: Sequence[str] = (
    "page",
    "page_level",
    "strip",
    "notices",
    "patient",
    "history",
    "save",
    "delete",
    "export",
    "userform",
)


def shell_context(
    *,
    page: str = "prescription",
    resolution=None,
    history=None,
    notices=(),
) -> dict:
    """껍데기(``base.html``) 렌더 컨텍스트.

    ``resolution``·``history``는 001-N7이 채울 자리를 위해 시그니처만 미리 연다 —
    이 골격은 그 값을 쓰지 않는다. ``notices``는 기동 게이트가 알리는 사실(예:
    새 DB를 만들었다)을 이 자리까지만 실어 준다 — 문구·자리를 정하는 것은 001-N7이다.
    """
    return {
        "page": page,
        "page_level": "ok",
        "strip": None,
        "notices": list(notices),
        "patient": None,
        "history": None,
        "save": None,
        "delete": None,
        "export": None,
        "userform": None,
    }
