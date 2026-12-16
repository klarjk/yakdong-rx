"""소개 웹페이지(011-N8) — 묶기와 게시 전 지켜야 할 약속(사양서 대조 항목 2·7·10, 계획서 전 노드 공통)."""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("build_site", ROOT / "tools" / "build_site.py")
build_site = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_site)

HTML = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
CSS = (ROOT / "site" / "style.css").read_text(encoding="utf-8")
LIVE_HTML = re.sub(r"<!--.*?-->", "", HTML, flags=re.S)  # 게시되어 보이는 부분


def test_build_copies_every_referenced_file(tmp_path):
    out = tmp_path / "_site"
    assert build_site.build(out) == []
    assert (out / "fonts" / "PretendardVariable.woff2").is_file()
    assert (out / "img" / "prescription.png").is_file()


def test_build_reports_missing_reference(tmp_path, monkeypatch):
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text('<img src="img/none.png">', encoding="utf-8")
    (site / "style.css").write_text("", encoding="utf-8")
    monkeypatch.setattr(build_site, "SITE", site)
    monkeypatch.setattr(build_site, "COPIES", {})
    assert build_site.build(tmp_path / "out") == ["index.html: img/none.png"]


@pytest.mark.parametrize("where", [".", "site", "site/x", "tools"])
def test_build_refuses_source_folders(where):
    with pytest.raises(ValueError):
        build_site.build(ROOT / where if where != "." else ROOT)
    assert (ROOT / "site" / "index.html").is_file()


def test_page_loads_nothing_from_outside():
    # 스크립트·바깥 글꼴·바깥 그림·바깥 스타일 0건 — 바깥 주소는 누르는 링크(<a href>)로만 둔다
    assert "<script" not in HTML.lower()
    for text in (LIVE_HTML, CSS):
        assert not re.search(r"""(?:src|srcset)=["']?(?:https?:)?//""", text)
        assert not re.search(r"""url\(["']?(?:https?:)?//""", text)
        assert not re.search(r"@import", text)
    for tag in re.findall(r"<link\b[^>]*>", LIVE_HTML):
        assert not re.search(r"""href=["']?(?:https?:)?//""", tag), tag


DIRECT_SETUP_URL = "https://github.com/klarjk/yakdong-rx/releases/latest/download/yakdong-rx-setup.exe"


def test_single_download_button_starts_latest_setup_download():
    buttons = re.findall(r'<a class="btn" href="([^"]+)"', LIVE_HTML)
    downloads = [b for b in buttons if not b.startswith("mailto:")]
    assert downloads == [DIRECT_SETUP_URL]


def test_every_release_carries_the_fixed_name_setup_the_button_points_to():
    # 단추의 고정 주소는 게시 빌드가 판마다 같은 이름의 설치 파일 사본을 올려야만 살아 있다.
    workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "windows-build.yml").read_text(encoding="utf-8")
    publish = workflow[workflow.index("Create draft release"):]
    assert 'cp "$setup" out/yakdong-rx-setup.exe' in publish
    create = publish[publish.index("gh release create"):publish.index('echo "draft')]
    assert "out/yakdong-rx-setup.exe" in create


def test_page_has_no_version_number():
    assert not re.search(r"\bv?\d+\.\d+\.\d+\b", LIVE_HTML)
    assert not re.search(r"\bv\d+(?:\.\d+)*\b", LIVE_HTML)


@pytest.mark.parametrize(
    "phrase",
    ["안전합니다", "준수", "처방 추천", "인증", "전자차트", "EMR", "떠나지 않", "서식 그대로", "엑셀 서식", "쓰던 서식", "자동 발급"],
)
def test_page_avoids_forbidden_wording(phrase):
    # legal-positioning.md ④. 면책의 「처방을 추천하거나 … 기능은 없고」는 낱말이 달라 걸리지 않는다
    assert phrase not in LIVE_HTML


def test_data_section_keeps_version_scope_and_update_exception_together():
    section = LIVE_HTML.split('id="data"', 1)[1].split("</section>", 1)[0]
    assert "이 판 기준" in section
    assert "새 판이 나왔는지 확인" in section
    assert "끄면 접속하지 않습니다" in section


def test_patient_info_notice_comes_before_report_channels():
    section = LIVE_HTML.split('id="report"', 1)[1].split("</section>", 1)[0]
    assert section.index("환자 정보를 가려") < section.index('class="chan')


def test_google_form_card_is_first_channel_with_real_address():
    # 주소 없이 게시하지 않는다(사양서) — 계정 없는 창구가 첫 칸이고, 두 칸이라 one 클래스가 없다
    section = LIVE_HTML.split('id="report"', 1)[1].split("</section>", 1)[0]
    hrefs = re.findall(r'<a href="([^"]+)"', section)
    assert re.fullmatch(r"https://(?:forms\.gle|docs\.google\.com/forms)/\S+", hrefs[0])
    assert "github.com" in hrefs[1]
    assert '<div class="chan">' in section and "chan one" not in section
    assert "구글-폼-주소" not in HTML


def test_pages_workflow_runs_only_by_hand():
    wf = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    on_block = wf.split("\non:", 1)[1].split("\npermissions:", 1)[0]
    assert "workflow_dispatch" in on_block
    assert "push" not in on_block and "schedule" not in on_block
    top = wf.split("\njobs:", 1)[0]
    assert "permissions:\n  contents: read" in top
    assert "persist-credentials: false" in wf
    assert re.search(r"deploy:.*?permissions:\s*\n\s*pages: write\n\s*id-token: write", wf, re.S)
    build_job = wf.split("\n  build:", 1)[1].split("\n  deploy:", 1)[0]
    assert "permissions:" not in build_job  # 빌드 작업은 최상위 읽기 권한만
    for uses in re.findall(r"uses:\s*(\S+)", wf):
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", uses), uses


def test_pages_build_pins_runner_image_with_patch_pinned_python():
    # 판 끝자리까지 고정한 파이썬은 움직이는 ubuntu-latest 이미지에 그 판의 빌드가 없으면 받지 못한다
    # (2026-11-29 Ubuntu 26.04로 바뀐 뒤 3.12.10을 못 찾아 게시 빌드 실패, 011-N17).
    wf = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    build_job = wf.split("\n  build:", 1)[1].split("\n  deploy:", 1)[0]
    assert re.search(r'python-version:\s*"3\.12\.\d+"', build_job)
    assert re.search(r"runs-on:\s*ubuntu-\d+\.\d+", build_job)
