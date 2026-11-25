"""앱 설정 — 스냅샷 읽기와 검증표를 지난 저장."""
from __future__ import annotations

import ast
import zipfile
from pathlib import Path

import pytest

from yakdong_rx import config, settings


# ── 정상 경로 ────────────────────────────────────────────────────────────────


def test_snapshot_returns_schema_defaults(conn):
    """기본값은 스키마 `DEFAULT`에만 있다 — 코드에 리터럴을 두지 않는다."""
    # Act
    snapshot = settings.load_snapshot(conn)

    # Assert
    assert snapshot.don_to_gram == 4.0
    assert snapshot.liquid1_coef == 1.35
    assert snapshot.liquid1_const == 800
    assert snapshot.liquid2_coef == 2
    assert snapshot.liquid2_const == 300
    assert snapshot.liquid2_enabled is True
    assert snapshot.auto_calc_default is True
    assert snapshot.payment_print is True
    assert snapshot.mono_print is False
    # `NULL`은 "앱이 정한 기본 경로를 쓴다"는 뜻이다.
    assert snapshot.export_dir is None
    assert snapshot.template_path is None


def test_snapshot_is_immutable(conn):
    # Arrange
    snapshot = settings.load_snapshot(conn)

    # Act & Assert
    with pytest.raises(Exception):
        snapshot.don_to_gram = 5.0  # type: ignore[misc]


def test_saved_value_appears_in_the_next_snapshot(conn):
    """저장이 커밋되면 다음 요청부터 새 값이다 — 재시작이 필요 없다."""
    # Arrange
    settings.save_settings(conn, {"don_to_gram": "3.75"})

    # Act
    snapshot = settings.load_snapshot(conn)

    # Assert
    assert snapshot.don_to_gram == 3.75


def test_flags_round_trip(conn):
    # Arrange
    settings.save_settings(conn, {"mono_print": "1", "liquid2_enabled": "0"})

    # Act
    snapshot = settings.load_snapshot(conn)

    # Assert
    assert snapshot.mono_print is True
    assert snapshot.liquid2_enabled is False


def test_medicine_kinds_returns_five_slots_including_empty_ones(conn):
    """이름이 빈 슬롯도 그대로 돌려준다 — 거르는 것은 부르는 쪽 몫이다."""
    # Arrange
    conn.execute(
        "UPDATE medicine_kind SET name = ?, chub_count = ?, dose_cc = ?, po_count = ? "
        "WHERE slot = 1",
        ("한제", 20, 120, 30),
    )

    # Act
    kinds = settings.medicine_kinds(conn)

    # Assert
    assert [kind.slot for kind in kinds] == [1, 2, 3, 4, 5]
    assert kinds[0].name == "한제"
    assert kinds[0].chub_count == 20
    assert kinds[1].name == ""


def test_save_settings_does_not_add_or_remove_rows(conn):
    # Arrange & Act
    settings.save_settings(conn, {"don_to_gram": "4.5"})

    # Assert
    assert conn.execute("SELECT COUNT(*) FROM app_setting").fetchone()[0] == 1


# ── 경계: 빈 칸과 `0`은 서로 다른 사유로 거절된다 ────────────────────────────


def test_blank_don_to_gram_is_rejected_and_not_filled_with_the_default(conn):
    """`float(raw or "4.0")` 한 줄이 태어나는 자리다. 빈 칸을 기본값으로 채우지 않는다."""
    # Act
    with pytest.raises(settings.SettingsError) as caught:
        settings.save_settings(conn, {"don_to_gram": ""})

    # Assert
    assert caught.value.reason == settings.REASON_EMPTY
    assert caught.value.field == "don_to_gram"
    assert settings.load_snapshot(conn).don_to_gram == 4.0


def test_zero_don_to_gram_is_rejected_by_range_check(conn):
    """`or`가 삼키던 값이다 — 범위 검증으로 막고, 빈 칸과 **다른 사유**로 돌려준다."""
    # Act
    with pytest.raises(settings.SettingsError) as caught:
        settings.save_settings(conn, {"don_to_gram": "0"})

    # Assert
    assert caught.value.reason == settings.REASON_OUT_OF_RANGE


def test_blank_and_zero_reasons_are_distinguishable(conn):
    """두 실패를 한 사유로 뭉치면 "빈 칸을 기본값으로 채우지 않는다"를 확인할 수 없다."""
    # Arrange
    with pytest.raises(settings.SettingsError) as blank:
        settings.save_settings(conn, {"don_to_gram": "   "})
    with pytest.raises(settings.SettingsError) as zero:
        settings.save_settings(conn, {"don_to_gram": "0"})

    # Assert
    assert blank.value.reason != zero.value.reason


