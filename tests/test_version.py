"""판 번호는 `pyproject.toml` 하나가 기준이다 — 앱 안의 `__version__`이 따라오는지 본다."""
import tomllib
from pathlib import Path

import yakdong_rx

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def test_package_version_matches_pyproject():
    # Arrange
    expected = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["version"]

    # Act
    actual = yakdong_rx.__version__

    # Assert
    assert actual == expected, "판을 올릴 때는 `uv version --bump …` 뒤 src/yakdong_rx/__init__.py도 같이 고친다"
