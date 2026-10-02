"""개발·E2E용 서버 실행 — 창 없이 서버만 띄운다. 설치본은 이 모듈이 아니라 ``desktop``으로 뜬다.

    YAKDONG_RX_DEV_TOKEN=<토큰> uv run python -m yakdong_rx.dev --port 8600

- 서버와 Vite를 함께 띄우는 것은 ``frontend``의 ``npm run dev``(scripts/dev.ts)가 한다 — 운영체제
  명령을 부르는 곳을 파이썬 쪽에 늘리지 않는다.
- E2E(Playwright)는 이 모듈이 **빌드된 화면을 직접 내주는 모양**으로 돈다(ADR-002 2-6 #10).
- 토큰은 ``YAKDONG_RX_DEV_TOKEN``에서 읽는다(묶음이 아닐 때만, ``config.dev_token``). 없으면 모든
  요청이 거절되므로 띄우지 않고 끝낸다. 자료 폴더는 ``YAKDONG_RX_HOME``으로 옮길 수 있다.
- 접속 로그는 끈다(쿼리 문자열에 이름·차트번호가 실린다). 로그는 표준 오류로만 낸다.
"""
from __future__ import annotations

import argparse
import sys

from yakdong_rx import config, logsetup


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m yakdong_rx.dev")
    parser.add_argument("--port", type=int, required=True, help="서버 포트(127.0.0.1 고정)")
    args = parser.parse_args(argv)

    if config.dev_token() is None:
        print(
            "YAKDONG_RX_DEV_TOKEN이 없습니다 — 화면이 서버를 부를 때 쓰는 개발용 토큰입니다. "
            "frontend에서 npm run dev로 띄우면 자동으로 만들어 넘깁니다.",
            file=sys.stderr,
        )
        return 2

    import uvicorn

    from yakdong_rx.app import app

    logsetup.configure(None)
    uvicorn.run(
        app,
        host=config.HOST,
        port=args.port,
        log_config=None,
        access_log=False,
        proxy_headers=False,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
