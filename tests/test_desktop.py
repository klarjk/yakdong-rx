"""설치본 실행기의 순수 함수 — 창·윈도우 호출 없이 판정 로직만 확인한다."""
from __future__ import annotations

import ctypes
import socket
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
