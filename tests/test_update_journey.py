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
_WANTED = {"TEST_KEY_T1", "STABLE_KEY_K1", "_CHANNEL", "channel_key", "pair_ok", "ed25519_ok", "_claimed",
           "refuse_write", "_READ_ONLY_GH", "check_old_release"}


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
    scope: dict = {"base64": base64, "hashlib": hashlib, "json": json, "Path": Path}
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


def test_journey_stable_key_is_the_app_stable_channel_key():
    assert J["STABLE_KEY_K1"] == update.TRUSTED_KEYS["stable"]["k1"]


def test_channel_key_follows_the_channel(monkeypatch):
    assert J["channel_key"]() == J["TEST_KEY_T1"]
    monkeypatch.setitem(J, "_CHANNEL", "stable")
    assert J["channel_key"]() == J["STABLE_KEY_K1"]


@pytest.mark.parametrize("args", [
    ("release", "edit", "v0.26.1", "--repo", "klarjk/yakdong-rx", "--latest"),
    ("release", "upload", "v0.26.2", "x"),
    ("release", "delete", "v0.26.2"),
    ("api", "-X", "PATCH", "repos/klarjk/yakdong-rx/releases/1"),
    ("release",),
    (),
])
def test_stable_channel_refuses_every_gh_call_but_reads(args):
    with pytest.raises(RuntimeError):
        J["refuse_write"]("stable", args)


def test_stable_channel_allows_release_view_and_download_only():
    J["refuse_write"]("stable", ("release", "view", "v0.26.2", "--repo", "klarjk/yakdong-rx"))
    J["refuse_write"]("stable", ("release", "download", "v0.26.1"))


def test_test_channel_may_switch_latest():
    J["refuse_write"]("test", ("release", "edit", "v0.3.0", "--latest"))


def _signed_release(tmp_path, private, *, channel="stable", version="0.26.1", body=b"installer bytes"):
    exe = tmp_path / f"yakdong-rx-setup-{version}.exe"
    exe.write_bytes(body)
    info = json.dumps({"format": 1, "product": "yakdong-rx", "channel": channel, "key_id": "k1",
                       "version": version, "file": exe.name, "size": len(body),
                       "sha256": hashlib.sha256(body).hexdigest(), "issued": "2026-11-29T00:00:00Z"}).encode()
    return exe, info, base64.b64encode(private.sign(info)) + b"\n"


def _stable_with_key(monkeypatch, private):
    monkeypatch.setitem(J, "STABLE_KEY_K1", base64.b64encode(_raw_pub(private)).decode("ascii"))
    monkeypatch.setitem(J, "_CHANNEL", "stable")


def test_check_old_release_accepts_signed_matching_installer(tmp_path, monkeypatch):
    private = Ed25519PrivateKey.generate()
    _stable_with_key(monkeypatch, private)
    exe, info, sig = _signed_release(tmp_path, private)
    assert J["check_old_release"](info, sig, exe, "0.26.1") == []


def test_check_old_release_names_each_mismatch(tmp_path, monkeypatch):
    private = Ed25519PrivateKey.generate()
    _stable_with_key(monkeypatch, private)
    exe, info, sig = _signed_release(tmp_path, private)
    exe.write_bytes(b"installer bytez")  # 크기는 같고 해시만 다르다
    assert J["check_old_release"](info, sig, exe, "0.26.1") == ["sha256"]
    exe.write_bytes(b"short")
    assert set(J["check_old_release"](info, sig, exe, "0.26.1")) == {"size", "sha256"}
    assert "version" in J["check_old_release"](info, sig, exe, "0.26.0")


def test_check_old_release_refuses_other_key_and_test_channel_info(tmp_path, monkeypatch):
    private = Ed25519PrivateKey.generate()
    _stable_with_key(monkeypatch, private)
    exe, info, sig = _signed_release(tmp_path, Ed25519PrivateKey.generate())
    assert "signature" in J["check_old_release"](info, sig, exe, "0.26.1")
    exe, info, sig = _signed_release(tmp_path, private, channel="test")
    assert J["check_old_release"](info, sig, exe, "0.26.1") == ["channel"]


def test_check_old_release_refuses_info_signed_under_another_key_id(tmp_path, monkeypatch):
    private = Ed25519PrivateKey.generate()
    _stable_with_key(monkeypatch, private)
    exe, info, _ = _signed_release(tmp_path, private)
    info = info.replace(b'"key_id": "k1"', b'"key_id": "t1"')
    assert J["check_old_release"](info, base64.b64encode(private.sign(info)), exe, "0.26.1") == ["key_id"]