def test_letters_in_a_number_field_are_rejected(conn):
    # Act
    with pytest.raises(settings.SettingsError) as caught:
        settings.save_settings(conn, {"liquid1_coef": "다섯"})

    # Assert
    assert caught.value.reason == settings.REASON_NOT_A_NUMBER
    assert settings.load_snapshot(conn).liquid1_coef == 1.35


def test_negative_don_to_gram_is_rejected(conn):
    with pytest.raises(settings.SettingsError) as caught:
        settings.save_settings(conn, {"don_to_gram": "-1"})
    assert caught.value.reason == settings.REASON_OUT_OF_RANGE


def test_other_numbers_have_no_lower_bound(conn):
    """범위는 항목마다 다르다 — 계수·상수에 0을 넣는 것은 사용자의 선택이다."""
    # Act
    settings.save_settings(conn, {"liquid2_const": "0"})

    # Assert
    assert settings.load_snapshot(conn).liquid2_const == 0


def test_flag_rejects_values_other_than_zero_and_one(conn):
    with pytest.raises(settings.SettingsError) as caught:
        settings.save_settings(conn, {"mono_print": "yes"})
    assert caught.value.reason == settings.REASON_NOT_A_FLAG


def test_unknown_field_is_rejected(conn):
    """조용히 무시하면 화면의 오타가 "저장했는데 안 바뀐다"로만 드러난다."""
    with pytest.raises(settings.SettingsError) as caught:
        settings.save_settings(conn, {"don_to_grams": "4"})
    assert caught.value.reason == settings.REASON_UNKNOWN_FIELD


def test_nothing_is_saved_when_one_field_fails(conn):
    """절반만 저장되면 화면이 보여주는 값과 저장된 값이 어긋난다."""
    # Act
    with pytest.raises(settings.SettingsError):
        settings.save_settings(conn, {"liquid1_coef": "1.4", "don_to_gram": "0"})

    # Assert
    assert settings.load_snapshot(conn).liquid1_coef == 1.35


# ── 경계: 경로 2종 ───────────────────────────────────────────────────────────


def test_blank_path_is_rejected(conn):
    """빈 문자열을 `NULL`(앱 기본 경로)로 바꾸면 오타로 지운 칸이 조용히 되돌아간다."""
    with pytest.raises(settings.SettingsError) as caught:
        settings.save_settings(conn, {"export_dir": ""})
    assert caught.value.reason == settings.REASON_EMPTY


def test_missing_export_dir_is_rejected_by_the_shared_validator(conn, tmp_path: Path):
    """검증 규칙을 `settings`에 다시 쓰지 않는다 — `config`의 함수를 지난다."""
    # Arrange
    target = tmp_path / "없는폴더"

    # Act
    with pytest.raises(settings.SettingsError) as caught:
        settings.save_settings(conn, {"export_dir": str(target)})

    # Assert
    assert caught.value.reason == settings.REASON_INVALID_PATH
    assert not target.exists()  # 저장이 폴더를 만들지 않는다
    assert settings.load_snapshot(conn).export_dir is None


def test_existing_export_dir_is_stored_as_absolute_path(
    conn, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # Arrange
    (tmp_path / "exports").mkdir()
    monkeypatch.chdir(tmp_path)

    # Act
    settings.save_settings(conn, {"export_dir": "exports"})

    # Assert
    stored = settings.load_snapshot(conn).export_dir
    assert stored is not None and stored.is_absolute()
    assert stored == (tmp_path / "exports").resolve()


def test_template_path_must_open_as_xlsx(conn, tmp_path: Path):
    # Arrange
    fake = tmp_path / "처방전.xlsx"
    fake.write_text("이건 그냥 글자다", encoding="utf-8")

    # Act
    with pytest.raises(settings.SettingsError) as caught:
        settings.save_settings(conn, {"template_path": str(fake)})

    # Assert
    assert caught.value.reason == settings.REASON_INVALID_PATH


def test_valid_template_path_is_stored(conn, tmp_path: Path):
    # Arrange
    template = tmp_path / "처방전.xlsx"
    with zipfile.ZipFile(template, "w") as archive:
        archive.writestr("xl/workbook.xml", "<x/>")
        archive.writestr("xl/worksheets/sheet1.xml", "<x/>")

    # Act
    settings.save_settings(conn, {"template_path": str(template)})

    # Assert
    assert settings.load_snapshot(conn).template_path == template.resolve()


# ── 기본값 리터럴이 코드에 없다 ──────────────────────────────────────────────


def test_module_holds_no_numeric_literals_other_than_the_range_bounds():
    """스키마 `DEFAULT`의 숫자가 코드에 다시 적혀 있으면 `or 기본값`의 재료가 생긴다.

    코드에 남는 숫자는 검증표의 **범위 경계**와 약종 슬롯 번호(1~5)·글자 수 상한뿐이다 —
    기본값이 아니다(`or`가 아니라 범위 검증으로 막는다는 결정의 산물). 스키마 기본값
    (4.0·1.35·800·2·300)과 부트 설정 기본 보존 개수(30)는 하나도 없어야 한다.
    """
    tree = ast.parse(Path(settings.__file__).read_text(encoding="utf-8"))
    numbers = {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, (int, float))
        and not isinstance(node.value, bool)  # `frozen=True` 같은 데코레이터 인자
    }
    assert numbers == {0.0, 1, 1.0, 5, 10.0, 20, 20.0, 100, 100.0, 200.0, 1000.0, 10000.0}
    assert numbers.isdisjoint({4.0, 1.35, 800, 2, 300, 30})


