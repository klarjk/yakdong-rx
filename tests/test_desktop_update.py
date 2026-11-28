"""업데이트 적용의 기동 쪽(ADR-006 3-1·3-6) — 뮤텍스·설치기는 가짜로 바꿔 끼운다. 실제 창·프로세스는 없다."""
from __future__ import annotations

import functools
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


# ── 진행 중이면 곧바로 끝냄(ADR-006 3-6, 개정 회차 1) ─────────────────────────────


TRUE_RAISE = desktop._raise_installer_window


def _stub_windows(monkeypatch, *, claims, in_progress):
    """윈도우 갈래를 가짜로 바꾼다. 잡기 횟수·놓은 핸들·창 올리기 횟수·잠든 시간을 기록한다.

    ``in_progress``는 함수이거나, 판정 결과를 차례로 내는 목록이다.
    """
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    rec: dict = {"claims": 0, "released": [], "raised": 0}
    attempts = iter(claims)

    def claim():
        rec["claims"] += 1
        return next(attempts)

    if callable(in_progress):
        progress = in_progress
    else:
        states = iter(in_progress)
        progress = lambda: next(states)  # noqa: E731
    monkeypatch.setattr(desktop, "_win_try_claim_mutex", claim)
    monkeypatch.setattr(desktop, "_win_focus_first_window", lambda: False)
    monkeypatch.setattr(desktop, "_update_in_progress", progress)
    monkeypatch.setattr(desktop, "_release_single_instance", rec["released"].append)
    monkeypatch.setattr(desktop, "_raise_installer_window",
                        lambda: rec.__setitem__("raised", rec["raised"] + 1))
    monkeypatch.setattr(desktop, "_show_startup_error", lambda *a: pytest.fail("상자를 띄웠다"))
    fake = FakeClock()
    for name in ("_wait_until", "wait_for_first_instance"):
        monkeypatch.setattr(desktop, name, functools.partial(getattr(desktop, name), clock=fake.clock, sleep=fake.sleep))
    rec["fake"] = fake
    return rec


def test_claim_ends_at_once_without_trying_mutex_when_update_in_progress(monkeypatch):
    # (가) 잡기 전에 진행 중 — 한 번도 잡지 않고, 기다리지 않고, 설치기 창을 한 번 올리고 끝난다
    rec = _stub_windows(monkeypatch, claims=[], in_progress=lambda: True)
    assert desktop._claim_single_instance() == (False, None)
    assert rec["claims"] == 0 and rec["raised"] == 1 and rec["fake"].sleeps == []


def test_claim_ends_in_second_run_loop_when_update_starts_meanwhile(monkeypatch):
    # (나) 둘째 실행이 40초 고리를 돌다 진행 중이 되면 그 반복 첫머리(창 찾기 전)에서 끝난다.
    # 판정 순서: (가) 거짓 → 고리 1회차 첫머리 거짓 → 1회차 잡기 전 거짓 → 2회차 첫머리 참
    rec = _stub_windows(monkeypatch, claims=[None, None], in_progress=[False, False, False, True])
    assert desktop._claim_single_instance() == (False, None)
    assert rec["claims"] == 2 and rec["raised"] == 1
    assert rec["fake"].sleeps == [desktop.SECOND_INSTANCE_POLL_SECONDS]  # 40초를 다 기다리지 않았다


def test_claim_releases_and_ends_when_update_appears_right_after_claim(monkeypatch):
    # (다) 잡은 직후 진행 중 — 놓고 끝난다. 다시 잡지 않는다
    rec = _stub_windows(monkeypatch, claims=["APP"], in_progress=[False, True])
    assert desktop._claim_single_instance() == (False, None)
    assert rec["released"] == ["APP"] and rec["claims"] == 1 and rec["raised"] == 1


def test_claim_takes_mutex_normally_when_no_update(monkeypatch):
    rec = _stub_windows(monkeypatch, claims=["APP"], in_progress=lambda: False)
    assert desktop._claim_single_instance() == (True, "APP")
    assert rec["raised"] == 0 and rec["released"] == []


def test_from_setup_run_waits_until_update_ends_then_claims(monkeypatch):
    # 표지 실행은 진행 중이어도 끝나지 않는다 — 풀릴 때까지 0.5초마다 보고 잡는다
    rec = _stub_windows(monkeypatch, claims=["APP"], in_progress=[True, True, False])
    assert desktop._claim_single_instance(after_update=True) == (True, "APP")
    assert rec["fake"].sleeps == [0.5, 0.5] and rec["raised"] == 0


