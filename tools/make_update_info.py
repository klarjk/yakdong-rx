"""서명 안 된 판 정보 만들기(ADR-006 8-2·12-5). 게시 작업이 설치기를 만든 뒤 부른다.

서명은 하지 않는다 — 원장님이 초안에서 내려받아 `tools/update_keys.py sign`으로 한다(10-3).
만든 바이트는 서명 뒤 고치지 않으므로, 이 도구가 낸 파일을 그대로 올린다.

실행: `python tools/make_update_info.py --installer <설치기> --version <판> --channel <stable|test> --key-id <열쇠> --out <파일>`
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

from yakdong_rx import update


def build(installer: Path, version: str, channel: str, key_id: str, now: datetime | None = None) -> bytes:
    """판 정보 바이트(UTF-8 JSON). 판·이름·채널이 맞지 않으면 `ValueError`."""
    update.parse_version(version)
    if channel not in update.TRUSTED_KEYS:
        raise ValueError("모르는 채널입니다")
    if not key_id:
        raise ValueError("열쇠 이름이 비었습니다")
    name = f"yakdong-rx-setup-{version}.exe"
    if installer.name != name:
        raise ValueError(f"설치기 이름이 {name} 이 아닙니다")
    size = installer.stat().st_size
    if not 1 <= size <= update.MAX_INSTALLER_BYTES:
        raise ValueError("설치기 크기가 범위를 벗어났습니다")
    digest = hashlib.sha256()
    with open(installer, "rb") as handle:
        for chunk in iter(lambda: handle.read(update.CHUNK_BYTES), b""):
            digest.update(chunk)
    issued = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    info = {
        "format": update.INFO_FORMAT,
        "product": update.PRODUCT,
        "channel": channel,
        "key_id": key_id,
        "version": version,
        "file": name,
        "size": size,
        "sha256": digest.hexdigest(),
        "issued": issued,
    }
    return (json.dumps(info, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="서명 안 된 자동 업데이트 판 정보 만들기(ADR-006)")
    parser.add_argument("--installer", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--channel", required=True)
    parser.add_argument("--key-id", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        data = build(args.installer, args.version, args.channel, args.key_id)
    except (ValueError, OSError) as exc:
        print(f"판 정보를 만들지 못했습니다: {exc}", file=sys.stderr)
        return 2
    args.out.write_bytes(data)
    print(f"만듦: {args.out.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
