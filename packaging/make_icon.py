"""설치본 아이콘(`yakdong-rx.ico`)과 맥 앱 아이콘(`yakdong-rx.icns`)을 원본 그림 `yakdong-rx-icon.png`에서 만든다.

    uv run --with pillow python packaging/make_icon.py

원본은 런처 앱 실행 펼침의 약동 아이콘(256px, 초록 둥근 타일 + 흰 선 약탕기, 2026-11-20 원장님 지정)이다.
벡터 원본이 없어 맥 판(824)은 확대본이다 — 더 큰 원본이 생기면 같은 이름으로 바꿔 넣고 다시 돌린다.
Pillow는 이 스크립트만 쓰므로 의존성에 넣지 않는다. 결과 `.ico`·`.icns`는 저장소에 커밋하고 빌드는 그것을 쓴다.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
SRC = HERE / "yakdong-rx-icon.png"
SIZES = (16, 24, 32, 48, 256)
OUT = HERE / "yakdong-rx.ico"
#: 제작자 맥 앱의 아이콘(ADR-004 8-2). 맥 앱 명세는 비공개 확장 저장소에 있고, 아이콘은 본체 자산이라 여기 둔다.
MAC_OUT = HERE / "yakdong-rx.icns"
MAC_CANVAS = 1024
MAC_BODY = 824


def _mac_canvas(drawn: Image.Image) -> Image.Image:
    """맥 아이콘 판(1024). 맥 아이콘은 판을 꽉 채우지 않는다 — 그림을 824로 줄여 가운데 두고 둘레를 비운다."""
    canvas = Image.new("RGBA", (MAC_CANVAS, MAC_CANVAS), (0, 0, 0, 0))
    inset = (MAC_CANVAS - MAC_BODY) // 2
    canvas.paste(drawn.resize((MAC_BODY, MAC_BODY), Image.LANCZOS), (inset, inset))
    return canvas


def main() -> None:
    drawn = Image.open(SRC).convert("RGBA")
    drawn.resize((256, 256), Image.LANCZOS).save(OUT, format="ICO", sizes=[(s, s) for s in SIZES])
    print(OUT)
    _mac_canvas(drawn).save(MAC_OUT, format="ICNS")
    print(MAC_OUT)


if __name__ == "__main__":
    main()
