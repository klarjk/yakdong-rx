"""부트 설정 읽기와 경로 검증."""
from __future__ import annotations

import os
import sys
import zipfile
from pathlib import Path

import pytest

import yakdong_rx
from yakdong_rx import config


def _make_xlsx(path: Path, parts: tuple[str, ...]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for part in parts:
            archive.writestr(part, "<x/>")
    return path


# ── 부트 설정: 정상 경로 ─────────────────────────────────────────────────────


def test_boot_settings_fall_back_to_defaults_when_file_is_absent(boot_settings):
    # Arrange — 파일을 쓰지 않는다(= 첫 실행).

    # Act & Assert
    assert config.db_path() == config.APP_DIR / "prescriptions.db"
    assert config.backup_dir() == config.APP_DIR / "backups"
    assert config.port() is None  # 키 부재 = 임의 포트(ADR-002 4-2)
    assert config.backup_keep() == 30


def test_boot_settings_use_stored_values(boot_settings, tmp_path: Path):
    # Arrange
    boot_settings(
        {
            "db_path": str(tmp_path / "clinic.db"),
            "backup_dir": str(tmp_path / "backups"),
            "port": 9100,
            "backup_keep": 7,
        }
    )

    # Act & Assert
    assert config.db_path() == tmp_path / "clinic.db"
    assert config.backup_dir() == tmp_path / "backups"
    assert config.port() == 9100
    assert config.backup_keep() == 7


def test_missing_key_falls_back_while_sibling_keys_are_used(boot_settings, tmp_path: Path):
    """키 부재만 기본값이다 — 한 키가 없다고 다른 키까지 기본값이 되지 않는다."""
    # Arrange
    boot_settings({"port": 9200})

    # Act & Assert
    assert config.port() == 9200
    assert config.db_path() == config.APP_DIR / "prescriptions.db"


# ── 부트 설정: 경계 — 빈 값과 0은 부재가 아니라 잘못된 값이다 ────────────────


def test_empty_string_path_is_rejected_not_treated_as_missing(boot_settings):
    """`값 or 기본값`이었다면 빈 문자열이 조용히 기본 경로가 됐을 자리다."""
    # Arrange
    boot_settings({"db_path": "   "})

    # Act & Assert
    with pytest.raises(config.BootSettingsError):
        config.db_path()


def test_zero_port_is_rejected(boot_settings):
    # Arrange
    boot_settings({"port": 0})

    # Act & Assert
    with pytest.raises(config.BootSettingsError):
        config.port()


def test_zero_backup_keep_is_rejected_not_clamped(boot_settings):
    """0을 1로 끌어올리지 않는다 — 사용자가 넣은 값과 다른 값이 조용히 적용되면 안 된다."""
    # Arrange
    boot_settings({"backup_keep": 0})

    # Act & Assert
    with pytest.raises(config.BootSettingsError):
        config.backup_keep()


def test_boolean_is_not_accepted_as_integer(boot_settings):
    """파이썬에서 `True == 1`이라 그냥 두면 샌다."""
    # Arrange
    boot_settings({"backup_keep": True})

    # Act & Assert
    with pytest.raises(config.BootSettingsError):
        config.backup_keep()


def test_broken_boot_settings_file_is_rejected(boot_settings):
    """조용히 기본값으로 떨어지면 지정한 DB가 무시된 채 빈 DB가 새로 생긴다."""
    # Arrange
    boot_settings("{ this is not json")

    # Act & Assert
    with pytest.raises(config.BootSettingsError):
        config.db_path()


# ── 경로 검증: 폴더 ──────────────────────────────────────────────────────────


def test_validate_dir_accepts_writable_directory(tmp_path: Path):
    # Act
    result = config.validate_dir(tmp_path)

    # Assert
    assert result == tmp_path.resolve()


def test_validate_dir_rejects_missing_directory_without_creating_it(tmp_path: Path):
    # Arrange
    target = tmp_path / "오타난폴더"

    # Act
    with pytest.raises(config.PathValidationError):
        config.validate_dir(target)

    # Assert — 거절과 함께 **만들지 않았다**는 것이 이 테스트의 핵심이다.
    assert not target.exists()


def test_validate_dir_rejects_unwritable_directory(tmp_path: Path):
    # Arrange
    target = tmp_path / "readonly"
    target.mkdir()
    target.chmod(0o500)
    if os.access(target, os.W_OK):  # root로 돌면 권한 검사가 성립하지 않는다
        pytest.skip("쓰기 권한 검사가 통하지 않는 환경")

    # Act & Assert
    try:
        with pytest.raises(config.PathValidationError):
            config.validate_dir(target)
    finally:
        target.chmod(0o700)


def test_validate_dir_normalizes_relative_path_to_absolute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """상대경로는 서버를 어디서 띄웠는지에 따라 다른 곳을 가리킨다."""
    # Arrange
    (tmp_path / "exports").mkdir()
    monkeypatch.chdir(tmp_path)

    # Act
    result = config.validate_dir("exports")

    # Assert
    assert result.is_absolute()
    assert result == (tmp_path / "exports").resolve()


def test_validate_dir_rejects_file(tmp_path: Path):
    # Arrange
    target = tmp_path / "not-a-dir.txt"
    target.write_text("x", encoding="utf-8")

    # Act & Assert
    with pytest.raises(config.PathValidationError):
        config.validate_dir(target)


# ── 경로 검증: 서식 xlsx ─────────────────────────────────────────────────────


def test_validate_template_accepts_xlsx_with_required_parts(tmp_path: Path):
    # Arrange
    template = _make_xlsx(
        tmp_path / "처방전.xlsx", ("xl/workbook.xml", "xl/worksheets/sheet1.xml")
    )

    # Act
    result = config.validate_template_path(template)

    # Assert
    assert result == template.resolve()


def test_validate_template_rejects_file_that_is_not_a_zip(tmp_path: Path):
    """확장자만 보면 이름만 바꾼 파일이 통과하고, 그 사실은 발행 시점에야 드러난다."""
    # Arrange
    fake = tmp_path / "처방전.xlsx"
    fake.write_text("이건 그냥 글자다", encoding="utf-8")

    # Act & Assert
    with pytest.raises(config.PathValidationError):
        config.validate_template_path(fake)


def test_validate_template_rejects_zip_without_the_sheet(tmp_path: Path):
    # Arrange — zip으로는 열리지만 처방전 시트가 없다.
    archive = _make_xlsx(tmp_path / "빈파일.xlsx", ("docProps/app.xml",))

    # Act & Assert
    with pytest.raises(config.PathValidationError):
        config.validate_template_path(archive)


def test_validate_template_rejects_missing_file(tmp_path: Path):
    # Act & Assert
    with pytest.raises(config.PathValidationError):
        config.validate_template_path(tmp_path / "없는서식.xlsx")


# ── 경로 검증: DB 파일 자리 ──────────────────────────────────────────────────


def test_validate_db_path_accepts_absent_file_in_existing_folder(tmp_path: Path):
    """파일이 아직 없는 것은 정상 상태의 하나다(그 자리에 새 DB를 만든다)."""
    # Act
    result = config.validate_db_path(tmp_path / "rx.db")

    # Assert
    assert result == (tmp_path / "rx.db").resolve()


def test_validate_db_path_rejects_missing_parent_folder(tmp_path: Path):
    # Act & Assert
    with pytest.raises(config.PathValidationError):
        config.validate_db_path(tmp_path / "없는폴더" / "rx.db")


def test_validate_db_path_rejects_directory(tmp_path: Path):
    # Act & Assert
    with pytest.raises(config.PathValidationError):
        config.validate_db_path(tmp_path)


# ── 코드 상수 ────────────────────────────────────────────────────────────────


def test_host_is_pinned_to_loopback():
    """설정으로 빼는 순간 인증 없는 의무기록 화면이 외부에 열리는 경로가 생긴다."""
    assert config.HOST == "127.0.0.1"
    assert "*" not in config.ALLOWED_HOSTS


def test_resource_paths_live_inside_the_package_and_exist():
    """저장소 루트 의존이 다시 생기면 설치본에서 스키마·서식을 못 찾는다(ADR-002 6-3)."""
    # Arrange
    package_dir = Path(yakdong_rx.__file__).resolve().parent

    # Act & Assert
    for resource in (config.SCHEMA_PATH, config.BUNDLED_TEMPLATE_PATH, *config.BUILTIN_FORMULA_FILES):
        assert resource.is_relative_to(package_dir)
        assert resource.is_file()


# ── 자료 폴더·개발 토큰: 설치본 여부와 플랫폼 분기 ───────────────────────────


def test_app_dir_uses_home_override_when_not_frozen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # Arrange
    monkeypatch.setattr(config, "FROZEN", False)
    monkeypatch.setenv("YAKDONG_RX_HOME", str(tmp_path / "dev-home"))

    # Act & Assert
    assert config._resolve_app_dir() == tmp_path / "dev-home"


def test_app_dir_ignores_home_override_when_frozen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """설치본에서 환경 변수 하나로 DB 위치가 바뀌면 안 된다."""
    # Arrange
    monkeypatch.setattr(config, "FROZEN", True)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    monkeypatch.setenv("YAKDONG_RX_HOME", str(tmp_path / "dev-home"))

    # Act & Assert
    assert config._resolve_app_dir() == tmp_path / "home" / ".yakdong-rx"


def test_installed_app_dir_on_windows_is_under_localappdata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """설치본 자료 폴더 자리는 바뀌지 않는다 — 설치기와 기존 사용자 자료가 이 자리에 걸려 있다."""
    # Arrange
    monkeypatch.setattr(config, "FROZEN", True)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))

    # Act & Assert
    assert config._resolve_app_dir() == tmp_path / "local" / "yakdong-rx"


