"""설치본 아이콘(`yakdong-rx.ico`)을 그린다 — 디자인 사양서 4절, `frontend/public/favicon.svg`와 같은 모양.

    uv run --with pillow python packaging/make_icon.py

Pillow는 이 스크립트만 쓰므로 의존성에 넣지 않는다. 결과 `.ico`는 저장소에 커밋하고 빌드는 그것을 쓴다.
좌표는 favicon.svg의 64 단위 그대로이고, 8배로 크게 그린 뒤 줄인다(가장자리 계단 방지).
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

PRIMARY = "#2E5E3E"
WHITE = "#FFFFFF"
SIZES = (16, 24, 32, 48, 256)
OUT = Path(__file__).resolve().parent / "yakdong-rx.ico"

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


def main() -> None:
    base = _draw().resize((256, 256), Image.LANCZOS)
    base.save(OUT, format="ICO", sizes=[(s, s) for s in SIZES])
    print(OUT)


if __name__ == "__main__":
    main()
