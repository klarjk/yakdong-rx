"""설치본 아이콘(`yakdong-rx.ico`)과 맥 앱 아이콘(`yakdong-rx.icns`)을 그린다 — 디자인 사양서 4절,
`frontend/public/favicon.svg`와 같은 모양.

    uv run --with pillow python packaging/make_icon.py

Pillow는 이 스크립트만 쓰므로 의존성에 넣지 않는다. 결과 `.ico`·`.icns`는 저장소에 커밋하고 빌드는 그것을 쓴다.
좌표는 favicon.svg의 64 단위 그대로이고, 8배로 크게 그린 뒤 줄인다(가장자리 계단 방지).
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

PRIMARY = "#2E5E3E"
WHITE = "#FFFFFF"
SIZES = (16, 24, 32, 48, 256)
OUT = Path(__file__).resolve().parent / "yakdong-rx.ico"
#: 제작자 맥 앱의 아이콘(ADR-004 8-2). 맥 앱 명세는 비공개 확장 저장소에 있고, 아이콘은 본체 자산이라 여기 둔다.
MAC_OUT = Path(__file__).resolve().parent / "yakdong-rx.icns"
MAC_CANVAS = 1024
MAC_BODY = 824

_SUPER = 2048  # 그리는 크기(px). 64 단위 × 32


def _draw() -> Image.Image:
    k = _SUPER / 64
    image = Image.new("RGBA", (_SUPER, _SUPER), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, _SUPER - 1, _SUPER - 1), radius=round(14 * k), fill=PRIMARY)
    stroke = round(4 * k)

    def line(points, *, closed=False):
        pts = [(x * k, y * k) for x, y in points]
        if closed:
            pts.append(pts[0])
        draw.line(pts, fill=WHITE, width=stroke, joint="curve")
        # 둥근 끝·꺾임 — 꼭짓점마다 원을 찍는다.
        r = stroke / 2
        for x, y in pts:
            draw.ellipse((x - r, y - r, x + r, y + r), fill=WHITE)

    line([(19, 12), (38, 12), (47, 21), (47, 52), (19, 52)], closed=True)  # 종이 윤곽
    line([(38, 12), (38, 21), (47, 21)])  # 접힌 모서리
    line([(25, 31), (41, 31)])
    line([(25, 38), (41, 38)])
    line([(25, 45), (36, 45)])
    return image


def _mac_canvas(drawn: Image.Image) -> Image.Image:
    """맥 아이콘 판(1024). 맥 아이콘은 판을 꽉 채우지 않는다 — 그림을 824로 줄여 가운데 두고 둘레를 비운다."""
    canvas = Image.new("RGBA", (MAC_CANVAS, MAC_CANVAS), (0, 0, 0, 0))
    inset = (MAC_CANVAS - MAC_BODY) // 2
    canvas.paste(drawn.resize((MAC_BODY, MAC_BODY), Image.LANCZOS), (inset, inset))
    return canvas


def main() -> None:
    drawn = _draw()
    drawn.resize((256, 256), Image.LANCZOS).save(OUT, format="ICO", sizes=[(s, s) for s in SIZES])
    print(OUT)
    _mac_canvas(drawn).save(MAC_OUT, format="ICNS")
    print(MAC_OUT)


if __name__ == "__main__":
    main()