def test_unbundled_app_dir_on_windows_gets_dev_suffix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # Arrange
    monkeypatch.setattr(config, "FROZEN", False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.delenv("YAKDONG_RX_HOME", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))

    # Act & Assert
    assert config._resolve_app_dir() == tmp_path / "local" / "yakdong-rx-dev"


def test_app_dir_on_windows_without_localappdata_raises_instead_of_falling_to_home(
    monkeypatch: pytest.MonkeyPatch,
):
    """홈 폴더로 조용히 떨어지면 다른 자리에 빈 DB가 생긴다."""
    # Arrange
    monkeypatch.setattr(config, "FROZEN", False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.delenv("YAKDONG_RX_HOME", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)

    # Act & Assert
    with pytest.raises(KeyError):
        config._resolve_app_dir()


def test_unbundled_app_dir_on_mac_never_defaults_to_the_real_data_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """제작자 맥에는 실사용 자료가 있다 — 개발 실행·시험의 기본값이 그 폴더면 사고다(ADR-004 8-6)."""
    # Arrange
    monkeypatch.setattr(config, "FROZEN", False)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.delenv("YAKDONG_RX_HOME", raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))

    # Act & Assert
    assert config._resolve_app_dir() == tmp_path / "home" / ".yakdong-rx-dev"