def test_from_setup_run_goes_to_normal_claim_after_30_seconds(monkeypatch):
    # 30초가 지나도 안 풀리면 평소 판정으로 간다 — (가)·(다)의 끝내기 없이 잡는다
    rec = _stub_windows(monkeypatch, claims=["APP"], in_progress=lambda: True)
    assert desktop._claim_single_instance(after_update=True) == (True, "APP")
    assert desktop.FROM_SETUP_WAIT_SECONDS <= rec["fake"].now < desktop.FROM_SETUP_WAIT_SECONDS + 1
    assert rec["released"] == [] and rec["raised"] == 0


def test_mac_ignores_update_in_progress_and_does_not_raise_installer(monkeypatch):
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    monkeypatch.setattr(desktop, "_posix_try_claim_lock", lambda: "LOCK")
    monkeypatch.setattr(desktop, "_update_in_progress", lambda: pytest.fail("맥에서 진행 중 판정"))
    monkeypatch.setattr(desktop, "_raise_installer_window", lambda: pytest.fail("맥에서 창 올리기"))
    assert desktop._claim_single_instance(after_update=True) == (True, "LOCK")


def test_claim_still_ends_quietly_when_installer_window_lookup_fails(monkeypatch):
    # 창 올리기를 바꿔 끼우지 않은 채, 창 찾기만 실패해도 (가) 갈래가 기다리지 않고 끝난다
    rec = _stub_windows(monkeypatch, claims=[], in_progress=lambda: True)

    def broken():
        raise OSError("user32")

    monkeypatch.setattr(desktop, "_raise_installer_window", TRUE_RAISE)
    monkeypatch.setattr(desktop, "_win_find_installer_window", broken)
    assert desktop._claim_single_instance() == (False, None)
    assert rec["claims"] == 0 and rec["fake"].sleeps == []


def test_raise_installer_window_brings_found_window_forward_once(monkeypatch):
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    brought: list[int] = []
    monkeypatch.setattr(desktop, "_win_find_installer_window", lambda: 77)
    monkeypatch.setattr(desktop, "_win_bring_forward", brought.append)
    desktop._raise_installer_window()
    assert brought == [77]


@pytest.mark.parametrize("finder", [lambda: None, "raise"])
def test_raise_installer_window_is_quiet_when_no_window_or_failure(monkeypatch, finder):
    monkeypatch.setattr(desktop.sys, "platform", "win32")

    def broken():
        raise OSError("user32")

    monkeypatch.setattr(desktop, "_win_find_installer_window", broken if finder == "raise" else finder)
    monkeypatch.setattr(desktop, "_win_bring_forward", lambda h: pytest.fail("창이 없는데 올렸다"))
    desktop._raise_installer_window()  # 예외 없이 곧바로 돌아온다


def test_raise_installer_window_does_nothing_on_mac(monkeypatch):
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    monkeypatch.setattr(desktop, "_win_find_installer_window", lambda: pytest.fail("맥에서 창 찾기"))
    desktop._raise_installer_window()


# ── 설치기에 넘기기 ──────────────────────────────────────────────────────────


@pytest.fixture
def apply_env(monkeypatch, tmp_path):
    # 맥에서도 윈도우 분기로 돈다 — 윈도우 러너에서만 드러나던 실패를 맥 pytest가 잡게 한다(006-N20)
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    # 맨 앞 진행 중 판정(006-N18)은 기본으로 "진행 중 아님" — 뒤의 설치기 뮤텍스 바꿔 끼우기가 이 판정에 새지 않게 한다
    monkeypatch.setattr(desktop, "_update_in_progress", lambda: False)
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


def test_apply_skips_settle_and_apply_while_update_in_progress(apply_env, monkeypatch):
    # 옛 설치기가 살아 있으면 성공·적용 판정을 부르지 않고 넘김 뮤텍스도 만들지 않는다(3-6 다섯째 항)
    monkeypatch.setattr(desktop, "_update_in_progress", lambda: True)
    monkeypatch.setattr(desktop, "_win_create_mutex", lambda name: pytest.fail("뮤텍스를 만들었다"))
    assert desktop._apply_pending_update("APP") == ("continue", "APP")
    assert apply_env["calls"] == [] and apply_env["failures"] == []


