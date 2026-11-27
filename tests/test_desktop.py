"""설치본 실행기의 순수 함수 — 창·윈도우 호출 없이 판정 로직만 확인한다."""
from __future__ import annotations

import ctypes
import os
import signal
import socket
import sys
import threading
import types

import pytest

from yakdong_rx import config, db, desktop

ORIGIN = "http://127.0.0.1:8600"


# ── is_own_origin ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8600",
        "http://127.0.0.1:8600/",
        "http://127.0.0.1:8600/rx/0001?tab=2#top",
    ],
)
def test_own_origin_accepts_same_origin_with_path_and_query(url: str):
    assert desktop.is_own_origin(url, ORIGIN) is True


@pytest.mark.parametrize(
    "url",
    [
        None,
        "",
        "http://127.0.0.1:8601/",  # 다른 포트
        "https://127.0.0.1:8600/",  # 다른 스킴
        "http://localhost:8600/",  # 같은 기계여도 글자가 다르면 남이다
        "http://127.0.0.1:8600@evil.example/",  # 출처 흉내(userinfo)
        "http://127.0.0.1:8600.evil.example/",
        "about:blank",
    ],
)
def test_own_origin_rejects_missing_or_lookalike_urls(url: str | None):
    assert desktop.is_own_origin(url, ORIGIN) is False


# ── make_bridge ──────────────────────────────────────────────────────────────


def test_bridge_gives_token_when_window_is_on_own_origin():
    # Arrange
    bridge = desktop.make_bridge("tok-123", ORIGIN, lambda: f"{ORIGIN}/", lambda d: None)

    # Act / Assert
    assert bridge.get_token() == "tok-123"


@pytest.mark.parametrize("url", ["https://evil.example/", None, "http://127.0.0.1:8600@evil.example/"])
def test_bridge_withholds_token_when_window_is_elsewhere(url: str | None):
    bridge = desktop.make_bridge("tok-123", ORIGIN, lambda: url, lambda d: None)

    assert bridge.get_token() == ""


def test_bridge_checks_window_url_at_each_call():
    """토큰은 호출 시점의 주소로 판정한다 — 창이 떠난 뒤엔 내주지 않는다."""
    # Arrange
    current = [f"{ORIGIN}/"]
    bridge = desktop.make_bridge("tok-123", ORIGIN, lambda: current[0], lambda d: None)

    # Act
    first = bridge.get_token()
    current[0] = "https://evil.example/"
    second = bridge.get_token()

    # Assert
    assert (first, second) == ("tok-123", "")


@pytest.mark.parametrize("given, expected", [(1, True), (0, False), ("", False), ("x", True)])
def test_bridge_set_dirty_passes_bool(given, expected: bool):
    # Arrange
    received: list[object] = []
    bridge = desktop.make_bridge("t", ORIGIN, lambda: None, received.append)

    # Act
    bridge.set_dirty(given)

    # Assert
    assert received == [expected]
    assert type(received[0]) is bool


def test_bridge_choose_folder_returns_picked_path_on_own_origin():
    # Arrange
    bridge = desktop.make_bridge("t", ORIGIN, lambda: f"{ORIGIN}/", lambda d: None, lambda: "/home/hong/out")

    # Act / Assert
    assert bridge.choose_folder() == "/home/hong/out"


@pytest.mark.parametrize("url", ["https://evil.example/", None])
def test_bridge_choose_folder_does_not_open_dialog_elsewhere(url: str | None):
    # Arrange
    calls: list[int] = []

    def pick() -> str:
        calls.append(1)
        return "/home/hong/out"

    bridge = desktop.make_bridge("t", ORIGIN, lambda: url, lambda d: None, pick)

    # Act
    result = bridge.choose_folder()

    # Assert
    assert result == ""
    assert calls == []


def test_bridge_choose_folder_returns_empty_when_cancelled():
    # Arrange
    bridge = desktop.make_bridge("t", ORIGIN, lambda: f"{ORIGIN}/", lambda d: None, lambda: None)

    # Act / Assert
    assert bridge.choose_folder() == ""


def test_bridge_exposes_exactly_four_public_names():
    """pywebview는 밑줄 없는 이름을 노출한다 — 창·서버 참조가 새지 않아야 한다."""
    # Arrange
    bridge = desktop.make_bridge("t", ORIGIN, lambda: None, lambda d: None)

    # Act
    public = {name for name in dir(bridge) if not name.startswith("_")}

    # Assert
    assert public == {"get_token", "set_dirty", "choose_folder", "choose_import"}


# ── choose_import·드롭 처리기 ────────────────────────────────────────────────


@pytest.fixture
def import_session():
    from yakdong_rx import importing

    importing.SESSION.reset()
    yield importing.SESSION
    importing.SESSION.reset()


def _xlsx(folder, name: str):
    path = folder / name
    path.write_bytes(b"PK")
    return path


def test_choose_import_files_adds_picked_paths_and_returns_count_only(tmp_path, import_session):
    # Arrange
    picked = [str(_xlsx(tmp_path, "홍길동_0001.xlsx")), str(_xlsx(tmp_path, "홍길동_0002.xlsx"))]
    kinds: list[str] = []

    def pick(kind: str) -> list[str]:
        kinds.append(kind)
        return picked

    bridge = desktop.make_bridge("t", ORIGIN, lambda: f"{ORIGIN}/", lambda d: None, pick_import=pick)

    # Act
    result = bridge.choose_import("files")

    # Assert
    assert result == {"added": 2, "error": ""}
    assert kinds == ["files"]
    assert [s.display for s in import_session.snapshot()[1]] == ["홍길동_0001.xlsx", "홍길동_0002.xlsx"]


def test_choose_import_folder_walks_subfolders(tmp_path, import_session):
    # Arrange
    root = tmp_path / "처방"
    (root / "2024").mkdir(parents=True)
    _xlsx(root / "2024", "홍길동_0001.xlsx")
    _xlsx(root, "~$잠금.xlsx")
    bridge = desktop.make_bridge("t", ORIGIN, lambda: f"{ORIGIN}/", lambda d: None, pick_import=lambda k: [str(root)])

    # Act
    result = bridge.choose_import("folder")

    # Assert
    assert result == {"added": 1, "error": ""}
    assert [s.display for s in import_session.snapshot()[1]] == ["처방/2024/홍길동_0001.xlsx"]


