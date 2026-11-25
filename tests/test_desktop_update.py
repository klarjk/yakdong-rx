"""업데이트 적용의 기동 쪽(ADR-006 3-1·3-6) — 뮤텍스·설치기는 가짜로 바꿔 끼운다. 실제 창·프로세스는 없다."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from yakdong_rx import desktop, opener, update


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


# ── 진행 중 대기 ─────────────────────────────────────────────────────────────


def test_busy_wait_returns_at_once_when_no_update_runs():
    fake = FakeClock()
    busy = desktop.UpdateBusyWait(lambda: False, clock=fake.clock, sleep=fake.sleep)
    busy.wait()
    assert fake.sleeps == [] and busy.paused == 0 and not busy.expired


def test_busy_wait_waits_until_installer_ends_and_counts_paused_time():
    fake = FakeClock()
    states = iter([True, True, False])
    busy = desktop.UpdateBusyWait(lambda: next(states), poll=0.5, clock=fake.clock, sleep=fake.sleep)
    busy.wait()
    assert fake.sleeps == [0.5, 0.5]
    assert busy.paused == 1.0 and not busy.expired


def test_busy_wait_gives_up_after_shared_budget():
    fake = FakeClock()
    busy = desktop.UpdateBusyWait(lambda: True, timeout=2, poll=0.5, clock=fake.clock, sleep=fake.sleep)
    busy.wait()
    assert busy.expired
    slept = len(fake.sleeps)
    busy.wait()  # 예산을 다 썼으면 더 기다리지 않는다
    assert len(fake.sleeps) == slept


def _stub_windows(monkeypatch, *, claims, in_progress):
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    attempts = iter(claims)
    released: list[object] = []
    monkeypatch.setattr(desktop, "_win_try_claim_mutex", lambda: next(attempts))
    monkeypatch.setattr(desktop, "_win_focus_first_window", lambda: False)
    monkeypatch.setattr(desktop, "_update_in_progress", lambda: next(in_progress))
    monkeypatch.setattr(desktop, "_release_single_instance", released.append)
    monkeypatch.setattr(desktop, "_show_startup_error", lambda *a: pytest.fail("상자를 띄웠다"))
    monkeypatch.setattr(desktop.time, "sleep", lambda s: None)
    return released


def test_claim_waits_for_running_update_before_taking_app_mutex(monkeypatch):
    # 진행 중 → 진행 중 → 끝남, 그 뒤 잡고, 잡은 직후 재확인도 끝남
    released = _stub_windows(monkeypatch, claims=["APP"], in_progress=iter([True, True, False, False]))
    assert desktop._claim_single_instance() == (True, "APP")
    assert released == []


def test_claim_releases_and_retries_when_update_started_right_after_claim(monkeypatch):
    # 잡기 전엔 없었는데 잡은 직후 보니 진행 중 — 놓고 기다렸다가 다시 잡는다
    progress = iter([False, True, True, False, False])
    released = _stub_windows(monkeypatch, claims=["APP1", "APP2"], in_progress=progress)
    assert desktop._claim_single_instance() == (True, "APP2")
    assert released == ["APP1"]


# ── 설치기에 넘기기 ──────────────────────────────────────────────────────────


@pytest.fixture
def apply_env(monkeypatch, tmp_path):
    rec: dict = {"calls": [], "failures": [], "closed": [], "released": []}
    plan = update.Plan(version="0.20.0", path=tmp_path / "yakdong-rx-setup-0.20.0.exe")
    monkeypatch.setattr(update, "settle_previous", lambda: rec["calls"].append("settle"))
    monkeypatch.setattr(update, "pending_apply", lambda: rec["calls"].append("pending") or plan)
    monkeypatch.setattr(update, "mark_applying", lambda v: rec["calls"].append(("mark", v)) or True)
    monkeypatch.setattr(update, "record_spawn_failure", lambda v, reason="-": rec["failures"].append(v))
    monkeypatch.setattr(desktop, "_win_create_mutex", lambda name: rec["calls"].append(("create", name)) or "HANDOFF")
    monkeypatch.setattr(desktop, "_win_close_handle", rec["closed"].append)
    monkeypatch.setattr(desktop, "_release_single_instance",
                        lambda h: rec["calls"].append(("release", h)))
    monkeypatch.setattr(desktop, "_win_try_claim_mutex", lambda: "APP2")
    monkeypatch.setattr(desktop, "_show_startup_error", lambda *a: pytest.fail("상자를 띄웠다"))
    monkeypatch.setattr(desktop.time, "sleep", lambda s: None)
    monkeypatch.setattr(desktop, "INSTALLER_APPEAR_TIMEOUT_SECONDS", 0.0)

    def start(path, args):
        rec["calls"].append(("start", path, list(args)))

    monkeypatch.setattr(opener, "start_installer", start)
    rec["plan"] = plan
    return rec


def test_apply_hands_off_in_order_handoff_then_release_then_start(apply_env, monkeypatch):
    monkeypatch.setattr(desktop, "_win_mutex_exists", lambda name: name == desktop.SETUP_MUTEX_NAME)
    assert desktop._apply_pending_update("APP") == ("handed_off", None)
    calls = apply_env["calls"]
    assert calls[:3] == ["settle", "pending", ("mark", "0.20.0")]
    assert calls[3] == ("create", desktop.HANDOFF_MUTEX_NAME)
    assert calls[4] == ("release", "APP")
    assert calls[5][0] == "start" and calls[5][1] == apply_env["plan"].path
    assert "/YRXAPPLY=1" in calls[5][2] and f"/YRXEXE={sys.executable}" in calls[5][2]
    assert apply_env["failures"] == []
    assert apply_env["closed"] == []  # 넘김 뮤텍스는 프로세스가 끝날 때까지 쥔다


def test_apply_without_setup_mutex_counts_failure_and_reclaims_once(apply_env, monkeypatch):
    monkeypatch.setattr(desktop, "_win_mutex_exists", lambda name: False)
    assert desktop._apply_pending_update("APP") == ("continue", "APP2")
    assert apply_env["failures"] == ["0.20.0"]
    assert apply_env["closed"] == ["HANDOFF"]


def test_apply_spawn_error_counts_failure_and_continues(apply_env, monkeypatch):
    def broken(path, args):
        raise OSError("못 띄움")

    monkeypatch.setattr(opener, "start_installer", broken)
    monkeypatch.setattr(desktop, "_win_mutex_exists", lambda name: pytest.fail("띄우지 못했는데 기다렸다"))
    assert desktop._apply_pending_update("APP") == ("continue", "APP2")
    assert apply_env["failures"] == ["0.20.0"]


def test_apply_ends_quietly_when_other_run_took_app_meanwhile(apply_env, monkeypatch):
    monkeypatch.setattr(desktop, "_win_mutex_exists", lambda name: False)
    monkeypatch.setattr(desktop, "_win_try_claim_mutex", lambda: None)
    assert desktop._apply_pending_update("APP") == ("exit", None)


def test_apply_does_nothing_without_pending(apply_env, monkeypatch):
    monkeypatch.setattr(update, "pending_apply", lambda: None)
    monkeypatch.setattr(desktop, "_win_create_mutex", lambda name: pytest.fail("뮤텍스를 만들었다"))
    assert desktop._apply_pending_update("APP") == ("continue", "APP")


def test_apply_does_not_start_when_applying_record_cannot_be_written(apply_env, monkeypatch):
    monkeypatch.setattr(update, "mark_applying", lambda v: False)
    monkeypatch.setattr(opener, "start_installer", lambda *a: pytest.fail("기록 없이 깔았다"))
    assert desktop._apply_pending_update("APP") == ("continue", "APP")


def test_apply_judgement_error_is_logged_and_start_continues(apply_env, monkeypatch, caplog):
    def broken():
        raise RuntimeError("상태 파일 망가짐")

    monkeypatch.setattr(update, "pending_apply", broken)
    with caplog.at_level("WARNING", logger="yakdong_rx.desktop"):
        assert desktop._apply_pending_update("APP") == ("continue", "APP")
    assert "업데이트 판정 실패 (step=apply reason=RuntimeError)" in caplog.text
    assert "상태 파일 망가짐" not in caplog.text


def test_apply_when_handoff_mutex_already_exists_does_not_count_failure(apply_env, monkeypatch):
    cancelled: list[bool] = []
    monkeypatch.setattr(desktop, "_win_create_mutex", lambda name: None)
    monkeypatch.setattr(update, "cancel_applying", lambda: cancelled.append(True))
    monkeypatch.setattr(opener, "start_installer", lambda *a: pytest.fail("넘김 준비 없이 깔았다"))
    assert desktop._apply_pending_update("APP") == ("continue", "APP")
    assert apply_env["failures"] == [] and cancelled == [True]


def test_update_in_progress_check_failure_counts_as_not_in_progress(monkeypatch):
    def broken(name):
        raise OSError("ctypes")

    monkeypatch.setattr(desktop.sys, "platform", "win32")
    monkeypatch.setattr(desktop, "_win_mutex_exists", broken)
    assert desktop._update_in_progress() is False


def test_mac_installer_build_never_applies_even_with_pending(monkeypatch, tmp_path, boot_settings):
    # 제작자 맥 앱은 묶음(FROZEN)이지만 맥이다 — 대기가 있어도 깔지 않는다(ADR-006 14-1).
    monkeypatch.setattr(update.config, "FROZEN", True)
    monkeypatch.setattr(update.sys, "platform", "darwin")
    monkeypatch.setattr(update.config, "UPDATE_DIR", tmp_path / "update")
    update.save_state({"pending": {"version": "9.0.0", "file": "yakdong-rx-setup-9.0.0.exe", "info": "", "sig": ""}})
    monkeypatch.setattr(desktop, "_win_create_mutex", lambda name: pytest.fail("맥에서 윈도우 호출"))
    assert update.pending_apply() is None
    assert desktop._apply_pending_update("LOCK") == ("continue", "LOCK")


# ── main 연결부 ──────────────────────────────────────────────────────────────


@pytest.fixture
def main_env(monkeypatch):
    from yakdong_rx import app, logsetup

    rec: dict = {"checked_after_failure": 0}
    monkeypatch.setattr(desktop, "_claim_single_instance", lambda: (True, "APP"))
    monkeypatch.setattr(logsetup, "configure", lambda log_dir: None)
    monkeypatch.setattr(desktop, "_show_startup_error", lambda *a: rec.setdefault("shown", []).append(a))
    monkeypatch.setattr(desktop, "_check_update_after_failure",
                        lambda: rec.__setitem__("checked_after_failure", rec["checked_after_failure"] + 1))
    rec["app"] = app
    return rec


@pytest.mark.parametrize("outcome", ["handed_off", "exit"])
def test_main_ends_with_zero_before_server_when_update_takes_over(main_env, monkeypatch, outcome):
    monkeypatch.setattr(desktop, "_apply_pending_update", lambda handle: (outcome, None))
    monkeypatch.setattr(main_env["app"], "create_app", lambda **kw: pytest.fail("넘긴 뒤 서버를 열었다"))
    assert desktop.main() == 0
    assert "shown" not in main_env


def test_main_checks_for_update_once_after_startup_failure_box(main_env, monkeypatch):
    seen: list[object] = []

    def apply(handle):
        seen.append(handle)
        return "continue", "APP2"

    def broken(**kw):
        raise RuntimeError("기동 실패")

    monkeypatch.setattr(desktop, "_apply_pending_update", apply)
    monkeypatch.setattr(main_env["app"], "create_app", broken)
    assert desktop.main() == desktop.shown_failure_exit_code()
    assert seen == ["APP"]
    assert len(main_env["shown"]) == 1 and main_env["checked_after_failure"] == 1


# ── 설치기 실행(opener) ──────────────────────────────────────────────────────


def test_start_installer_on_windows_spawns_process_without_shell(monkeypatch, tmp_path: Path):
    calls: list[tuple] = []
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kw: calls.append((args, kw)))
    target = tmp_path / "yakdong-rx-setup-0.20.0.exe"
    opener.start_installer(target, ["/SILENT", "/YRXAPPLY=1"])
    (args, kw), = calls
    assert args == [str(target), "/SILENT", "/YRXAPPLY=1"]
    assert kw["shell"] is False and kw["close_fds"] is True
    assert kw["creationflags"] == 0x00000008 | 0x00000200


def test_start_installer_is_not_available_on_mac(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("맥에서 프로세스를 띄웠다"))
    with pytest.raises(NotImplementedError):
        opener.start_installer(tmp_path / "x.exe", [])


def test_only_opener_imports_subprocess():
    src = Path(desktop.__file__).resolve().parent
    offenders = [
        path.name for path in src.glob("*.py")
        if path.name != "opener.py" and "import subprocess" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []
