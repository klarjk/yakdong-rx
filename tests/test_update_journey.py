"""러너 갱신 여정(tools/update_journey/journey.py)의 서명 쌍 검증 — 러너에 cryptography가 없어 순수 파이썬으로 둔 것.

journey.py는 윈도우 전용 모듈을 맨 위에서 들이므로 통째로 import하지 않고, 검증에 쓰는 정의만 떼어 실행한다.
"""
from __future__ import annotations

import ast
import base64
import hashlib
import json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from yakdong_rx import update

JOURNEY = Path(__file__).resolve().parents[1] / "tools" / "update_journey" / "journey.py"
_WANTED = {"TEST_KEY_T1", "pair_ok", "ed25519_ok", "_claimed"}


def _load() -> dict:
    tree = ast.parse(JOURNEY.read_text(encoding="utf-8"))
    keep = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and (node.name in _WANTED or node.name.startswith("_ed_")):
            keep.append(node)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = {t.id for t in targets if isinstance(t, ast.Name)}
            if names & _WANTED or any(n.startswith("_ED_") for n in names):
                keep.append(node)
    scope: dict = {"base64": base64, "hashlib": hashlib, "json": json}
    exec(compile(ast.Module(body=[ast.parse("from __future__ import annotations").body[0], *keep],
                            type_ignores=[]), str(JOURNEY), "exec"), scope)
    return scope


J = _load()


def _raw_pub(private: Ed25519PrivateKey) -> bytes:
    return private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def test_journey_test_key_is_the_app_test_channel_key():
    assert J["TEST_KEY_T1"] == update.TRUSTED_KEYS["test"]["t1"]


@pytest.mark.parametrize("message", [b"", b"x", json.dumps({"version": "0.3.0"}).encode() * 7])
def test_pure_ed25519_accepts_what_cryptography_signs(message):
    private = Ed25519PrivateKey.generate()
    assert J["ed25519_ok"](_raw_pub(private), message, private.sign(message))


def test_pure_ed25519_accepts_rfc8032_vector_1():
    public = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
    signature = bytes.fromhex("e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555"
                              "fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")
    assert J["ed25519_ok"](public, b"", signature)
    assert not J["ed25519_ok"](public, b"\x00", signature)


def test_pure_ed25519_rejects_other_message_other_key_and_flipped_bit():
    private = Ed25519PrivateKey.generate()
    signature = private.sign(b"0.3.0")
    assert not J["ed25519_ok"](_raw_pub(private), b"0.1.0", signature)
    assert not J["ed25519_ok"](_raw_pub(Ed25519PrivateKey.generate()), b"0.3.0", signature)
    flipped = bytes([signature[0] ^ 1]) + signature[1:]
    assert not J["ed25519_ok"](_raw_pub(private), b"0.3.0", flipped)
    assert not J["ed25519_ok"](_raw_pub(private), b"0.3.0", signature[:63])


def test_pair_ok_reads_signature_text_like_the_app(monkeypatch):
    private = Ed25519PrivateKey.generate()
    monkeypatch.setitem(J, "TEST_KEY_T1", base64.b64encode(_raw_pub(private)).decode("ascii"))
    new, old = b'{"version": "0.3.0"}', b'{"version": "0.1.0"}'
    sig_new = base64.b64encode(private.sign(new)) + b"\n"
    assert J["pair_ok"](new, sig_new)
    assert not J["pair_ok"](old, sig_new)  # 판 정보와 서명이 서로 다른 판 — 006-N14의 가설
    assert not J["pair_ok"](new, b"not base64!!")
    assert J["_claimed"](new) == "0.3.0" and J["_claimed"](b"\xff") is None and J["_claimed"](b"[1]") is None