def test_choose_import_sample_sets_sample_not_sources(tmp_path, import_session):
    # Arrange
    path = _xlsx(tmp_path, "샘플.xlsx")
    bridge = desktop.make_bridge("t", ORIGIN, lambda: f"{ORIGIN}/", lambda d: None, pick_import=lambda k: [str(path)])

    # Act
    result = bridge.choose_import("sample")

    # Assert
    sample, sources = import_session.snapshot()
    assert result == {"added": 1, "error": ""}
    assert sample is not None and sample.path == path
    assert sources == []


@pytest.mark.parametrize("url", ["https://evil.example/", None])
def test_choose_import_does_not_open_dialog_elsewhere(url: str | None, import_session):
    # Arrange
    calls: list[str] = []
    bridge = desktop.make_bridge("t", ORIGIN, lambda: url, lambda d: None, pick_import=lambda k: calls.append(k))

    # Act
    result = bridge.choose_import("files")

    # Assert
    assert result == {"added": 0, "error": "origin"}
    assert calls == []


@pytest.mark.parametrize("kind", ["", "Files", "/etc/passwd", None])
def test_choose_import_unknown_kind_opens_nothing(kind, import_session):
    # Arrange
    calls: list[str] = []
    bridge = desktop.make_bridge("t", ORIGIN, lambda: f"{ORIGIN}/", lambda d: None, pick_import=lambda k: calls.append(k))

    # Act
    result = bridge.choose_import(kind)

    # Assert
    assert result == {"added": 0, "error": "unknown"}
    assert calls == []


def test_choose_import_cancelled_adds_nothing(import_session):
    bridge = desktop.make_bridge("t", ORIGIN, lambda: f"{ORIGIN}/", lambda d: None, pick_import=lambda k: None)

    assert bridge.choose_import("files") == {"added": 0, "error": ""}
    assert import_session.snapshot() == (None, [])


def test_choose_import_over_limit_returns_message_and_adds_nothing(tmp_path, monkeypatch, import_session):
    # Arrange
    from yakdong_rx import importing

    monkeypatch.setattr(importing, "MAX_SOURCES", 1)
    picked = [str(_xlsx(tmp_path, "a.xlsx")), str(_xlsx(tmp_path, "b.xlsx"))]
    bridge = desktop.make_bridge("t", ORIGIN, lambda: f"{ORIGIN}/", lambda d: None, pick_import=lambda k: picked)

    # Act
    result = bridge.choose_import("files")

    # Assert
    assert result == {"added": 0, "error": importing.TOO_MANY_SOURCES_MESSAGE}
    assert import_session.snapshot()[1] == []


def test_choose_import_dialog_failure_logs_only_kind(caplog, import_session):
    # Arrange
    def pick(kind: str):
        raise RuntimeError("/Users/hong/홍길동_0001.xlsx")

    bridge = desktop.make_bridge("t", ORIGIN, lambda: f"{ORIGIN}/", lambda d: None, pick_import=pick)

    # Act
    with caplog.at_level("WARNING"):
        result = bridge.choose_import("files")

    # Assert
    assert result == {"added": 0, "error": "failed"}
    assert "RuntimeError" in caplog.text
    assert "홍길동" not in caplog.text


def _drop_event(*paths) -> dict:
    return {"dataTransfer": {"files": [{"name": "x", "pywebviewFullPath": str(p)} for p in paths]}}


def test_drop_adds_paths_and_sends_fixed_event(tmp_path, import_session):
    # Arrange
    path = _xlsx(tmp_path, "홍길동_0001.xlsx")
    notified: list[int] = []
    on_drop = desktop.make_drop_handler(ORIGIN, lambda: f"{ORIGIN}/", lambda: notified.append(1))

    # Act
    on_drop(_drop_event(path))

    # Assert
    assert [s.path for s in import_session.snapshot()[1]] == [path]
    assert notified == [1]
    assert "홍길동" not in desktop.IMPORT_SOURCES_EVENT_JS


def test_drop_elsewhere_is_ignored(tmp_path, import_session):
    # Arrange
    notified: list[int] = []
    on_drop = desktop.make_drop_handler(ORIGIN, lambda: "https://evil.example/", lambda: notified.append(1))

    # Act
    on_drop(_drop_event(_xlsx(tmp_path, "a.xlsx")))

    # Assert
    assert import_session.snapshot()[1] == []
    assert notified == []


def test_drop_without_paths_or_with_broken_event_does_nothing(caplog, import_session):
    # Arrange
    notified: list[int] = []
    on_drop = desktop.make_drop_handler(ORIGIN, lambda: f"{ORIGIN}/", lambda: notified.append(1))

    # Act
    with caplog.at_level("WARNING"):
        on_drop({"dataTransfer": {"files": [{"name": "a.xlsx"}]}})
        on_drop({"dataTransfer": "깨짐"})

    # Assert
    assert notified == []
    assert import_session.snapshot()[1] == []
    assert "AttributeError" in caplog.text


# ── wait_for_first_instance ──────────────────────────────────────────────────