# ── save_all (설정 화면 저장) ────────────────────────────────────────────────


def _kind(slot, name="", chub="", dose="", po=""):
    return settings.KindInput(slot=slot, name=name, chub_count=chub, dose_cc=dose, po_count=po)


def _save(conn, values=None, kinds=(), boot=None):
    settings.save_all(conn, values=values or {}, kinds=list(kinds), boot=boot or {})


def _kind_rows(conn):
    return [tuple(row) for row in conn.execute(
        "SELECT slot, name, chub_count, dose_cc, po_count FROM medicine_kind ORDER BY slot"
    )]


def test_save_all_saves_filled_kinds_and_resets_empty_numbers_of_unnamed_kinds_to_zero(conn):
    # Arrange — 3번에 옛 숫자가 남아 있다(이름만 비웠던 칸)
    conn.execute("UPDATE medicine_kind SET chub_count = 20, dose_cc = 120, po_count = 3 WHERE slot = 3")
    kinds = [
        _kind(1, "탕약", "20", "120", "3"),
        _kind(2, "환약", "10", "30", "2"),
        _kind(3), _kind(4), _kind(5),
    ]

    # Act
    _save(conn, {"don_to_gram": "3.75"}, kinds)

    # Assert
    after = {row[0]: row for row in _kind_rows(conn)}
    assert after[1] == (1, "탕약", 20.0, 120.0, 3)
    assert after[2] == (2, "환약", 10.0, 30.0, 2)
    for slot in (3, 4, 5):
        assert after[slot] == (slot, "", 0.0, 0.0, 0)
    assert settings.load_snapshot(conn).don_to_gram == 3.75


def test_save_all_reports_every_bad_field_and_saves_nothing(conn, boot_settings, tmp_path):
    # Arrange
    boot_file = boot_settings({"db_path": "x.db", "backup_keep": 7})
    boot_before = boot_file.read_text(encoding="utf-8")
    snapshot_before = settings.load_snapshot(conn)
    kinds_before = _kind_rows(conn)

    # Act
    with pytest.raises(settings.SettingsRejected) as caught:
        _save(
            conn,
            {"don_to_gram": "0", "liquid1_coef": "11", "name_format": "고정이름"},
            [_kind(1, "탕약", "", "120", "3"), _kind(2, "환" * 21, "1", "1", "1")],
            {"backup_keep": "0", "port": "80"},
        )

    # Assert
    fields = {error.field for error in caught.value.errors}
    assert fields == {
        "don_to_gram", "liquid1_coef", "name_format",
        "kind_1_chub_count", "kind_2_name", "backup_keep", "port",
    }
    assert settings.load_snapshot(conn) == snapshot_before
    assert _kind_rows(conn) == kinds_before
    assert boot_file.read_text(encoding="utf-8") == boot_before


def test_save_all_accepts_conversion_20_but_rejects_just_above(conn):
    # Act
    _save(conn, {"don_to_gram": "20"})
    with pytest.raises(settings.SettingsRejected) as caught:
        _save(conn, {"don_to_gram": "20.0001"})

    # Assert
    assert settings.load_snapshot(conn).don_to_gram == 20.0
    assert caught.value.errors[0].reason == settings.REASON_OUT_OF_RANGE


def test_save_all_accepts_zero_coefficient(conn):
    # Act
    _save(conn, {"liquid1_coef": "0"})

    # Assert
    assert settings.load_snapshot(conn).liquid1_coef == 0.0


def test_save_all_rejects_fractional_po_count_as_not_an_integer(conn):
    # Act
    with pytest.raises(settings.SettingsRejected) as caught:
        _save(conn, kinds=[_kind(1, "탕약", "20", "120", "1.5")])

    # Assert
    assert [(e.field, e.reason) for e in caught.value.errors] == [
        ("kind_1_po_count", settings.REASON_NOT_AN_INTEGER)
    ]


