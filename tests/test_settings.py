"""앱 설정 — 스냅샷 읽기와 검증표를 지난 저장."""
from __future__ import annotations

import ast
import zipfile
from pathlib import Path

import pytest

from yakdong_rx import settings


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


def test_module_holds_no_numeric_literals_other_than_the_range_bound():
    """스키마 `DEFAULT`의 숫자가 코드에 다시 적혀 있으면 `or 기본값`의 재료가 생긴다.

    코드에 남는 숫자는 환산 1돈의 하한 `0.0` 하나뿐이다 — 그것은 기본값이 아니라
    **범위 경계**다(`or`가 아니라 범위 검증으로 막는다는 결정의 산물).
    """
    tree = ast.parse(Path(settings.__file__).read_text(encoding="utf-8"))
    numbers = {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, (int, float))
        and not isinstance(node.value, bool)  # `frozen=True` 같은 데코레이터 인자
    }
    assert numbers == {0.0}
