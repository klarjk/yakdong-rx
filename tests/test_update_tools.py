"""자동 업데이트 도구(ADR-006 10-1·10-3·12-5) — 만들기 → 열쇠 → 서명 → 검증 왕복. 열쇠는 임시 폴더에만 둔다."""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

from yakdong_rx import update

_TOOLS = Path(__file__).resolve().parent.parent / "tools"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, _TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


keys_tool = _load("update_keys")
info_tool = _load("make_update_info")


def _ask(*answers: str):
    replies = iter(answers)
    return lambda prompt: next(replies)


@pytest.fixture
def release(tmp_path: Path):
    installer = tmp_path / "yakdong-rx-setup-0.20.0.exe"
    installer.write_bytes(b"MZ fake installer")
    info = tmp_path / "yakdong-rx-update.json"
    assert info_tool.main([
        "--installer", str(installer), "--version", "0.20.0", "--channel", "test",
        "--key-id", "t1", "--out", str(info),
    ]) == 0
    return installer, info


def _genkey(tmp_path: Path, capsys) -> tuple[Path, str]:
    secret = tmp_path / "secret" / "t1.pem"
    secret.parent.mkdir()
    assert keys_tool.main(["genkey", "--out", str(secret)], ask=_ask("pw", "pw")) == 0
    public = capsys.readouterr().out.strip()
    return secret, public


def test_made_info_has_exact_fields_and_passes_app_shape_after_signing(release, tmp_path, capsys):
    installer, info = release
    fields = json.loads(info.read_bytes())
    assert set(fields) == {"format", "product", "channel", "key_id", "version", "file", "size", "sha256", "issued"}
    assert fields["size"] == installer.stat().st_size

    secret, public = _genkey(tmp_path, capsys)
    assert keys_tool.main(["sign", "--key", str(secret), str(info)], ask=_ask("pw")) == 0
    assert keys_tool.main([
        "verify", "--channel", "test", "--pubkey", f"t1={public}", "--installer", str(installer), str(info),
    ]) == 0
    assert "통과: 판 0.20.0" in capsys.readouterr().out


def test_genkey_prints_only_public_key_and_writes_encrypted_pem(tmp_path, capsys):
    secret, public = _genkey(tmp_path, capsys)
    pem = secret.read_bytes()
    assert b"ENCRYPTED PRIVATE KEY" in pem
    assert len(public) == 44 and "PRIVATE" not in public
    if os.name != "nt":  # 윈도우에는 POSIX 권한 칸이 없다 — 열쇠 도구는 원장님 맥에서 돈다(ADR-006 10-1)
        assert (secret.stat().st_mode & 0o777) == 0o600


def test_genkey_refuses_path_inside_repository(capsys):
    target = _TOOLS / "should-not-exist.pem"
    assert keys_tool.main(["genkey", "--out", str(target)], ask=_ask("pw", "pw")) == 2
    assert not target.exists()


def test_genkey_refuses_mismatched_passphrase_and_existing_file(tmp_path):
    out = tmp_path / "k.pem"
    assert keys_tool.main(["genkey", "--out", str(out)], ask=_ask("a", "b")) == 2
    out.write_text("x")
    assert keys_tool.main(["genkey", "--out", str(out)], ask=_ask("pw", "pw")) == 2
    assert out.read_text() == "x"


def test_sign_with_wrong_passphrase_writes_nothing(release, tmp_path, capsys):
    _, info = release
    secret, _ = _genkey(tmp_path, capsys)
    assert keys_tool.main(["sign", "--key", str(secret), str(info)], ask=_ask("wrong")) == 2
    assert not info.with_name(info.name + ".sig").exists()


def test_verify_fails_for_changed_installer_and_for_empty_key_table(release, tmp_path, capsys):
    installer, info = release
    secret, public = _genkey(tmp_path, capsys)
    keys_tool.main(["sign", "--key", str(secret), str(info)], ask=_ask("pw"))
    installer.write_bytes(b"MZ fake installeR")
    assert keys_tool.main([
        "verify", "--channel", "test", "--pubkey", f"t1={public}", "--installer", str(installer), str(info),
    ]) == 1
    assert keys_tool.main(["verify", "--channel", "test", str(info)]) == 1  # 심은 열쇠 표가 비어 있다
    assert "검증 실패" in capsys.readouterr().err


@pytest.mark.parametrize(
    "args",
    [
        ["--version", "0.20"],
        ["--version", "0.21.0"],
        ["--channel", "beta"],
    ],
)
def test_make_info_refuses_mismatched_inputs(tmp_path, args):
    installer = tmp_path / "yakdong-rx-setup-0.20.0.exe"
    installer.write_bytes(b"x")
    base = {"--installer": str(installer), "--version": "0.20.0", "--channel": "test", "--key-id": "t1",
            "--out": str(tmp_path / "info.json")}
    base[args[0]] = args[1]
    argv = [item for pair in base.items() for item in pair]
    assert info_tool.main(argv) == 2
    assert not (tmp_path / "info.json").exists()


def test_made_info_is_accepted_by_app_verifier_with_same_key(release, tmp_path, capsys):
    installer, info = release
    secret, public = _genkey(tmp_path, capsys)
    keys_tool.main(["sign", "--key", str(secret), str(info)], ask=_ask("pw"))
    sig = info.with_name(info.name + ".sig").read_bytes()
    fields = update.verify_info(info.read_bytes(), sig, channel="test", keys={"t1": public})
    update.verify_file(installer, fields["size"], fields["sha256"])