def test_save_all_resets_path_to_app_default_with_none_but_rejects_empty_string(conn, tmp_path):
    # Arrange
    folder = tmp_path / "out"
    folder.mkdir()
    _save(conn, {"export_dir": str(folder)})
    assert settings.load_snapshot(conn).export_dir is not None

    # Act
    with pytest.raises(settings.SettingsRejected) as caught:
        _save(conn, {"export_dir": ""})
    empty_reason = caught.value.errors[0].reason
    still_saved = settings.load_snapshot(conn).export_dir
    _save(conn, {"export_dir": None})

    # Assert
    assert empty_reason == settings.REASON_EMPTY
    assert still_saved is not None
    assert settings.load_snapshot(conn).export_dir is None


def test_save_all_writes_backup_keep_and_keeps_other_boot_keys(conn, boot_settings):
    # Arrange
    boot_settings({"db_path": "x.db"})

    # Act
    _save(conn, boot={"backup_keep": "12"})

    # Assert
    assert config.backup_keep() == 12
    assert config._load_boot_settings()["db_path"] == "x.db"


def test_save_all_does_not_pin_an_unchanged_backup_keep(conn, boot_settings):
    """화면은 늘 보존 개수를 보낸다 — 바뀌지 않았으면 파일에 쓰지 않아 기본값을 계속 따른다."""
    # Arrange
    boot_settings({"db_path": "x.db"})
    current = str(config.backup_keep())

    # Act
    _save(conn, boot={"backup_keep": current})

    # Assert
    assert "backup_keep" not in config._load_boot_settings()


def test_save_all_removes_backup_dir_key_with_none_and_keeps_db_path(conn, boot_settings, tmp_path):
    # Arrange
    folder = tmp_path / "bak"
    folder.mkdir()
    boot_settings({"db_path": "x.db", "backup_dir": str(folder)})

    # Act
    _save(conn, boot={"backup_dir": None})

    # Assert
    data = config._load_boot_settings()
    assert "backup_dir" not in data
    assert data["db_path"] == "x.db"


def test_save_all_name_format_is_cleaned_before_saving(conn):
    # Act
    _save(conn, {"name_format": "  {날짜}_{이름}  "})

    # Assert
    assert settings.load_snapshot(conn).name_format == "{날짜}_{이름}"


@pytest.mark.parametrize(
    ("fmt", "reason"),
    [
        ("", settings.REASON_EMPTY),
        ("{이름}" + "가" * 100, settings.REASON_TOO_LONG),
        ("고정이름", settings.REASON_BAD_FORMAT),
        ("{이름}_{성별}", settings.REASON_BAD_FORMAT),
    ],
)
def test_save_all_rejects_bad_name_format(conn, fmt, reason):
    # Act
    with pytest.raises(settings.SettingsRejected) as caught:
        _save(conn, {"name_format": fmt})

    # Assert
    assert caught.value.errors[0].reason == reason


# 자동 업데이트(ADR-006 7-1)


def test_auto_update_defaults_on_and_turning_on_never_pins_the_key(conn, boot_settings):
    # Arrange
    boot_settings({"db_path": "x.db"})

    # Act
    _save(conn, boot={"auto_update": "1"})

    # Assert
    assert config.auto_update() is True
    assert "auto_update" not in config._load_boot_settings()


def test_turning_auto_update_off_writes_false_and_on_again_removes_key(conn, boot_settings):
    # Arrange
    boot_settings({"db_path": "x.db"})

    # Act
    _save(conn, boot={"auto_update": "0"})
    stored_off = config._load_boot_settings()["auto_update"]
    _save(conn, boot={"auto_update": "1"})

    # Assert
    assert stored_off is False
    assert "auto_update" not in config._load_boot_settings()
    assert config._load_boot_settings()["db_path"] == "x.db"


def test_invalid_auto_update_value_reads_off_and_is_rewritten_by_either_choice(conn, boot_settings):
    # Arrange — 손으로 고쳐 넣은 잘못된 값
    boot_settings({"auto_update": "yes"})
    view = settings.boot_view()

    # Act
    _save(conn, boot={"auto_update": "0"})

    # Assert
    assert view.auto_update is False and view.auto_update_invalid is True
    assert config._load_boot_settings()["auto_update"] is False
    assert not settings.boot_view().auto_update_invalid


@pytest.mark.parametrize("raw", ["", "true", "2"])
def test_auto_update_flag_rejects_other_text(conn, boot_settings, raw):
    with pytest.raises(settings.SettingsRejected) as caught:
        _save(conn, boot={"auto_update": raw})
    assert caught.value.errors[0].field == "auto_update"


def test_boot_view_hides_update_outside_windows_installer(boot_settings):
    view = settings.boot_view()
    assert view.update_supported is False and view.update_failed is False
