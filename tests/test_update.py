"""자동 업데이트(ADR-006) — 판 정보 검증·판 비교·받기·적용 판정·끄기.

바깥 접속은 하지 않는다. update._fetch가 여는 OpenerDirector.open을 가짜로 바꿔 끼우거나,
열리면 시험이 실패하도록 막아 둔다. 열쇠는 시험마다 새로 만든다 — 저장소에 실제 열쇠를 두지 않는다.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from yakdong_rx import config, update

CURRENT = "0.19.1"
REPO = "example/yakdong-rx-update-fake"


def _pub_b64(private: Ed25519PrivateKey) -> str:
    raw = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode("ascii")


def _info(version: str = "0.20.0", *, payload: bytes = b"installer-bytes", channel: str = "test",
          key_id: str = "t1", **override) -> dict:
    info = {
        "format": 1,
        "product": "yakdong-rx",
        "channel": channel,
        "key_id": key_id,
        "version": version,
        "file": f"yakdong-rx-setup-{version}.exe",
        "size": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
        "issued": "2026-12-01T00:00:00Z",
    }
    info.update(override)
    return info


def _sign(private: Ed25519PrivateKey, info_bytes: bytes) -> bytes:
    return base64.b64encode(private.sign(info_bytes)) + b"\n"


@pytest.fixture
def key() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.generate()


@pytest.fixture
def keys(key) -> dict[str, str]:
    return {"t1": _pub_b64(key)}


# ── 판 비교 ──────────────────────────────────────────────────────────────────


def test_parse_version_accepts_three_integers():
    assert update.parse_version("0.20.10") == (0, 20, 10)


@pytest.mark.parametrize("text", ["0.20", "0.20.0-rc1", "v0.20.0", "0.20.0.1", "a.b.c", "", "12345.0.0", None, "0.20.0\n"])
def test_parse_version_rejects_other_shapes(text):
    with pytest.raises(ValueError):
        update.parse_version(text)


def test_is_newer_compares_numbers_not_text():
    assert update.is_newer("0.10.0", "0.9.9")
    assert not update.is_newer("0.19.1", "0.19.1")
    assert not update.is_newer("0.19.0", "0.19.1")


# ── 판 정보 검증 ─────────────────────────────────────────────────────────────


def test_verify_info_returns_fields_for_good_signature(key, keys):
    data = json.dumps(_info()).encode()
    info = update.verify_info(data, _sign(key, data), channel="test", keys=keys)
    assert info["version"] == "0.20.0"
    assert info["file"] == "yakdong-rx-setup-0.20.0.exe"


def test_verify_info_rejects_everything_when_key_table_is_empty(key):
    data = json.dumps(_info()).encode()
    with pytest.raises(update.UpdateError) as caught:
        update.verify_info(data, _sign(key, data), channel="test", keys={})
    assert caught.value.code == "sig"


def test_verify_info_rejects_signature_of_other_key(keys):
    data = json.dumps(_info()).encode()
    other = Ed25519PrivateKey.generate()
    with pytest.raises(update.UpdateError) as caught:
        update.verify_info(data, _sign(other, data), channel="test", keys=keys)
    assert caught.value.code == "sig"


def test_verify_info_rejects_one_changed_byte(key, keys):
    data = json.dumps(_info()).encode()
    signature = _sign(key, data)
    tampered = data.replace(b"0.20.0", b"0.30.0")
    with pytest.raises(update.UpdateError) as caught:
        update.verify_info(tampered, signature, channel="test", keys=keys)
    assert caught.value.code == "sig"


@pytest.mark.parametrize("signature", [b"", b"not base64!!", base64.b64encode(b"x" * 63), b"A" * 300])
def test_verify_info_rejects_malformed_signature(key, keys, signature):
    data = json.dumps(_info()).encode()
    with pytest.raises(update.UpdateError) as caught:
        update.verify_info(data, signature, channel="test", keys=keys)
    assert caught.value.code == "sig"


def test_verify_info_rejects_key_id_that_did_not_sign(key):
    # 서명한 열쇠는 t1인데 판 정보는 t2를 댄다 — 칸과 실제 서명 열쇠가 어긋나면 거절한다.
    other = Ed25519PrivateKey.generate()
    data = json.dumps(_info(key_id="t2")).encode()
    with pytest.raises(update.UpdateError) as caught:
        update.verify_info(data, _sign(key, data), channel="test",
                           keys={"t1": _pub_b64(key), "t2": _pub_b64(other)})
    assert caught.value.code == "shape"


@pytest.mark.parametrize(
    "override",
    [
        {"product": "other"},
        {"channel": "stable"},
        {"version": "0.20"},
        {"file": "../yakdong-rx-setup-0.20.0.exe"},
        {"file": "yakdong-rx-setup-0.21.0.exe"},
        {"size": 0},
        {"size": True},
        {"size": 300 * 1024 * 1024 + 1},
        {"sha256": "ABC"},
        {"issued": 5},
        {"extra": 1},
    ],
)
def test_verify_info_rejects_bad_shape_even_when_signed(key, keys, override):
    data = json.dumps(_info(**override)).encode()
    with pytest.raises(update.UpdateError) as caught:
        update.verify_info(data, _sign(key, data), channel="test", keys=keys)
    assert caught.value.code == "shape"


def test_verify_info_reports_unknown_format_separately(key, keys):
    data = json.dumps(_info(format=2)).encode()
    with pytest.raises(update.UpdateError) as caught:
        update.verify_info(data, _sign(key, data), channel="test", keys=keys)
    assert caught.value.code == "format"


def test_verify_info_rejects_missing_field(key, keys):
    info = _info()
    del info["issued"]
    data = json.dumps(info).encode()
    with pytest.raises(update.UpdateError) as caught:
        update.verify_info(data, _sign(key, data), channel="test", keys=keys)
    assert caught.value.code == "shape"


def test_verify_info_rejects_oversized_info(key, keys):
    data = json.dumps(_info(issued="x" * update.MAX_INFO_BYTES)).encode()
    with pytest.raises(update.UpdateError):
        update.verify_info(data, _sign(key, data), channel="test", keys=keys)


# ── 받기 (가짜 게시 자리) ────────────────────────────────────────────────────


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, boot_settings, key, keys):
    """설치본 윈도우인 것처럼 갈래를 열고, 게시 자리를 가짜로 바꾼다."""
    update_dir = tmp_path / "update"
    monkeypatch.setattr(config, "UPDATE_DIR", update_dir)
    monkeypatch.setattr(update, "enabled_here", lambda: True)
    monkeypatch.setattr(update, "read_channel", lambda: "test")
    monkeypatch.setattr(update, "TRUSTED_KEYS", {"stable": {}, "test": keys})
    monkeypatch.setattr(update, "PUBLISH_REPOS", {"stable": "", "test": REPO})
    monkeypatch.setattr(update, "__version__", CURRENT)
    served: dict[str, bytes] = {}
    opened: list[str] = []

    def fake_open(self, request, *args, **kwargs):
        url = request.full_url if hasattr(request, "full_url") else request
        opened.append(url)
        if url not in served:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return _Response(served[url])

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", fake_open)

    class Env:
        dir = update_dir
        boot = staticmethod(boot_settings)
        urls = opened
        files = served

        @staticmethod
        def publish(version="0.20.0", payload=b"installer-bytes", served_payload=None, **override):
            info = _info(version, payload=payload, **override)
            data = json.dumps(info).encode()
            base = f"https://github.com/{REPO}/releases"
            served[f"{base}/latest/download/yakdong-rx-update.json"] = data
            served[f"{base}/latest/download/yakdong-rx-update.json.sig"] = _sign(key, data)
            served[f"{base}/download/v{version}/{info['file']}"] = (
                payload if served_payload is None else served_payload
            )
            return info

    return Env


def test_check_downloads_verified_installer_and_records_pending(env):
    env.publish()
    assert update.check_once() == "ok"
    state = update.load_state()
    assert state["pending"]["version"] == "0.20.0"
    assert (env.dir / "yakdong-rx-setup-0.20.0.exe").read_bytes() == b"installer-bytes"
    assert not list(env.dir.glob("*.part"))


def test_check_sends_only_product_user_agent(env, monkeypatch):
    env.publish()
    seen = []
    real = urllib.request.OpenerDirector.open

    def spy(self, request, *args, **kwargs):
        seen.append(dict(request.header_items()))
        return real(self, request, *args, **kwargs)

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", spy)
    update.check_once()
    assert seen and all(headers == {"User-agent": f"yakdong-rx/{CURRENT}"} for headers in seen)


def test_check_records_last_check_and_skips_within_20_hours(env):
    env.publish()
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    update.check_once(now=now)
    env.urls.clear()
    assert update.check_once(now=now + timedelta(hours=19)) == "skip"
    assert env.urls == []
    assert update.check_once(now=now + timedelta(hours=20)) != "skip"


SIG_URL = f"https://github.com/{REPO}/releases/latest/download/yakdong-rx-update.json.sig"
INFO_URL = f"https://github.com/{REPO}/releases/latest/download/yakdong-rx-update.json"


def _check_line(caplog) -> str:
    lines = [r.getMessage() for r in caplog.records if "step=check" in r.getMessage()]
    assert len(lines) == 1
    return lines[0]


def test_sig_rejection_by_other_key_logs_key_mismatch_and_claimed_version(env, caplog):
    info = env.publish()
    env.files[SIG_URL] = _sign(Ed25519PrivateKey.generate(), json.dumps(info).encode())
    caplog.set_level("INFO", logger="yakdong_rx.update")
    assert update.check_once() == "sig"
    line = _check_line(caplog)
    assert "result=sig" in line and "target=0.20.0" in line and "reason=key_mismatch" in line


def test_sig_rejection_of_malformed_signature_logs_sig_shape(env, caplog):
    env.publish()
    env.files[SIG_URL] = b"not base64!!"
    caplog.set_level("INFO", logger="yakdong_rx.update")
    assert update.check_once() == "sig"
    line = _check_line(caplog)
    assert "reason=sig_shape" in line and "target=0.20.0" in line


@pytest.mark.parametrize("body", [b"not json", json.dumps({"version": "0.20.0; name"}).encode(),
                                  json.dumps(["0.20.0"]).encode()])
def test_sig_rejection_logs_no_target_when_claimed_version_is_not_a_version(env, caplog, body):
    env.publish()
    env.files[INFO_URL] = body
    caplog.set_level("INFO", logger="yakdong_rx.update")
    assert update.check_once() == "sig"
    line = _check_line(caplog)
    assert "target=-" in line and "reason=key_mismatch" in line


def test_check_rejects_installer_with_wrong_hash(env):
    env.publish(served_payload=b"installer-bytez")
    assert update.check_once() == "hash"
    assert update.load_state().get("pending") is None
    assert not list(env.dir.glob("*.exe")) and not list(env.dir.glob("*.part"))


def test_check_stops_reading_installer_larger_than_declared(env):
    env.publish(served_payload=b"installer-bytes-and-more")
    assert update.check_once() == "size"
    assert not list(env.dir.glob("*.exe")) and not list(env.dir.glob("*.part"))


def test_check_does_not_download_same_or_older_version(env):
    env.publish(version=CURRENT)
    assert update.check_once() == "no_update"
    env.publish(version="0.18.0")
    assert update.check_once(force=True) == "no_update"
    assert not any("/download/v" in url for url in env.urls)


def test_check_does_not_download_version_that_failed_twice(env):
    env.publish()
    update.save_state({"failures": {"0.20.0": 2}})
    assert update.check_once() == "failed_twice"
    assert not any("/download/v" in url for url in env.urls)


def test_check_reports_not_found_while_repo_is_private(env):
    assert update.check_once() == "not_found"


def test_check_with_empty_repo_table_opens_nothing(env, monkeypatch):
    monkeypatch.setattr(update, "PUBLISH_REPOS", {"stable": "", "test": ""})
    assert update.check_once() == "not_configured"
    assert env.urls == []


def test_disabled_setting_opens_no_connection(env, monkeypatch):
    env.publish()
    env.boot({"auto_update": False})

    def forbidden(*args, **kwargs):
        raise AssertionError("끈 동안 바깥 접속을 열었다")

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", forbidden)
    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    assert update.check_once(force=True) == "off"
    assert update.start_checker() is None
    update.check_on_failure()


def test_invalid_setting_value_counts_as_off(env):
    env.publish()
    env.boot({"auto_update": "yes"})
    assert update.check_once(force=True) == "off"
    assert env.urls == []


def test_turning_off_mid_download_stops_and_removes_part(env, monkeypatch):
    payload = b"x" * (update.CHUNK_BYTES * 3)
    env.publish(payload=payload)
    real_read = _Response.read
    calls = {"n": 0}

    def read(self, size=-1):
        chunk = real_read(self, size)
        if size == update.CHUNK_BYTES and len(chunk) == update.CHUNK_BYTES:
            calls["n"] += 1
            if calls["n"] == 1:
                env.boot({"auto_update": False})
        return chunk

    monkeypatch.setattr(_Response, "read", read)
    assert update.check_once() == "off"
    assert not list(env.dir.glob("*.part")) and not list(env.dir.glob("*.exe"))


def test_new_download_removes_older_pending_installer(env):
    env.publish("0.20.0")
    assert update.check_once() == "ok"
    env.publish("0.21.0")
    assert update.check_once(force=True) == "ok"
    assert [p.name for p in env.dir.glob("*.exe")] == ["yakdong-rx-setup-0.21.0.exe"]
    assert update.load_state()["pending"]["version"] == "0.21.0"


def test_failed_download_of_newer_version_keeps_existing_pending(env):
    env.publish("0.20.0")
    assert update.check_once() == "ok"
    env.publish("0.21.0", served_payload=b"broken")
    assert update.check_once(force=True) == "size"
    assert update.load_state()["pending"]["version"] == "0.20.0"
    assert (env.dir / "yakdong-rx-setup-0.20.0.exe").is_file()


def test_broken_boot_settings_during_check_is_treated_as_off(env, monkeypatch):
    env.publish()
    calls = {"n": 0}
    real = config.auto_update

    def flaky():
        calls["n"] += 1
        if calls["n"] > 1:
            raise config.BootSettingsError("깨짐")
        return real()

    monkeypatch.setattr(config, "auto_update", flaky)
    assert update.check_once() == "off"


def test_cancel_applying_clears_record_without_counting(env):
    update.save_state({"applying": {"version": "0.20.0", "at": "x"}})
    update.cancel_applying()
    state = update.load_state()
    assert "applying" not in state and state.get("failures", {}) == {}


def test_https_only_redirect_refuses_plain_http():
    handler = update._HttpsOnlyRedirect()
    request = urllib.request.Request("https://github.com/x")
    with pytest.raises(urllib.error.URLError):
        handler.redirect_request(request, None, 302, "Found", {}, "http://example.invalid/file")


def test_fetch_refuses_non_https_url(env):
    with pytest.raises(update.UpdateError) as caught:
        update._fetch("http://github.com/x", 10)
    assert caught.value.code == "net"
    assert env.urls == []


def test_failure_path_check_runs_once_ignoring_interval(env):
    env.publish()
    update.save_state({"last_check": datetime.now(timezone.utc).isoformat()})
    update.check_on_failure()
    assert update.load_state()["pending"]["version"] == "0.20.0"


# ── 상태 파일 ────────────────────────────────────────────────────────────────


def test_broken_state_file_reads_as_empty(env):
    env.dir.mkdir()
    (env.dir / "state.json").write_text("{broken", encoding="utf-8")
    assert update.load_state() == {}


def test_state_file_with_wrong_shape_reads_as_empty(env):
    env.dir.mkdir()
    (env.dir / "state.json").write_text(json.dumps({"failures": {"0.20.0": "two"}}), encoding="utf-8")
    assert update.load_state() == {}


# ── 다음 기동: 적용 판정·성공 판정 ───────────────────────────────────────────


def _downloaded(env) -> None:
    env.publish()
    assert update.check_once() == "ok"


def test_pending_apply_returns_reverified_installer(env):
    _downloaded(env)
    plan = update.pending_apply()
    assert plan is not None
    assert plan.version == "0.20.0"
    assert plan.path == env.dir / "yakdong-rx-setup-0.20.0.exe"


def test_pending_apply_refuses_installer_changed_on_disk(env):
    _downloaded(env)
    (env.dir / "yakdong-rx-setup-0.20.0.exe").write_bytes(b"installer-bytez")
    assert update.pending_apply() is None
    state = update.load_state()
    assert state.get("pending") is None
    assert state["failures"] == {"0.20.0": 1}
    assert not list(env.dir.glob("*.exe"))


def test_pending_apply_does_not_trust_state_version_field(env):
    _downloaded(env)
    state = update.load_state()
    state["pending"]["version"] = "9.9.9"
    update.save_state(state)
    plan = update.pending_apply()
    assert plan is not None and plan.version == "0.20.0"


def test_pending_apply_when_disabled_discards_pending(env):
    _downloaded(env)
    env.boot({"auto_update": False})
    assert update.pending_apply() is None
    assert update.load_state().get("pending") is None
    assert not list(env.dir.glob("*.exe"))


def test_pending_apply_skips_when_not_windows_installer(env, monkeypatch):
    _downloaded(env)
    monkeypatch.setattr(update, "enabled_here", lambda: False)
    assert update.pending_apply() is None


def test_pending_apply_skips_version_not_newer_than_running(env, monkeypatch):
    _downloaded(env)
    monkeypatch.setattr(update, "__version__", "0.20.0")
    assert update.pending_apply() is None


def test_success_is_judged_by_own_version_on_next_start(env, monkeypatch):
    _downloaded(env)
    assert update.mark_applying("0.20.0")
    monkeypatch.setattr(update, "__version__", "0.20.0")
    update.settle_previous()
    state = update.load_state()
    assert "applying" not in state and state.get("pending") is None
    assert state.get("failures", {}) == {}
    assert not list(env.dir.glob("*.exe"))


def test_failed_install_counts_and_second_failure_stops_that_version(env):
    _downloaded(env)
    assert update.mark_applying("0.20.0")
    update.settle_previous()  # 판 번호가 그대로 — 실패 1
    assert update.load_state()["failures"] == {"0.20.0": 1}
    assert update.pending_apply() is not None  # 1회 실패는 다시 해 본다
    assert update.mark_applying("0.20.0")
    update.settle_previous()  # 실패 2
    assert update.load_state()["failures"] == {"0.20.0": 2}
    assert update.pending_apply() is None
    assert not list(env.dir.glob("*.exe"))
    assert update.failed_notice()


def test_spawn_failure_counts_once_and_clears_applying(env):
    _downloaded(env)
    assert update.mark_applying("0.20.0")
    update.record_spawn_failure("0.20.0")
    state = update.load_state()
    assert state["failures"] == {"0.20.0": 1}
    assert "applying" not in state


def test_failed_notice_ignores_versions_already_passed(env):
    update.save_state({"failures": {"0.19.0": 2}})
    assert not update.failed_notice()


def test_installer_args_are_fixed_list_plus_two_app_paths(env):
    args = update.installer_args(r"C:\Programs\yakdong-rx\yakdong-rx.exe")
    assert args[:6] == ["/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-",
                        "/NOCLOSEAPPLICATIONS", "/NORESTARTAPPLICATIONS"]
    assert args[6] == f"/LOG={env.dir / 'install.log'}"
    assert args[7:] == ["/YRXAPPLY=1", r"/YRXEXE=C:\Programs\yakdong-rx\yakdong-rx.exe"]


# ── 갈래·채널 ────────────────────────────────────────────────────────────────


def test_enabled_here_only_on_windows_installer(monkeypatch):
    monkeypatch.setattr(config, "FROZEN", True)
    monkeypatch.setattr(update.sys, "platform", "darwin")
    assert not update.enabled_here()
    monkeypatch.setattr(update.sys, "platform", "win32")
    assert update.enabled_here()
    monkeypatch.setattr(config, "FROZEN", False)
    assert not update.enabled_here()


def test_bundled_channel_is_stable_and_tables_hold_each_channels_keys():
    assert update.read_channel() == "stable"
    # 채널마다 열쇠가 따로다 — 시험 열쇠의 서명이 stable 앱에 통하지 않는다(결정 6-2·8-4).
    assert set(update.TRUSTED_KEYS) == {"stable", "test"}
    assert set(update.TRUSTED_KEYS["stable"]) == {"k1", "k2"}
    assert set(update.TRUSTED_KEYS["test"]) == {"t1"}
    stable = set(update.TRUSTED_KEYS["stable"].values())
    assert not stable & set(update.TRUSTED_KEYS["test"].values())
    for keys in update.TRUSTED_KEYS.values():
        for public in keys.values():
            assert len(base64.b64decode(public, validate=True)) == 32
    assert update.PUBLISH_REPOS == {"stable": "klarjk/yakdong-rx", "test": "klarjk/yakdong-rx-update-test"}


def test_log_lines_carry_no_url_or_path(env, caplog):
    env.publish(served_payload=b"installer-bytez")
    with caplog.at_level("DEBUG", logger="yakdong_rx.update"):
        update.check_once()
    text = "\n".join(record.getMessage() for record in caplog.records)
    assert "https://" not in text and str(env.dir) not in text and REPO not in text


# ── 끊긴 받기 표지·사건 번호(008-N2) ─────────────────────────────────────────

INSTALLER_URL = f"https://github.com/{REPO}/releases/download/v0.20.0/yakdong-rx-setup-0.20.0.exe"
T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)


@pytest.fixture
def notice(monkeypatch):
    """사건 번호는 모듈 전역이라 시험마다 0에서 시작한다."""
    monkeypatch.setattr(update, "_notice_started", 0)
    monkeypatch.setattr(update, "_notice_ready", 0)


def _interrupt_downloads(monkeypatch) -> None:
    """설치기를 받는 도중 프로세스가 끝난 것을 흉내 낸다 — 일부를 쓰고 SystemExit가 check_once 밖으로 샌다."""
    real = update._fetch

    def dying(url, limit, sink=None):
        if sink is not None:
            sink.write(b"partial")
            raise SystemExit
        return real(url, limit, sink)

    monkeypatch.setattr(update, "_fetch", dying)


def _interrupted_once(env, monkeypatch, now=T0, payload=b"installer-bytes") -> None:
    """0.20.0을 받다 끊긴 상태를 만든다. 끝나면 _fetch는 원래대로다."""
    env.publish("0.20.0", payload=payload)
    real = update._fetch
    _interrupt_downloads(monkeypatch)
    with pytest.raises(SystemExit):
        update.check_once(now=now)
    monkeypatch.setattr(update, "_fetch", real)


def _info_lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if "step=check" in r.getMessage()]


def test_download_cut_off_by_process_end_leaves_marker_with_zero_resumes(env, notice, monkeypatch):
    # Arrange·Act
    _interrupted_once(env, monkeypatch)

    # Assert
    state = update.load_state()
    assert state["downloading"] == {"version": "0.20.0", "resumes": 0}
    assert "pending" not in state
    assert not list(env.dir.glob("*.exe"))


def test_marker_inside_20_hours_reruns_check_and_logs_resume(env, notice, monkeypatch, caplog):
    # Arrange
    _interrupted_once(env, monkeypatch)
    caplog.set_level("INFO", logger="yakdong_rx.update")

    # Act
    result = update.check_once(now=T0 + timedelta(hours=1))

    # Assert
    assert result == "ok"
    lines = _info_lines(caplog)
    resume = [line for line in lines if "result=resume" in line]
    assert len(resume) == 1
    assert "target=0.20.0" in resume[0] and "reason=interrupted" in resume[0]
    assert all(r.levelname == "INFO" for r in caplog.records if "result=resume" in r.getMessage())
    state = update.load_state()
    assert state["pending"]["version"] == "0.20.0"
    assert "downloading" not in state


def test_resume_downloads_again_from_scratch_discarding_old_part(env, notice, monkeypatch):
    # Arrange — 지난번 조각이 디스크에 남아 있다
    _interrupted_once(env, monkeypatch)
    env.dir.mkdir(parents=True, exist_ok=True)
    (env.dir / "yakdong-rx-setup-0.20.0.exe.part").write_bytes(b"stale")

    # Act
    result = update.check_once(now=T0 + timedelta(hours=1))

    # Assert
    assert result == "ok"
    assert (env.dir / "yakdong-rx-setup-0.20.0.exe").read_bytes() == b"installer-bytes"
    assert not list(env.dir.glob("*.part"))


def test_marker_with_resumes_below_limit_counts_up_while_downloading(env, notice, monkeypatch):
    # Arrange
    _interrupted_once(env, monkeypatch)
    seen = []
    real = update._fetch

    def spy(url, limit, sink=None):
        if sink is not None:
            seen.append(update.load_state().get("downloading"))
        return real(url, limit, sink)

    monkeypatch.setattr(update, "_fetch", spy)

    # Act
    update.check_once(now=T0 + timedelta(hours=1))

    # Assert
    assert seen == [{"version": "0.20.0", "resumes": 1}]


def test_interval_check_that_starts_download_writes_marker_with_zero_resumes(env, notice, monkeypatch):
    # Arrange
    env.publish("0.20.0")
    seen = []
    real = update._fetch

    def spy(url, limit, sink=None):
        if sink is not None:
            seen.append(update.load_state().get("downloading"))
        return real(url, limit, sink)

    monkeypatch.setattr(update, "_fetch", spy)

    # Act
    update.check_once(now=T0)

    # Assert
    assert seen == [{"version": "0.20.0", "resumes": 0}]


def test_resumes_stop_at_two_then_skip_with_resume_limit(env, notice, monkeypatch, caplog):
    # Arrange — 첫 확인과 앞당김 두 번이 모두 받다가 끊긴다
    env.publish("0.20.0")
    real = update._fetch
    _interrupt_downloads(monkeypatch)
    for hours in (0, 1, 2):
        with pytest.raises(SystemExit):
            update.check_once(now=T0 + timedelta(hours=hours))
    assert update.load_state()["downloading"]["resumes"] == 2
    monkeypatch.setattr(update, "_fetch", lambda *a, **k: pytest.fail("상한 뒤에는 열지 않는다"))
    caplog.set_level("INFO", logger="yakdong_rx.update")

    # Act
    result = update.check_once(now=T0 + timedelta(hours=3))

    # Assert
    assert result == "skip"
    line = _check_line(caplog)
    assert "result=skip" in line and "reason=resume_limit" in line and "target=-" in line


def test_skip_inside_20_hours_without_marker_logs_interval_info_line(env, notice, caplog):
    # Arrange
    env.publish("0.20.0")
    update.check_once(now=T0)
    env.urls.clear()
    caplog.set_level("INFO", logger="yakdong_rx.update")

    # Act
    result = update.check_once(now=T0 + timedelta(hours=5))

    # Assert
    assert result == "skip"
    line = _check_line(caplog)
    assert "result=skip" in line and "reason=interval" in line and "target=-" in line
    assert [r.levelname for r in caplog.records if "result=skip" in r.getMessage()] == ["INFO"]
    assert env.urls == []


@pytest.mark.parametrize("installed", ["0.20.0", "0.19.5"])
def test_marker_not_above_running_version_is_cleared_and_check_is_skipped(
    env, notice, monkeypatch, caplog, installed
):
    # Arrange — 끊긴 사이 손으로 같은 판 이상을 깔았다
    _interrupted_once(env, monkeypatch)
    monkeypatch.setattr(update, "__version__", installed if installed == "0.20.0" else "0.20.0")
    if installed == "0.19.5":
        state = update.load_state()
        state["downloading"] = {"version": "0.19.5", "resumes": 0}
        update.save_state(state)
    env.urls.clear()
    caplog.set_level("INFO", logger="yakdong_rx.update")

    # Act
    result = update.check_once(now=T0 + timedelta(hours=1))

    # Assert
    assert result == "skip"
    assert "reason=interval" in _check_line(caplog)
    assert "downloading" not in update.load_state()
    assert env.urls == []


def _net_error(env, monkeypatch):
    def fake_open(self, request, *args, **kwargs):
        url = request.full_url
        if "/download/v" in url:
            raise urllib.error.URLError("끊김")
        return _Response(env.files[url])

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", fake_open)


def _hash_mismatch(env, monkeypatch):
    env.files[INSTALLER_URL] = b"X" * len(env.files[INSTALLER_URL])


def _no_update(env, monkeypatch):
    env.publish("0.19.1")


def _sig_mismatch(env, monkeypatch):
    env.files[SIG_URL] = _sign(Ed25519PrivateKey.generate(), env.files[INFO_URL])


def _turned_off_mid_download(env, monkeypatch):
    real_read = _Response.read

    def read(self, size=-1):
        chunk = real_read(self, size)
        if size == update.CHUNK_BYTES and len(chunk) == update.CHUNK_BYTES:
            env.boot({"auto_update": False})
        return chunk

    monkeypatch.setattr(_Response, "read", read)


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [
        (_net_error, "net"),
        (_hash_mismatch, "hash"),
        (_no_update, "no_update"),
        (_sig_mismatch, "sig"),
        (_turned_off_mid_download, "off"),
    ],
)
def test_marker_is_cleared_when_resumed_check_ends_with_a_result_code(
    env, notice, monkeypatch, scenario, expected
):
    # Arrange — 큰 설치기라 받는 도중 끔 갈래도 닿는다
    payload = b"x" * (update.CHUNK_BYTES * 2)
    _interrupted_once(env, monkeypatch, payload=payload)
    assert update.load_state()["downloading"]["version"] == "0.20.0"
    scenario(env, monkeypatch)

    # Act
    result = update.check_once(now=T0 + timedelta(hours=1))

    # Assert
    assert result == expected
    assert "downloading" not in update.load_state()


def test_off_at_entry_leaves_marker_untouched_and_opens_nothing(env, notice, monkeypatch):
    # Arrange
    _interrupted_once(env, monkeypatch)
    before = update.load_state()
    env.boot({"auto_update": False})
    monkeypatch.setattr(update, "_fetch", lambda *a, **k: pytest.fail("끔이면 열지 않는다"))

    # Act
    inside = update.check_once(now=T0 + timedelta(hours=1))
    forced = update.check_once(force=True)

    # Assert
    assert inside == "off" and forced == "off"
    assert update.load_state() == before
    assert before["downloading"] == {"version": "0.20.0", "resumes": 0}


def test_marker_with_bad_shape_reads_as_empty_state(env):
    # Arrange
    env.dir.mkdir(parents=True)
    (env.dir / "state.json").write_text(
        json.dumps({"downloading": {"version": "0.20.0", "resumes": -1}}), encoding="utf-8"
    )

    # Act·Assert
    assert update.load_state() == {}


def test_started_rises_when_part_opens_and_ready_after_pending_is_written(env, notice, monkeypatch):
    # Arrange
    env.publish("0.20.0")
    seen = []
    real = update._fetch

    def spy(url, limit, sink=None):
        if sink is not None:
            seen.append((update._notice_started, update._notice_ready))
        return real(url, limit, sink)

    monkeypatch.setattr(update, "_fetch", spy)

    # Act
    result = update.check_once(now=T0)

    # Assert
    assert result == "ok"
    assert seen == [(1, 0)]  # .part를 연 직후, 대기를 적기 전
    assert (update._notice_started, update._notice_ready) == (1, 1)
    assert update.load_state()["pending"]["version"] == "0.20.0"


def test_ready_stays_when_pending_shortcut_skips_download(env, notice):
    # Arrange
    env.publish("0.20.0")
    update.check_once(now=T0)
    started, ready = update._notice_started, update._notice_ready

    # Act
    result = update.check_once(force=True)

    # Assert
    assert result == "ok"
    assert (update._notice_started, update._notice_ready) == (started, ready) == (1, 1)


def test_ready_stays_when_download_fails(env, notice):
    # Arrange
    env.publish("0.20.0", served_payload=b"broken")

    # Act
    result = update.check_once(now=T0)

    # Assert
    assert result == "size"
    assert update._notice_started == 1
    assert update._notice_ready == 0


def test_notice_status_reports_counters_when_active(env, notice, monkeypatch):
    # Arrange
    monkeypatch.setattr(update, "_notice_started", 3)
    monkeypatch.setattr(update, "_notice_ready", 2)

    # Act
    status = update.notice_status()

    # Assert
    assert status == {"active": True, "started": 3, "ready": 2}


def test_notice_status_is_false_zero_zero_when_off_or_not_windows_installer(env, notice, monkeypatch):
    # Arrange
    monkeypatch.setattr(update, "_notice_started", 3)
    monkeypatch.setattr(update, "_notice_ready", 2)
    expected = {"active": False, "started": 0, "ready": 0}

    # Act·Assert — 끔
    env.boot({"auto_update": False})
    assert update.notice_status() == expected
    # 맥·개발 실행
    env.boot({"auto_update": True})
    monkeypatch.setattr(update, "enabled_here", lambda: False)
    assert update.notice_status() == expected


def test_notice_status_is_false_zero_zero_when_boot_settings_are_broken(env, notice, monkeypatch):
    # Arrange
    monkeypatch.setattr(update, "_notice_started", 1)

    def broken():
        raise config.BootSettingsError("깨짐")

    monkeypatch.setattr(config, "auto_update", broken)

    # Act·Assert
    assert update.notice_status() == {"active": False, "started": 0, "ready": 0}


# ── 끊김 표지 보강(리뷰 지적) ────────────────────────────────────────────────


def _write_marker(resumes: int, version: str = "0.20.0") -> None:
    update.save_state({"last_check": T0.isoformat(), "downloading": {"version": version, "resumes": resumes}})


def _resumes_seen_while_downloading(monkeypatch) -> list:
    seen = []
    real = update._fetch

    def spy(url, limit, sink=None):
        if sink is not None:
            seen.append(update.load_state().get("downloading"))
        return real(url, limit, sink)

    monkeypatch.setattr(update, "_fetch", spy)
    return seen


def test_interval_check_after_20_hours_resets_resumes_to_zero_despite_marker(env, notice, monkeypatch):
    # Arrange
    env.publish("0.20.0")
    _write_marker(1)
    seen = _resumes_seen_while_downloading(monkeypatch)

    # Act
    result = update.check_once(now=T0 + timedelta(hours=21))

    # Assert
    assert result == "ok"
    assert seen == [{"version": "0.20.0", "resumes": 0}]


def test_forced_check_resets_resumes_to_zero_despite_marker(env, notice, monkeypatch):
    # Arrange — 20시간 안이지만 기동 실패 경로는 간격을 무시한다
    env.publish("0.20.0")
    _write_marker(1)
    seen = _resumes_seen_while_downloading(monkeypatch)

    # Act
    result = update.check_once(force=True, now=T0 + timedelta(hours=1))

    # Assert
    assert result == "ok"
    assert seen == [{"version": "0.20.0", "resumes": 0}]


def test_marker_survives_resume_limit_skip_and_next_interval_check_restarts_count(env, notice, monkeypatch):
    # Arrange
    env.publish("0.20.0")
    _write_marker(update.MAX_RESUMES)
    skipped = update.check_once(now=T0 + timedelta(hours=3))
    marker_after_skip = update.load_state().get("downloading")
    seen = _resumes_seen_while_downloading(monkeypatch)

    # Act
    result = update.check_once(now=T0 + timedelta(hours=21))

    # Assert
    assert skipped == "skip"
    assert marker_after_skip == {"version": "0.20.0", "resumes": update.MAX_RESUMES}
    assert result == "ok"
    assert seen == [{"version": "0.20.0", "resumes": 0}]


def test_marker_is_cleared_when_resumed_check_ends_with_disk_error(env, notice, monkeypatch):
    # Arrange
    env.publish("0.20.0")
    _write_marker(0)

    def disk_full(url, limit, sink=None):
        raise OSError("디스크 오류")

    monkeypatch.setattr(update, "_fetch", disk_full)

    # Act
    result = update.check_once(now=T0 + timedelta(hours=1))

    # Assert
    assert result == "disk"
    assert "downloading" not in update.load_state()


def test_marker_stays_when_boot_settings_break_mid_check(env, notice, monkeypatch):
    # Arrange
    env.publish("0.20.0")
    _write_marker(0)
    real = config.auto_update
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] > 1:
            raise config.BootSettingsError("깨짐")
        return real()

    monkeypatch.setattr(config, "auto_update", flaky)

    # Act
    result = update.check_once(now=T0 + timedelta(hours=1))

    # Assert
    assert result == "off"
    assert update.load_state()["downloading"] == {"version": "0.20.0", "resumes": 0}


def test_resumed_check_downloads_higher_version_published_after_marker(env, notice, monkeypatch):
    # Arrange — 표지는 0.20.0, 게시된 것은 0.21.0
    env.publish("0.21.0")
    _write_marker(0, "0.20.0")

    # Act
    result = update.check_once(now=T0 + timedelta(hours=1))

    # Assert
    assert result == "ok"
    state = update.load_state()
    assert state["pending"]["version"] == "0.21.0"
    assert "downloading" not in state
    assert (env.dir / "yakdong-rx-setup-0.21.0.exe").is_file()