def test_apply_waits_up_to_35_seconds_for_installer_mutex(apply_env, monkeypatch):
    seen: list[float] = []

    def fake_wait(condition, timeout, poll, **kw):
        seen.append(timeout)
        return True

    monkeypatch.setattr(desktop, "_wait_until", fake_wait)
    assert desktop._apply_pending_update("APP") == ("handed_off", None)
    assert seen == [desktop.INSTALLER_APPEAR_TIMEOUT_SECONDS]


def test_installer_mutex_wait_outlasts_installer_app_mutex_wait():
    # 설치기의 앱 뮤텍스 대기 30초 + 시작 지연 여유 5초(ADR-006 3-1의 7단계·3-7)
    assert desktop.INSTALLER_APPEAR_TIMEOUT_SECONDS == 35.0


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
    monkeypatch.setattr(desktop, "_claim_single_instance",
                        lambda after_update=False: rec.setdefault("after_update", []).append(after_update)
                        or (True, "APP"))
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


@pytest.mark.parametrize(("platform", "argv", "expected"), [
    ("win32", ["yakdong-rx.exe", "--from-setup"], True),
    ("win32", ["yakdong-rx.exe"], False),
    ("win32", ["yakdong-rx.exe", "--from-setupx"], False),
    ("win32", ["yakdong-rx.exe", "-from-setup"], False),
    ("darwin", ["yakdong-rx", "--from-setup"], False),
])
def test_main_reads_from_setup_marker_only_on_windows(main_env, monkeypatch, platform, argv, expected):
    monkeypatch.setattr(desktop.sys, "platform", platform)
    monkeypatch.setattr(desktop.sys, "argv", argv)
    monkeypatch.setattr(desktop, "_apply_pending_update", lambda handle: ("handed_off", None))
    assert desktop.main() == 0
    assert main_env["after_update"] == [expected]


def test_installer_script_uses_same_unchanging_names_as_app():
    # 설치기와 앱이 같은 글자를 봐야 서로 막는다 — 표지·뮤텍스 이름은 판이 바뀌어도 바꾸지 않는다(ADR-006 3-6)
    iss = (Path(__file__).resolve().parents[1] / "packaging" / "yakdong-rx.iss").read_text(encoding="utf-8-sig")
    assert f"AppMutex={desktop.MUTEX_NAME}" in iss
    assert f"SetupMutex={desktop.SETUP_MUTEX_NAME}" in iss
    assert f"FromSetupArg = '{desktop.FROM_SETUP_ARG}';" in iss
    assert f'Parameters: "{desktop.FROM_SETUP_ARG}"' in iss
    assert "Exec(Exe, FromSetupArg," in iss
    assert f"AppName={desktop.INSTALLER_WINDOW_TITLE_PART}" in iss  # 설치기 창 찾기의 제목 조건


def test_installer_names_shortcuts_yakdong_and_removes_old_name_shortcuts():
    # 앱 이름을 「약동」으로 바꾼 뒤에도 덮어 깔면 옛 이름 바로가기가 남지 않아야 한다
    iss = (Path(__file__).resolve().parents[1] / "packaging" / "yakdong-rx.iss").read_text(encoding="utf-8-sig")
    assert "\nAppName=약동\n" in iss.replace("\r\n", "\n")
    assert 'Name: "{userprograms}\\약동"; Filename' in iss
    assert 'Name: "{userdesktop}\\약동"; Filename' in iss
    assert "DeleteFile(ExpandConstant('{userprograms}\\약동 처방전.lnk'));" in iss
    assert "DeleteFile(ExpandConstant('{userdesktop}\\약동 처방전.lnk'));" in iss
    post = iss.index("if CurStep <> ssPostInstall then")
    assert post < iss.index("RemoveOldShortcuts();", post) < iss.index("if WebView2Installed() then", post)


def test_installer_script_passes_windows_build_forbidden_words_check():
    # 윈도우 빌드의 「지우기 절·자료 폴더 상수 금지」 검사와 같은 규칙 — 주석 줄(; //)만 빼고 글자로 찾으므로
    # 중괄호 주석 안에 금지 낱말을 적어도 빌드가 멎는다. 푸시 전에 여기서 잡는다.
    banned = ("[uninstalldelete]", "[installdelete]", "[dirs]", "{localappdata}", "{userappdata}")
    iss = (Path(__file__).resolve().parents[1] / "packaging" / "yakdong-rx.iss").read_text(encoding="utf-8-sig")
    bad = []
    for number, line in enumerate(iss.splitlines(), 1):
        text = line.strip().lower()
        if text.startswith(";") or text.startswith("//"):
            continue
        bad += [f"{number}: {word}" for word in banned if word in text]
    assert bad == []