class FakeClock:
    """sleep이 시계를 앞으로 보내는 가짜 시계 — 실제로 자지 않는다."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def test_wait_returns_focused_when_first_window_found():
    # Arrange
    fake = FakeClock()
    claims: list[int] = []

    # Act
    result = desktop.wait_for_first_instance(
        lambda: claims.append(1),
        lambda: True,
        timeout=10, poll=1, clock=fake.clock, sleep=fake.sleep,
    )

    # Assert
    assert result == ("focused", None)
    assert claims == []  # 창을 찾았으면 뮤텍스를 건드리지 않는다
    assert fake.sleeps == []


def test_wait_returns_claimed_with_handle_after_few_polls():
    # Arrange
    fake = FakeClock()
    attempts = iter([None, None, "HANDLE"])

    # Act
    result = desktop.wait_for_first_instance(
        lambda: next(attempts),
        lambda: False,
        timeout=10, poll=1, clock=fake.clock, sleep=fake.sleep,
    )

    # Assert
    assert result == ("claimed", "HANDLE")
    assert fake.sleeps == [1, 1]


def test_wait_times_out_without_real_sleep():
    # Arrange
    fake = FakeClock()
    calls = {"focus": 0, "claim": 0}

    def focus() -> bool:
        calls["focus"] += 1
        return False

    def claim() -> None:
        calls["claim"] += 1
        return None

    # Act
    result = desktop.wait_for_first_instance(
        claim, focus, timeout=3, poll=1, clock=fake.clock, sleep=fake.sleep
    )

    # Assert
    assert result == ("timeout", None)
    assert fake.now == 3  # 가짜 시계만 흘렀다
    assert calls["focus"] == calls["claim"] >= 3


def test_wait_checks_focus_before_claim_in_each_round():
    # Arrange
    fake = FakeClock()
    order: list[str] = []
    attempts = iter([None, "H"])

    def focus() -> bool:
        order.append("focus")
        return False

    def claim():
        order.append("claim")
        return next(attempts)

    # Act
    desktop.wait_for_first_instance(claim, focus, timeout=10, poll=1, clock=fake.clock, sleep=fake.sleep)

    # Assert
    assert order == ["focus", "claim", "focus", "claim"]


# ── startup_error_message ────────────────────────────────────────────────────


def test_startup_error_message_shows_startup_error_as_is():
    assert desktop.startup_error_message(desktop.StartupError("문구 그대로")) == "문구 그대로"


@pytest.mark.parametrize(
    "exc, expected",
    [
        (config.BootSettingsError("x"), "부트 설정 파일(settings.json)을 읽을 수 없습니다. 파일을 고치거나 지운 뒤 다시 실행하세요."),
        (db.SchemaTooNewError("x"), "이 자료는 더 새 판에서 만들어졌습니다. 새 판을 다시 설치하세요."),
        (
            db.MigrationBackupError("x"),
            "자료를 새 판에 맞게 고치기 전에 백업하지 못해 시작하지 않았습니다. "
            "백업 폴더의 여유 공간과 권한을 확인하세요.",
        ),
        (db.NotADatabaseError("x"), "자료 파일이 처방 DB가 아닙니다."),
        (db.SchemaError("x"), "자료 파일의 구조가 이 판과 맞지 않습니다."),
        (KeyError("LOCALAPPDATA"), "사용자 자료 폴더 위치를 찾을 수 없습니다."),
        (RuntimeError("x"), "시작하지 못했습니다 (RuntimeError)."),
    ],
)
def test_startup_error_message_maps_each_kind_to_fixed_text(exc: BaseException, expected: str):
    assert desktop.startup_error_message(exc) == expected


@pytest.mark.parametrize(
    "exc",
    [
        config.BootSettingsError("C:\\Users\\홍길동\\x.db 홍길동"),
        db.SchemaTooNewError("C:\\Users\\홍길동\\x.db 홍길동"),
        db.MigrationBackupError("C:\\Users\\홍길동\\x.db 홍길동"),
        db.NotADatabaseError("C:\\Users\\홍길동\\x.db 홍길동"),
        db.SchemaError("C:\\Users\\홍길동\\x.db 홍길동"),
        KeyError("홍길동"),
        RuntimeError("C:\\Users\\홍길동\\x.db 홍길동"),
        OSError(13, "홍길동", "C:\\Users\\홍길동\\x.db"),
    ],
)
def test_startup_error_message_never_leaks_exception_text(exc: BaseException):
    # Act
    message = desktop.startup_error_message(exc)

    # Assert
    assert "홍길동" not in message
    assert "x.db" not in message
    assert "C:" not in message


def test_startup_error_message_for_other_exception_has_only_type_name():
    assert desktop.startup_error_message(ValueError("비밀")) == "시작하지 못했습니다 (ValueError)."


# ── bind_socket ──────────────────────────────────────────────────────────────


def test_bind_socket_picks_free_port_when_none():
    # Act
    sock = desktop.bind_socket(config.HOST, None)

    # Assert
    try:
        host, port = sock.getsockname()
        assert host == config.HOST
        assert port != 0
    finally:
        sock.close()


def test_bind_socket_raises_startup_error_when_port_is_in_use():
    # Arrange — 다른 소켓이 listen 중인 포트
    holder = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    holder.bind((config.HOST, 0))
    holder.listen()
    port = holder.getsockname()[1]

    # Act / Assert
    try:
        with pytest.raises(desktop.StartupError):
            desktop.bind_socket(config.HOST, port)
    finally:
        holder.close()


# ── initial_window_size ──────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "screen, expected",
    [
        (None, (1440, 960)),
        ((2560, 1440), (1440, 960)),  # 큰 화면
        ((1600, 1067), (1440, 960)),  # 90%가 기본 크기와 같으면 기본 크기
        ((1366, 768), (1280, 800)),  # 90%(1229x691)가 최소 아래라 최소로 받친다
        ((1600, 900), (1440, 810)),  # 너비는 기본 크기, 높이만 90%
        ((1500, 1000), (1350, 900)),  # 둘 다 90%
        ((800, 600), (1280, 800)),  # 아주 작은 화면도 최소 아래로 안 내려간다
    ],
)
def test_initial_window_size_fits_screen_but_not_below_minimum(screen, expected):
    assert desktop.initial_window_size(screen) == expected


# ── 창 위치·크기 기억 ────────────────────────────────────────────────────────

SCREEN = (0, 0, 1920, 1080)
SECOND = (1920, 0, 1920, 1080)  # 오른쪽에 붙인 둘째 모니터


def test_window_state_round_trips_through_file(tmp_path):
    path = tmp_path / "window.json"

    desktop.write_window_state(path, (100, 80, 1500, 1000))

    assert desktop.read_window_state(path) == (100, 80, 1500, 1000)


@pytest.mark.parametrize("content", [None, "", "{", "[]", '{"x": 1}', '{"x": "a", "y": 0, "width": 1, "height": 1}'])
def test_unreadable_window_state_is_none(tmp_path, content):
    path = tmp_path / "window.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")

    assert desktop.read_window_state(path) is None


def test_no_saved_state_opens_at_default_position():
    assert desktop.window_geometry(None, [SCREEN]) == (None, None, 1440, 960)


def test_saved_state_on_screen_is_reused():
    assert desktop.window_geometry((200, 100, 1500, 1000), [SCREEN]) == (200, 100, 1500, 1000)


def test_saved_state_on_second_monitor_is_reused_while_it_is_attached():
    assert desktop.window_geometry((2100, 50, 1440, 960), [SCREEN, SECOND]) == (2100, 50, 1440, 960)


def test_saved_state_on_detached_monitor_falls_back_to_default():
    # 둘째 모니터를 뗐다 — 저장된 자리가 어느 화면에도 없다.
    assert desktop.window_geometry((2100, 50, 1440, 960), [SCREEN]) == (None, None, 1440, 960)


def test_minimized_position_falls_back_to_default():
    # 윈도우는 최소화된 창의 위치를 (-32000, -32000)으로 알린다.
    assert desktop.window_geometry((-32000, -32000, 160, 28), [SCREEN]) == (None, None, 1440, 960)


def test_maximized_position_slightly_off_edge_is_reused():
    # 최대화된 창은 테두리만큼 화면 밖(-8, -8)에 놓인다 — 제목줄은 화면 안이다.
    assert desktop.window_geometry((-8, -8, 1936, 1056), [SCREEN]) == (-8, -8, 1936, 1056)


def test_title_bar_above_screen_falls_back_to_default():
    assert desktop.window_geometry((200, -500, 1440, 960), [SCREEN]) == (None, None, 1440, 960)


def test_saved_size_below_minimum_is_raised_to_minimum():
    assert desktop.window_geometry((200, 100, 300, 200), [SCREEN]) == (200, 100, 1280, 800)


def test_minimizing_does_not_overwrite_last_normal_geometry():
    # 작업표시줄에서 최소화한 뒤 닫아도 직전의 정상 자리·크기가 남아야 한다.
    geometry = {"x": None, "y": None, "width": 1440, "height": 960}
    desktop.track_move(geometry, 300, 120)
    desktop.track_resize(geometry, 1500, 1000)

    desktop.track_move(geometry, -32000, -32000)
    desktop.track_resize(geometry, 160, 28)

    assert geometry == {"x": 300, "y": 120, "width": 1500, "height": 1000}


def test_unknown_screens_fall_back_to_default():
    # 화면 목록을 못 읽으면 저장된 자리가 보이는지 알 수 없다 — 기본 자리가 안전하다.
    assert desktop.window_geometry((200, 100, 1500, 1000), []) == (None, None, 1440, 960)


# ── 최대화 기억 ──────────────────────────────────────────────────────────────


def test_maximized_flag_round_trips_with_normal_geometry(tmp_path):
    path = tmp_path / "window.json"

    desktop.write_window_state(path, (100, 80, 1500, 1000), maximized=True)

    assert desktop.read_window_state(path) == (100, 80, 1500, 1000)
    assert desktop.read_window_maximized(path) is True


@pytest.mark.parametrize(
    "content",
    [
        None,
        "{",
        "[]",
        '{"x": 1, "y": 1, "width": 1500, "height": 1000}',  # 최대화 칸이 없던 예전 파일
        '{"x": 1, "y": 1, "width": 1500, "height": 1000, "maximized": "true"}',
        '{"x": 1, "y": 1, "width": 1500, "height": 1000, "maximized": 1}',
    ],
)
def test_missing_or_odd_maximized_flag_opens_normal(tmp_path, content):
    path = tmp_path / "window.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")

    assert desktop.read_window_maximized(path) is False


def test_closing_while_maximized_keeps_normal_geometry_not_maximized_bounds():
    # 최대화하는 순간의 이동·크기 알림이 기록을 덮어도, 닫을 때 창이 아는 보통 창의 자리로 되돌린다.
    geometry = {"x": 300, "y": 120, "width": 1500, "height": 1000, "maximized": False}
    desktop.track_move(geometry, -8, -8)
    desktop.track_resize(geometry, 1936, 1056)

    desktop.track_close(geometry, (300, 120, 1500, 1000), maximized=True)

    assert geometry == {"x": 300, "y": 120, "width": 1500, "height": 1000, "maximized": True}


def test_closing_normal_window_clears_maximized_flag():
    # 알림 기록이 최대화로 남아 있어도(알림 순서 경합) 닫을 때 창이 말한 값이 이긴다.
    geometry = {"x": 300, "y": 120, "width": 1500, "height": 1000, "maximized": True}

    desktop.track_close(geometry, (310, 130, 1500, 1000), maximized=False)

    assert geometry == {"x": 310, "y": 130, "width": 1500, "height": 1000, "maximized": False}


@pytest.mark.parametrize(
    "dpi, expected",
    [
        (96, (300, 120, 1500, 1000)),  # 배율 100%
        (144, (200, 80, 1000, 666)),  # 배율 150% — pywebview처럼 나누고 버린다
        (0, (300, 120, 1500, 1000)),  # DPI를 못 읽으면 나누지 않는다
    ],
)
def test_close_bounds_are_converted_like_pywebview_events(dpi, expected):
    assert desktop.to_logical((300, 120, 1500, 1000), dpi) == expected


class _Rect:
    def __init__(self, x, y, width, height):
        self.X, self.Y, self.Width, self.Height = x, y, width, height


class _FakeUser32:
    def __init__(self, zoomed: bool = False, iconic: bool = False, restore_to_maximized: bool = False):
        self.zoomed, self.iconic, self.restore_to_maximized = zoomed, iconic, restore_to_maximized

    def GetDpiForWindow(self, hwnd):
        return 96

    def IsZoomed(self, hwnd):
        return int(self.zoomed)

    def IsIconic(self, hwnd):
        return int(self.iconic)

    def GetWindowPlacement(self, hwnd, placement_ref):
        placement_ref._obj.flags = desktop._WPF_RESTORETOMAXIMIZED if self.restore_to_maximized else 0
        return 1


def _fake_window(bounds, restore_bounds):
    handle = types.SimpleNamespace(ToInt32=lambda: 1)
    form = types.SimpleNamespace(Handle=handle, Bounds=_Rect(*bounds), RestoreBounds=_Rect(*restore_bounds))
    return types.SimpleNamespace(native=form)


def test_close_snapshot_uses_current_bounds_after_restoring_from_maximized_and_moving(monkeypatch):
    # 최대화 → 복귀(400, 200) → 손으로 (900, 500)으로 옮김 → 닫음. WinForms는 복귀 뒤에도
    # RestoreBounds에 복귀 자리를 남겨 두므로, 보통 상태에서는 지금 자리(Bounds)를 써야 한다.
    # 그 WinForms 동작은 가짜로 심은 전제이고, 근거는 윈도우 설치본 실기 보고(2026-10-05)다.
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(user32=_FakeUser32(zoomed=False)), raising=False)
    window = _fake_window(bounds=(900, 500, 1500, 1000), restore_bounds=(400, 200, 1500, 1000))

    assert desktop._close_snapshot(window) == ((900, 500, 1500, 1000), False)


def test_close_snapshot_uses_restore_bounds_while_maximized(monkeypatch):
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(user32=_FakeUser32(zoomed=True)), raising=False)
    window = _fake_window(bounds=(-8, -8, 1936, 1056), restore_bounds=(400, 200, 1500, 1000))

    assert desktop._close_snapshot(window) == ((400, 200, 1500, 1000), True)


@pytest.mark.parametrize("restore_to_maximized", [True, False])
def test_close_snapshot_of_minimized_window_uses_restore_bounds_and_placement(monkeypatch, restore_to_maximized):
    # 최소화된 창의 Bounds는 화면 밖(-32000)이다 — 되돌아갈 자리와, 최대화로 돌아가는지를 배치 정보로 읽는다.
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    user32 = _FakeUser32(iconic=True, restore_to_maximized=restore_to_maximized)
    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(user32=user32), raising=False)
    window = _fake_window(bounds=(-32000, -32000, 160, 28), restore_bounds=(400, 200, 1500, 1000))

    assert desktop._close_snapshot(window) == ((400, 200, 1500, 1000), restore_to_maximized)


def test_close_snapshot_is_skipped_outside_windows(monkeypatch):
    # 맥 개발 실행은 창에게 묻지 않고 알림 기록을 쓴다.
    monkeypatch.setattr(desktop.sys, "platform", "darwin")

    assert desktop._close_snapshot(object()) is None


def _fake_mac_window(style_mask: int):
    return types.SimpleNamespace(native=types.SimpleNamespace(styleMask=lambda: style_mask))


@pytest.mark.parametrize(
    "style_mask, expected",
    [
        (desktop._NS_FULL_SCREEN_MASK | 0b1111, True),  # 전체 화면
        (0b1111, False),  # 보통 창(제목줄·닫기·작게·크기 바꾸기)
    ],
)
def test_mac_full_screen_is_read_from_the_window_style_mask(monkeypatch, style_mask, expected):
    monkeypatch.setattr(desktop.sys, "platform", "darwin")

    assert desktop._is_full_screen(_fake_mac_window(style_mask)) is expected


def test_full_screen_is_never_reported_on_windows(monkeypatch):
    # 윈도우는 닫을 때 창에게 되돌아갈 자리를 묻는다 — 알림을 거를 일이 없다.
    monkeypatch.setattr(desktop.sys, "platform", "win32")

    assert desktop._is_full_screen(object()) is False


def test_notifications_while_full_screen_keep_the_normal_window_place(monkeypatch):
    # 맥에서 보통 창 (300, 120, 1500, 1000) → 전체 화면(0, 0, 1728, 1117) → 그대로 닫음.
    # 전체 화면 동안의 이동·크기 알림을 기록하면 다음 기동의 보통 창이 화면 크기로 뜬다.
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    geometry = {"x": 300, "y": 120, "width": 1500, "height": 1000, "maximized": False}
    window = _fake_mac_window(desktop._NS_FULL_SCREEN_MASK)

    desktop.track_window_move(window, geometry, 0, 0)
    desktop.track_window_resize(window, geometry, 1728, 1117)

    assert geometry == {"x": 300, "y": 120, "width": 1500, "height": 1000, "maximized": False}


def test_notifications_of_a_normal_mac_window_are_recorded(monkeypatch):
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    geometry = {"x": 300, "y": 120, "width": 1500, "height": 1000, "maximized": False}
    window = _fake_mac_window(0b1111)

    desktop.track_window_move(window, geometry, 310, 130)
    desktop.track_window_resize(window, geometry, 1400, 900)

    assert geometry == {"x": 310, "y": 130, "width": 1400, "height": 900, "maximized": False}


# ── 단일 실행·기동 실패 표시의 맥 분기 ───────────────────────────────────────

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="fcntl 잠금은 윈도우에 없다")


@pytest.fixture
def lock_home(tmp_path, monkeypatch):
    """자료 폴더·잠금 파일 경로를 tmp_path 아래로 옮긴다(아직 만들지 않는다)."""
    app_dir = tmp_path / "data"
    monkeypatch.setattr(config, "APP_DIR", app_dir)
    monkeypatch.setattr(config, "INSTANCE_LOCK_PATH", app_dir / "instance.lock")
    return app_dir


@pytest.fixture
def handles():
    """시험이 연 잠금 핸들을 끝에 닫는다."""
    opened: list = []
    yield opened
    for h in opened:
        if not h.closed:
            h.close()


def _fake_appkit(monkeypatch, running=None):
    """가짜 AppKit. ``running``은 번호→앱 매핑이고 호출 기록은 ``calls``에 쌓인다."""
    calls: dict[str, list] = {"lookup": [], "activate": []}
    apps = running or {}

    class _App:
        def activateWithOptions_(self, options):
            calls["activate"].append(options)

    class _Running:
        @staticmethod
        def runningApplicationWithProcessIdentifier_(pid):
            calls["lookup"].append(pid)
            return apps.get(pid)

    module = types.ModuleType("AppKit")
    module.NSRunningApplication = _Running
    module.NSApplicationActivateAllWindows = 0x1
    module._App = _App
    monkeypatch.setitem(sys.modules, "AppKit", module)
    return module, calls


# _posix_try_claim_lock


@posix_only
def test_posix_claim_returns_handle_and_writes_own_pid_creating_data_dir(lock_home, handles):
    # Arrange
    assert not lock_home.exists()

    # Act
    handle = desktop._posix_try_claim_lock()
    handles.append(handle)

    # Assert
    assert handle is not None
    assert config.INSTANCE_LOCK_PATH.read_text(encoding="ascii") == str(os.getpid())


@posix_only
def test_posix_claim_when_already_held_returns_none_and_keeps_pid(lock_home, handles):
    # Arrange
    first = desktop._posix_try_claim_lock()
    handles.append(first)

    # Act
    second = desktop._posix_try_claim_lock()

    # Assert
    assert second is None
    assert config.INSTANCE_LOCK_PATH.read_text(encoding="ascii") == str(os.getpid())


@posix_only
def test_posix_claim_succeeds_again_after_first_handle_closed(lock_home, handles):
    # Arrange
    first = desktop._posix_try_claim_lock()
    first.close()  # 프로세스 종료 흉내

    # Act
    again = desktop._posix_try_claim_lock()
    handles.append(again)

    # Assert
    assert again is not None
    assert config.INSTANCE_LOCK_PATH.read_text(encoding="ascii") == str(os.getpid())


# _posix_focus_first_window


@posix_only
@pytest.mark.parametrize("content", [None, "", "abc", "12 34"])
def test_posix_focus_is_false_when_lock_file_missing_empty_or_not_a_number(lock_home, monkeypatch, content):
    # Arrange
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    _, calls = _fake_appkit(monkeypatch)
    if content is not None:
        lock_home.mkdir(parents=True)
        config.INSTANCE_LOCK_PATH.write_text(content, encoding="ascii")

    # Act
    result = desktop._posix_focus_first_window()

    # Assert
    assert result is False
    assert calls["lookup"] == []  # 번호가 없으면 앱을 찾지 않는다


@posix_only
def test_posix_focus_raises_first_app_forward_by_pid_on_mac(lock_home, monkeypatch):
    # Arrange
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    activated: list = []

    class _FirstApp:
        def activateWithOptions_(self, options):
            activated.append(options)

    _, calls = _fake_appkit(monkeypatch, running={4321: _FirstApp()})
    lock_home.mkdir(parents=True)
    config.INSTANCE_LOCK_PATH.write_text("4321", encoding="ascii")

    # Act
    result = desktop._posix_focus_first_window()

    # Assert
    assert result is True
    assert calls["lookup"] == [4321]
    assert activated == [0x1]


@posix_only
def test_posix_focus_is_true_even_when_no_app_has_that_pid(lock_home, monkeypatch):
    # Arrange
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    _, calls = _fake_appkit(monkeypatch, running={})
    lock_home.mkdir(parents=True)
    config.INSTANCE_LOCK_PATH.write_text("4321", encoding="ascii")

    # Act
    result = desktop._posix_focus_first_window()

    # Assert
    assert result is True
    assert calls["lookup"] == [4321]


# _mark_window_closed


@posix_only
def test_mark_closed_on_mac_clears_pid_but_keeps_lock(lock_home, monkeypatch, handles):
    # Arrange
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    _fake_appkit(monkeypatch)
    handle = desktop._posix_try_claim_lock()
    handles.append(handle)

    # Act
    desktop._mark_window_closed(handle)

    # Assert
    assert config.INSTANCE_LOCK_PATH.read_text(encoding="ascii") == ""
    assert desktop._posix_focus_first_window() is False
    assert desktop._posix_try_claim_lock() is None  # 잠금은 아직 쥐고 있다


def test_mark_closed_on_windows_does_nothing_with_int_handle(monkeypatch):
    # Arrange
    monkeypatch.setattr(desktop.sys, "platform", "win32")

    # Act / Assert — 정수 핸들에 truncate를 부르면 AttributeError가 난다
    assert desktop._mark_window_closed(12345) is None


# _claim_single_instance


def _stub_claim(monkeypatch, platform, *, claims=(), focus=False, wait=None):
    """플랫폼과 갈래 함수를 가짜로 바꾼다. 상자 호출 문구는 ``shown``에 쌓인다."""
    monkeypatch.setattr(desktop.sys, "platform", platform)
    attempts = iter(claims)
    shown: list[tuple] = []
    waits: list[tuple] = []
    claim = lambda: next(attempts)  # noqa: E731
    focus_fn = lambda: focus  # noqa: E731
    for name in ("_posix_try_claim_lock", "_win_try_claim_mutex"):
        monkeypatch.setattr(desktop, name, claim)
    for name in ("_posix_focus_first_window", "_win_focus_first_window"):
        monkeypatch.setattr(desktop, name, focus_fn)

    def fake_wait(try_claim, focus_first, **kw):
        waits.append((try_claim, focus_first))
        return wait

    monkeypatch.setattr(desktop, "wait_for_first_instance", fake_wait)
    monkeypatch.setattr(desktop, "_show_startup_error", lambda msg, log: shown.append((msg, log)))
    monkeypatch.setattr(desktop, "_update_in_progress", lambda: False)
    return shown, waits


def test_claim_on_mac_returns_true_with_handle_when_first_to_arrive(monkeypatch):
    # Arrange
    shown, waits = _stub_claim(monkeypatch, "darwin", claims=["LOCK"])

    # Act
    result = desktop._claim_single_instance()

    # Assert
    assert result == (True, "LOCK")
    assert waits == [] and shown == []


def test_claim_on_mac_second_run_ends_quietly_when_first_window_is_alive(monkeypatch):
    # Arrange
    shown, waits = _stub_claim(monkeypatch, "darwin", claims=[None], wait=("focused", None))

    # Act
    result = desktop._claim_single_instance()

    # Assert
    assert result == (False, None)
    assert shown == []
    assert len(waits) == 1


def test_claim_on_mac_takes_over_when_first_run_is_closing(monkeypatch):
    # Arrange
    shown, _ = _stub_claim(monkeypatch, "darwin", claims=[None], wait=("claimed", "LOCK2"))

    # Act
    result = desktop._claim_single_instance()

    # Assert
    assert result == (True, "LOCK2")
    assert shown == []


def test_claim_on_mac_shows_already_running_message_once_on_timeout(monkeypatch):
    # Arrange
    shown, _ = _stub_claim(monkeypatch, "darwin", claims=[None], wait=("timeout", None))

    # Act
    result = desktop._claim_single_instance()

    # Assert
    assert result == (False, None)
    assert shown == [("앱이 이미 실행 중입니다.", None)]


def test_claim_on_windows_keeps_not_responding_message_on_timeout(monkeypatch):
    # Arrange
    shown, _ = _stub_claim(monkeypatch, "win32", claims=[None], wait=("timeout", None))

    # Act
    result = desktop._claim_single_instance()

    # Assert
    assert result == (False, None)
    assert shown == [("이미 실행 중인 앱이 응답하지 않습니다.", None)]


@posix_only
def test_second_run_takes_over_real_lock_when_first_closes_during_wait(lock_home, monkeypatch, handles):
    # Arrange — 첫 실행이 잠금을 잡고 창을 닫았다(번호만 지움). 아직 잠금은 쥔 상태.
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    _fake_appkit(monkeypatch)
    first = desktop._posix_try_claim_lock()
    handles.append(first)
    desktop._mark_window_closed(first)
    fake = FakeClock()

    def sleep_then_first_exits(seconds: float) -> None:
        fake.sleep(seconds)
        first.close()  # 종료 백업이 끝나 프로세스가 사라진 것을 흉내

    # Act
    outcome, handle = desktop.wait_for_first_instance(
        desktop._posix_try_claim_lock, desktop._posix_focus_first_window,
        timeout=10, poll=1, clock=fake.clock, sleep=sleep_then_first_exits,
    )
    if handle is not None:
        handles.append(handle)

    # Assert
    assert outcome == "claimed"
    assert handle is not None and not handle.closed
    assert fake.sleeps == [1]
    assert config.INSTANCE_LOCK_PATH.read_text(encoding="ascii") == str(os.getpid())


# _show_startup_error


def _fake_alert_appkit(monkeypatch):
    """경고 창을 흉내 내는 가짜 AppKit. 실제 창은 절대 뜨지 않는다."""
    rec: dict = {"run": 0, "title": None, "body": None, "policy": [], "activated": []}

    class _Alert:
        @classmethod
        def alloc(cls):
            return cls()

        def init(self):
            return self

        def setAlertStyle_(self, style):
            rec["style"] = style

        def setMessageText_(self, text):
            rec["title"] = text

        def setInformativeText_(self, text):
            rec["body"] = text

        def addButtonWithTitle_(self, title):
            rec["button"] = title

        def runModal(self):
            rec["run"] += 1

    class _Application:
        @staticmethod
        def sharedApplication():
            return _Application()

        def setActivationPolicy_(self, policy):
            rec["policy"].append(policy)

        def activateIgnoringOtherApps_(self, flag):
            rec["activated"].append(flag)

    module = types.ModuleType("AppKit")
    module.NSAlert = _Alert
    module.NSAlertStyleCritical = 2
    module.NSApplication = _Application
    module.NSApplicationActivationPolicyRegular = 0
    monkeypatch.setitem(sys.modules, "AppKit", module)
    return rec


def test_startup_error_on_mac_shows_alert_with_title_and_message_not_stderr(monkeypatch, capsys, tmp_path):
    # Arrange
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    rec = _fake_alert_appkit(monkeypatch)

    # Act
    desktop._show_startup_error("시작하지 못했습니다.", tmp_path / "logs")

    # Assert
    assert rec["title"] == desktop.APP_TITLE
    assert rec["body"] == f"시작하지 못했습니다.\n\n로그: {tmp_path / 'logs'}"
    assert rec["run"] == 1
    captured = capsys.readouterr()
    assert captured.err == "" and captured.out == ""


def test_startup_error_on_mac_without_log_dir_shows_message_only(monkeypatch):
    # Arrange
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    rec = _fake_alert_appkit(monkeypatch)

    # Act
    desktop._show_startup_error("앱이 이미 실행 중입니다.", None)

    # Assert
    assert rec["body"] == "앱이 이미 실행 중입니다."
    assert rec["run"] == 1


def test_startup_error_on_mac_falls_back_to_stderr_when_appkit_missing(monkeypatch, capsys, tmp_path):
    # Arrange
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    monkeypatch.setitem(sys.modules, "AppKit", None)  # import 시 ImportError

    # Act
    desktop._show_startup_error("시작하지 못했습니다.", tmp_path / "logs")

    # Assert
    err = capsys.readouterr().err
    assert err == f"{desktop.APP_TITLE}: 시작하지 못했습니다.\n\n로그: {tmp_path / 'logs'}\n"


# ── 보인 기동 실패의 종료 코드(ADR-004 8-4) ──────────────────────────────────


def test_shown_failure_exits_zero_on_mac_so_keepalive_does_not_relaunch(monkeypatch):
    """맥 상시 구동은 "성공 종료가 아니면 다시 띄운다"다 — 0이 아니면 낫지 않는 실패가 10초마다 다시 뜬다."""
    monkeypatch.setattr(desktop.sys, "platform", "darwin")

    assert desktop.shown_failure_exit_code() == 0


def test_shown_failure_exits_one_on_windows(monkeypatch):
    monkeypatch.setattr(desktop.sys, "platform", "win32")

    assert desktop.shown_failure_exit_code() == 1


def test_main_second_instance_exits_zero_without_showing_anything(monkeypatch):
    """둘째 실행은 재기동 대상이 아니다 — 0이 아니면 맥 상시 구동이 둘째 실행을 계속 다시 띄운다."""
    shown = []
    monkeypatch.setattr(desktop, "_claim_single_instance", lambda after_update=False: (False, None))
    monkeypatch.setattr(desktop, "_show_startup_error", lambda message, log_dir: shown.append(message))

    assert desktop.main() == 0
    assert shown == []


@pytest.mark.parametrize(
    ("platform", "error", "expected"),
    [("darwin", OSError("x"), 0), ("darwin", RuntimeError("x"), 0), ("win32", OSError("x"), 1)],
)
def test_main_shows_single_instance_failure_then_exits_with_platform_code(monkeypatch, platform, error, expected):
    """1단계 실패(잠금 파일·뮤텍스·자료 폴더 결정)도 사람에게 보이고, 맥은 다시 뜨지 않게 0으로 끝난다."""
    # Arrange
    monkeypatch.setattr(desktop.sys, "platform", platform)
    shown = []

    def fail(after_update=False):
        raise error

    monkeypatch.setattr(desktop, "_claim_single_instance", fail)
    monkeypatch.setattr(desktop, "_show_startup_error", lambda message, log_dir: shown.append((message, log_dir)))

    # Act
    code = desktop.main()

    # Assert — 문구에는 예외 메시지가 아니라 종류 이름만 실린다.
    assert code == expected
    assert shown == [(f"시작하지 못했습니다 ({type(error).__name__}).", None)]


# ── 맥 앱 종료 요청에 종료 순서 걸기 ─────────────────────────────────────────


def test_app_quit_hook_on_mac_runs_callback_when_app_is_about_to_terminate(monkeypatch):
    """Cmd+Q·로그아웃은 ``webview.start()``로 돌아오지 않는다 — 끝나기 직전 알림에 걸려 있어야 종료 백업이 돈다."""
    # Arrange
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    registered = []

    class FakeCenter:
        def addObserverForName_object_queue_usingBlock_(self, name, obj, queue, block):
            registered.append((name, block))
            return "observer-token"

    monkeypatch.setitem(
        sys.modules, "AppKit", types.SimpleNamespace(NSApplicationWillTerminateNotification="will-terminate")
    )
    monkeypatch.setitem(
        sys.modules,
        "Foundation",
        types.SimpleNamespace(NSNotificationCenter=types.SimpleNamespace(defaultCenter=lambda: FakeCenter())),
    )
    calls = []

    # Act
    token = desktop._on_app_quit(lambda: calls.append("finish"))

    # Assert — 걸기만 하고 부르지 않는다. 알림이 오면 한 번 부른다.
    assert token == "observer-token"
    assert [name for name, _block in registered] == ["will-terminate"]
    assert calls == []
    registered[0][1](object())
    assert calls == ["finish"]


def test_app_quit_hook_is_not_registered_on_windows(monkeypatch):
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "AppKit", None)  # 불러오면 ImportError — 불러오지 않아야 한다

    assert desktop._on_app_quit(lambda: None) is None


@pytest.fixture
def restore_sigterm():
    """신호 감시가 바꾼 처리기와 깨우기 파일을 시험 뒤 되돌린다."""
    previous = signal.getsignal(signal.SIGTERM)
    yield previous
    signal.set_wakeup_fd(-1)
    signal.signal(signal.SIGTERM, previous)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX 신호 시험")
def test_sigterm_runs_finish_on_mac(monkeypatch, restore_sigterm):
    # Arrange — 에이전트 내리기·로그아웃은 SIGTERM으로 온다. 주 스레드는 창 실행 루프에 묶여 있다.
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    finished = threading.Event()

    # Act
    watch = desktop._on_terminate_signal(finished.set)
    os.kill(os.getpid(), signal.SIGTERM)

    # Assert — 프로세스가 바로 죽지 않고, 감시 스레드가 종료 순서를 부른다.
    assert watch is not None
    assert finished.wait(5)
    for sock in watch:
        sock.close()


def test_sigterm_watch_is_not_installed_on_windows(monkeypatch, restore_sigterm):
    monkeypatch.setattr(desktop.sys, "platform", "win32")

    assert desktop._on_terminate_signal(lambda: None) is None
    assert signal.getsignal(signal.SIGTERM) is restore_sigterm  # 처리기를 바꾸지 않는다


# ── 맥 인쇄 여백 — 지면 A4 한 장 ─────────────────────────────────────────────


class _FakePrintInfo:
    """NSPrintInfo 흉내 — 프린터 EPSON A4(595×842pt)·인쇄 가능 영역 위 18·아래 41·좌우 18pt."""

    def __init__(self):
        self.margins = {"top": 0.0, "bottom": 0.0, "left": 0.0, "right": 0.0}
        self.pagination = None
        self.centered = None

    def copy(self):
        return self

    def imageablePageBounds(self):
        return ((18.0, 41.0), (559.0, 783.0))

    def paperSize(self):
        return (595.0, 842.0)

    def setHorizontalPagination_(self, value):
        self.pagination = value

    def setHorizontallyCentered_(self, value):
        self.centered = value

    def setVerticallyCentered_(self, value):
        pass

    def setTopMargin_(self, value):
        self.margins["top"] = value

    def setBottomMargin_(self, value):
        self.margins["bottom"] = value

    def setLeftMargin_(self, value):
        self.margins["left"] = value

    def setRightMargin_(self, value):
        self.margins["right"] = value


def _fake_mac_print(monkeypatch):
    """AppKit·pywebview cocoa 흉내. 원래 인쇄 함수는 pywebview 6.2.1처럼 여백을 인쇄 가능 영역으로 둔다."""
    info = _FakePrintInfo()
    rec = {"info": info, "ran": []}

    appkit = types.ModuleType("AppKit")
    appkit.NSFitPagination = "fit"
    appkit.NSPrintInfo = types.SimpleNamespace(sharedPrintInfo=lambda: info)
    monkeypatch.setitem(sys.modules, "AppKit", appkit)

    def pywebview_print(webview):
        (x, y), (w, h) = info.imageablePageBounds()
        pw, ph = info.paperSize()
        info.setBottomMargin_(y)
        info.setTopMargin_(ph - y - h)
        info.setLeftMargin_(x)
        info.setRightMargin_(pw - x - w)
        op = webview._printOperationWithPrintInfo_(info)
        op.runOperationModalForWindow_delegate_didRunSelector_contextInfo_(webview.window(), None, None, None)

    class BrowserView:
        print_webview = staticmethod(pywebview_print)

    cocoa = types.ModuleType("webview.platforms.cocoa")
    cocoa.BrowserView = BrowserView
    platforms = types.ModuleType("webview.platforms")
    platforms.cocoa = cocoa
    webview_mod = types.ModuleType("webview")
    webview_mod.platforms = platforms
    monkeypatch.setitem(sys.modules, "webview", webview_mod)
    monkeypatch.setitem(sys.modules, "webview.platforms", platforms)
    monkeypatch.setitem(sys.modules, "webview.platforms.cocoa", cocoa)
    rec["BrowserView"] = BrowserView
    rec["original"] = pywebview_print
    return rec


class _FakeWebView:
    def __init__(self, rec):
        self.rec = rec
        self.window_obj = object()

    def window(self):
        return self.window_obj

    def _printOperationWithPrintInfo_(self, info):
        rec = self.rec
        margins = dict(info.margins)

        class _Op:
            def runOperationModalForWindow_delegate_didRunSelector_contextInfo_(self, window, *_):
                rec["ran"].append(("modal", window, margins))

        return _Op()


def test_mac_print_uses_zero_margins_so_296mm_sheet_fits_one_a4_page(monkeypatch):
    """pywebview는 여백을 프린터 인쇄 가능 영역(위 18·아래 41pt)으로 둔다 — WebKit이 CSS @page 여백 0 대신 그 값을
    써 쪽 높이가 783pt(276mm)로 줄어 296mm 지면이 둘째 쪽으로 넘어갔다. 윈도우(크로미엄)처럼 여백 0으로 찍는다."""
    # Arrange
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    rec = _fake_mac_print(monkeypatch)
    webview = _FakeWebView(rec)

    # Act
    desktop._use_mac_print_margins()
    rec["BrowserView"].print_webview(webview)

    # Assert
    assert rec["ran"] == [("modal", webview.window_obj, {"top": 0.0, "bottom": 0.0, "left": 0.0, "right": 0.0})]
    assert rec["info"].pagination == "fit"


def test_mac_print_margins_are_left_alone_on_windows(monkeypatch):
    # Arrange
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    rec = _fake_mac_print(monkeypatch)

    # Act
    desktop._use_mac_print_margins()

    # Assert
    assert rec["BrowserView"].print_webview is rec["original"]
