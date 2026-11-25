"""자동 업데이트 서명 열쇠 도구(ADR-006 10절). 원장님 맥에서 돌린다 — 비밀 열쇠는 이 저장소 밖에 둔다.

하위 명령 셋이다.

- `genkey --out <비밀 열쇠 경로>` — 암호문을 두 번 묻고 비밀 열쇠를 암호 건 PKCS#8 PEM으로 쓴 뒤, 공개 열쇠(원본
  32바이트의 base64 한 줄)만 화면에 낸다. 저장소 안 경로·이미 있는 파일에는 쓰지 않는다.
- `sign --key <비밀 열쇠 경로> <판 정보>` — 판 정보 바이트 그대로에 서명하고 서명 64바이트의 base64를
  `<판 정보>.sig`에 쓴다. 판 정보 파일은 고치지 않는다.
- `verify --channel <stable|test> [--pubkey <key_id>=<base64>] <판 정보> [--installer <설치기>]` — 앱과 같은
  `update.verify_info`·`update.verify_file`로 검증한다. `--pubkey`가 없으면 앱에 심은 열쇠 표를 쓴다.

비밀 열쇠·암호문은 화면·로그·파일 어디에도 다시 내지 않는다. 맥 기본 `openssl`(LibreSSL)에 기대지 않는다(10-1).
실행: `uv run python tools/update_keys.py <하위 명령> …` (저장소 루트).
"""
from __future__ import annotations

import argparse
import base64
import getpass
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from yakdong_rx import update

ROOT = Path(__file__).resolve().parent.parent

Ask = Callable[[str], str]


def _public_b64(private: Ed25519PrivateKey) -> str:
    raw = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode("ascii")


def _inside_repo(path: Path) -> bool:
    resolved = path.expanduser().resolve()
    return resolved == ROOT or ROOT in resolved.parents


def genkey(out: Path, ask: Ask) -> int:
    if _inside_repo(out):
        print("저장소 안에는 비밀 열쇠를 쓰지 않습니다. 저장소 밖 경로를 주세요.", file=sys.stderr)
        return 2
    passphrase = ask("암호문: ")
    if not passphrase or passphrase != ask("암호문 다시: "):
        print("암호문이 비었거나 서로 다릅니다.", file=sys.stderr)
        return 2
    private = Ed25519PrivateKey.generate()
    pem = private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(passphrase.encode("utf-8")),
    )
    try:
        fd = os.open(out.expanduser(), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print("그 경로에 이미 파일이 있습니다. 덮어쓰지 않습니다.", file=sys.stderr)
        return 2
    with os.fdopen(fd, "wb") as handle:
        handle.write(pem)
    print(_public_b64(private))
    return 0


def sign(key: Path, info: Path, ask: Ask) -> int:
    data = info.read_bytes()
    try:
        private = serialization.load_pem_private_key(
            key.expanduser().read_bytes(), password=ask("암호문: ").encode("utf-8")
        )
    except (ValueError, TypeError):
        print("비밀 열쇠를 열 수 없습니다(암호문이 틀렸거나 열쇠 파일이 아닙니다).", file=sys.stderr)
        return 2
    if not isinstance(private, Ed25519PrivateKey):
        print("Ed25519 열쇠가 아닙니다.", file=sys.stderr)
        return 2
    target = info.with_name(info.name + ".sig")
    try:
        with open(target, "xb") as handle:
            handle.write(base64.b64encode(private.sign(data)) + b"\n")
    except FileExistsError:
        print("서명 파일이 이미 있습니다. 덮어쓰지 않습니다.", file=sys.stderr)
        return 2
    print(f"서명함: {target.name}")
    return 0


def _parse_pubkeys(values: Sequence[str]) -> dict[str, str]:
    keys: dict[str, str] = {}
    for value in values:
        key_id, sep, public = value.partition("=")
        if not sep or not key_id or not public:
            raise SystemExit("--pubkey 는 <key_id>=<base64> 모양입니다")
        keys[key_id] = public
    return keys


def verify(channel: str, info: Path, installer: Path | None, pubkeys: Sequence[str]) -> int:
    keys = _parse_pubkeys(pubkeys) if pubkeys else update.TRUSTED_KEYS.get(channel, {})
    sig = info.with_name(info.name + ".sig")
    try:
        fields = update.verify_info(info.read_bytes(), sig.read_bytes(), channel=channel, keys=keys)
        if installer is not None:
            if installer.name != fields["file"]:
                raise update.UpdateError("shape")
            update.verify_file(installer, fields["size"], fields["sha256"])
    except update.UpdateError as exc:
        print(f"검증 실패: {exc.code}", file=sys.stderr)
        return 1
    print(f"통과: 판 {fields['version']} · 채널 {fields['channel']} · 열쇠 {fields['key_id']}")
    return 0


def main(argv: Sequence[str] | None = None, ask: Ask = getpass.getpass) -> int:
    parser = argparse.ArgumentParser(description="자동 업데이트 서명 열쇠 도구(ADR-006 10절)")
    sub = parser.add_subparsers(dest="command", required=True)
    p_gen = sub.add_parser("genkey")
    p_gen.add_argument("--out", type=Path, required=True)
    p_sign = sub.add_parser("sign")
    p_sign.add_argument("--key", type=Path, required=True)
    p_sign.add_argument("info", type=Path)
    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--channel", choices=sorted(update.TRUSTED_KEYS), required=True)
    p_ver.add_argument("--pubkey", action="append", default=[])
    p_ver.add_argument("--installer", type=Path)
    p_ver.add_argument("info", type=Path)
    args = parser.parse_args(argv)
    if args.command == "genkey":
        return genkey(args.out, ask)
    if args.command == "sign":
        return sign(args.key, args.info, ask)
    return verify(args.channel, args.info, args.installer, args.pubkey)


if __name__ == "__main__":
    raise SystemExit(main())