def test_dev_token_returns_env_value_when_not_frozen(monkeypatch: pytest.MonkeyPatch):
    # Arrange
    monkeypatch.setattr(config, "FROZEN", False)
    monkeypatch.setenv("YAKDONG_RX_DEV_TOKEN", "test-token")

    # Act & Assert
    assert config.dev_token() == "test-token"


def test_dev_token_treats_empty_string_as_none(monkeypatch: pytest.MonkeyPatch):
    # Arrange
    monkeypatch.setattr(config, "FROZEN", False)
    monkeypatch.setenv("YAKDONG_RX_DEV_TOKEN", "")

    # Act & Assert
    assert config.dev_token() is None


def test_dev_token_is_none_when_frozen_even_if_env_is_set(monkeypatch: pytest.MonkeyPatch):
    """설치본의 토큰은 환경 변수로 바꿀 수 없다."""
    # Arrange
    monkeypatch.setattr(config, "FROZEN", True)
    monkeypatch.setenv("YAKDONG_RX_DEV_TOKEN", "test-token")

    # Act & Assert
    assert config.dev_token() is None


def test_no_herb_alias_path_constant():
    """이명 자료를 싣지 않기로 확정됐다 — 없는 파일을 가리키는 상수를 만들지 않는다."""
    assert not [name for name in dir(config) if "ALIAS" in name.upper()]
