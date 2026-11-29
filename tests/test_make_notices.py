"""제3자 라이선스 고지 생성기(011-N7) — 가짜 site·가짜 화면 부품 폴더로 만들기 규칙을 확인한다. 가짜 값만 쓴다."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_TOOLS = Path(__file__).resolve().parent.parent / "tools"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, _TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


tool = _load("make_notices")


def _add_dist(site: Path, name: str, version: str, license_text: str | None, top: str | None = None) -> None:
    info = site / f"{name.replace('-', '_')}-{version}.dist-info"
    info.mkdir(parents=True)
    meta = f"Metadata-Version: 2.4\nName: {name}\nVersion: {version}\nLicense-Expression: MIT\n"
    record = ["METADATA,,"]
    if license_text is not None:
        (info / "licenses").mkdir()
        (info / "licenses" / "LICENSE").write_text(license_text, encoding="utf-8")
        meta += "License-File: LICENSE\n"
        record.append(f"{info.name}/licenses/LICENSE,,")
    (info / "METADATA").write_text(meta, encoding="utf-8")
    if top:
        (site / top).mkdir(exist_ok=True)
        (site / top / "__init__.py").write_text("", encoding="utf-8")
        record.append(f"{top}/__init__.py,,")
    (info / "RECORD").write_text("\n".join(record) + "\n", encoding="utf-8")


def _add_node(frontend: Path, key: str, version: str, license_text: str | None) -> None:
    folder = frontend / key
    folder.mkdir(parents=True)
    (folder / "package.json").write_text(f'{{"version": "{version}"}}', encoding="utf-8")
    if license_text is not None:
        (folder / "LICENSE").write_text(license_text, encoding="utf-8")


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(tool, "TOOL_DISTS", ())
    site = tmp_path / "site"
    site.mkdir()
    fragments = tmp_path / "조각"
    fragments.mkdir()
    for name in ("proxy-tools.txt", *tool.STANDALONE):
        (fragments / name).write_text(f"조각 원문 {name}", encoding="utf-8")
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    py_license = tmp_path / "PY_LICENSE.txt"
    py_license.write_text("가짜 파이썬 원문", encoding="utf-8")
    app_license = tmp_path / "LICENSE"
    app_license.write_text("가짜 앱 원문", encoding="utf-8")
    pretendard = tmp_path / "Pretendard-OFL.txt"
    pretendard.write_text("가짜 글꼴 원문", encoding="utf-8")
    _add_dist(site, "fakea", "1.0.0", "FAKEA 원문 홍길동", top="fakea")
    _add_node(frontend, "node_modules/leftpad", "2.0.0", "LEFTPAD 원문")
    _write_lock(frontend, {"node_modules/leftpad": {"version": "2.0.0", "license": "MIT"}})

    def make(requirements="fakea==1.0.0\n", modules="yakdong_rx\nfakea\nos\n"):
        return tool.build(
            requirements, modules, py_license,
            path=[str(site)], fragments=fragments, frontend=frontend,
            app_license=app_license, pretendard=pretendard,
        )

    return {"site": site, "fragments": fragments, "frontend": frontend, "make": make,
            "py_license": py_license, "app_license": app_license, "pretendard": pretendard}


def _write_lock(frontend: Path, packages: dict) -> None:
    import json

    (frontend / "package-lock.json").write_text(json.dumps({"packages": {"": {}, **packages}}), encoding="utf-8")


def test_notice_contains_python_and_frontend_texts_and_summary_lines(env):
    text = env["make"]()

    assert "FAKEA 원문 홍길동" in text
    assert "LEFTPAD 원문" in text
    assert "  fakea 1.0.0 — MIT" in text
    assert "  leftpad 2.0.0 — MIT" in text
    assert "가짜 파이썬 원문" in text and "가짜 앱 원문" in text and "가짜 글꼴 원문" in text


def test_requirement_line_for_another_machine_is_skipped(env):
    text = env["make"](requirements="fakea==1.0.0\nfakeb==9.9.9 ; sys_platform == 'nonexistent'\n")

    assert "fakeb" not in text


def test_locked_version_differing_from_installed_raises(env):
    with pytest.raises(tool.NoticeError, match="잠금 판 2.0.0"):
        env["make"](requirements="fakea==2.0.0\n")


def test_dist_without_license_text_raises(env):
    _add_dist(env["site"], "nolicense", "1.0.0", None)

    with pytest.raises(tool.NoticeError, match="원문을 찾지 못했습니다"):
        env["make"](requirements="fakea==1.0.0\nnolicense==1.0.0\n")


def test_replacement_dist_uses_fragment_instead_of_wheel_text(env):
    _add_dist(env["site"], "proxy-tools", "0.1.0", None)

    text = env["make"](requirements="fakea==1.0.0\nproxy-tools==0.1.0\n")

    assert "조각 원문 proxy-tools.txt" in text


def test_bundled_dist_outside_closure_is_added_with_discovery_note(env):
    _add_dist(env["site"], "extradist", "3.0.0", "EXTRA 원문", top="bundledextra")

    text = env["make"](modules="yakdong_rx\nfakea\nbundledextra.sub\nos\n")

    assert "EXTRA 원문" in text
    assert "묶음 분석에서 발견" in text


def test_frontend_dev_entries_are_left_out(env):
    _write_lock(env["frontend"], {
        "node_modules/leftpad": {"version": "2.0.0", "license": "MIT"},
        "node_modules/devtool": {"version": "1.0.0", "dev": True},
        "node_modules/optdev": {"version": "1.0.0", "devOptional": True},
    })

    text = env["make"]()

    assert "devtool" not in text and "optdev" not in text
    assert "leftpad" in text


def test_main_writes_no_file_when_a_license_text_is_missing(env, tmp_path, monkeypatch, capsys):
    _add_dist(env["site"], "nolicense", "1.0.0", None)
    reqs = tmp_path / "req.txt"
    reqs.write_text("fakea==1.0.0\nnolicense==1.0.0\n", encoding="utf-8")
    mods = tmp_path / "mods.txt"
    mods.write_text("yakdong_rx\nfakea\n", encoding="utf-8")
    out = tmp_path / "out" / "NOTICES.txt"
    original = tool.build
    monkeypatch.setattr(tool, "python_license_path", lambda: env["py_license"])
    monkeypatch.setattr(
        tool, "build",
        lambda r, m, p: original(
            r, m, p, path=[str(env["site"])], fragments=env["fragments"], frontend=env["frontend"],
            app_license=env["app_license"], pretendard=env["pretendard"],
        ),
    )

    code = tool.main(["--requirements", str(reqs), "--bundle-modules", str(mods), "--out", str(out)])

    assert code == 1
    assert not out.exists()
    assert "nolicense" in capsys.readouterr().err


def test_repository_fragments_named_by_the_tool_all_exist():
    names = {n for group in tool.SUPPLEMENTS.values() for n in group} | set(tool.REPLACEMENTS.values()) | set(tool.STANDALONE)

    missing = sorted(n for n in names if not (tool.FRAGMENTS / n).is_file())

    assert missing == []


def test_real_uv_export_shape_keeps_pins_and_skips_comments_and_foreign_markers(env):
    # Arrange — uv export 출력 모양 그대로(머리 주석, 들여쓴 via 줄, 마커 줄)
    _add_dist(env["site"], "fakeb", "2.1.0", "FAKEB 원문")
    export = (
        "# This file was autogenerated by uv via the following command:\n"
        "#    uv export --locked --no-dev --extra desktop --no-emit-project --no-hashes --format requirements-txt\n"
        "fakea==1.0.0\n"
        "    # via yakdong-rx\n"
        "fakeb==2.1.0 ; sys_platform != 'nonexistent'\n"
        "    # via\n"
        "    #   fakea\n"
        "fakec==3.0.0 ; sys_platform == 'nonexistent'\n"
        "    # via fakea\n"
    )

    # Act
    pins = tool.runtime_requirements(export)

    # Assert
    assert pins == [("fakea", "1.0.0"), ("fakeb", "2.1.0")]


def test_module_listing_without_the_app_itself_is_rejected(env):
    with pytest.raises(tool.NoticeError, match="yakdong_rx"):
        env["make"](modules="fakea\nos\n")


def test_supplement_fragments_follow_the_wheel_text(env, monkeypatch):
    # Arrange
    (env["fragments"] / "보탬.txt").write_text("보탬 조각 원문", encoding="utf-8")
    monkeypatch.setattr(tool, "SUPPLEMENTS", {"fakea": ("보탬.txt",)})

    # Act
    text = env["make"]()

    # Assert
    assert text.index("FAKEA 원문 홍길동") < text.index("보탬 조각 원문")


def test_wheel_sbom_components_are_listed_with_their_licenses(env):
    # Arrange
    import json

    info = next(env["site"].glob("fakea-*.dist-info"))
    (info / "sboms").mkdir()
    (info / "sboms" / "fakea.cyclonedx.json").write_text(json.dumps({"components": [
        {"name": "crate-one", "version": "0.1.0", "licenses": [{"expression": "MIT OR Apache-2.0"}]},
        {"name": "crate-two", "version": "1.2.3", "licenses": [{"license": {"id": "BSD-3-Clause"}}]},
    ]}), encoding="utf-8")
    record = info / "RECORD"
    record.write_text(record.read_text(encoding="utf-8") + f"{info.name}/sboms/fakea.cyclonedx.json,,\n", encoding="utf-8")

    # Act
    text = env["make"]()

    # Assert
    assert "crate-one 0.1.0 — MIT OR Apache-2.0" in text
    assert "crate-two 1.2.3 — BSD-3-Clause" in text


def test_old_wheel_without_license_file_field_falls_back_to_named_files(env):
    # Arrange — License-File 칸 없이 dist-info 바로 아래 LICENSE.txt만 있는 옛 휠
    info = env["site"] / "oldwheel-0.5.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: oldwheel\nVersion: 0.5.0\nLicense: BSD\n", encoding="utf-8")
    (info / "LICENSE.txt").write_text("OLDWHEEL 원문", encoding="utf-8")
    (info / "RECORD").write_text(f"{info.name}/METADATA,,\n{info.name}/LICENSE.txt,,\n", encoding="utf-8")

    # Act
    text = env["make"](requirements="fakea==1.0.0\noldwheel==0.5.0\n")

    # Assert
    assert "OLDWHEEL 원문" in text
    assert "  oldwheel 0.5.0 — BSD" in text
