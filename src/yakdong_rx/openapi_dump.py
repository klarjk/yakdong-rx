"""서버를 띄우지 않고 OpenAPI 문서를 파일로 쓴다 — 화면 타입 생성의 입력(ADR-002 2-3).

    uv run python -m yakdong_rx.openapi_dump frontend/.generated/openapi.json

`npm run gen:api`가 부른다. 설치본 모드에서 문서 경로를 꺼도 `app.openapi()`는 돈다.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def dump(out_path: Path) -> None:
    from yakdong_rx.app import create_app

    schema = create_app(web_dir=None).openapi()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(schema, ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("사용법: python -m yakdong_rx.openapi_dump <출력 파일>", file=sys.stderr)
        return 2
    dump(Path(argv[0]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
