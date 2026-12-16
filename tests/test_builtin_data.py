"""기본 서식 자료 파일 시험 — ADR-008 결정 9.

`config.BUILTIN_FORMULA_FILES`의 실제 파일마다 형식·정규화 멱등·내용 규칙·적재 왕복을 확인한다.
목록이 비어 있는 동안은 건너뛴다. 검사 함수가 맞는지는 가짜 파일로 자기 점검한다.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from yakdong_rx import builtinformula, config, db, formulary, numfmt, rules, textnorm

# 모듈을 읽을 때 원래 목록을 잡는다 — autouse 픽스처가 시험마다 목록을 비운다.
_FILES = config.BUILTIN_FORMULA_FILES

_HEAD_KEYS = {"format", "book", "source", "data_version"}
_BOOKS = {"동의보감", "동의수세보원", "상한금궤"}
_MAX_HERBS = 30
_HANJA = re.compile("[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")

real_files = pytest.mark.parametrize(
    "path",
    [pytest.param(p, id=p.name) for p in _FILES] or [pytest.param(None, marks=pytest.mark.skip(reason="자료 파일 없음"))],
)


# ── 검사 함수(위반이면 AssertionError) ─────────────────────────────────────


def _formulas(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data) == _HEAD_KEYS | {"formulas"}, "머리 칸"
    return data["formulas"]


def check_shape(path: Path) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data) == _HEAD_KEYS | {"formulas"}, "머리 칸 집합"
    assert data["format"] == 1
    assert data["book"] in _BOOKS
    for f in data["formulas"]:
        assert set(f) == {"name", "items"}, "처방 칸 집합"
        for it in f["items"]:
            assert set(it) == {"herb", "processing", "don"}, "약재 칸 집합"


def check_canonical(path: Path) -> None:
    raw = path.read_bytes().decode("utf-8")
    data = json.loads(raw)
    assert raw == json.dumps(data, ensure_ascii=False, indent=1) + "\n", "정규형 직렬화"


def check_normalized(path: Path) -> None:
    for f in _formulas(path):
        assert textnorm.clean(f["name"]) == f["name"]
        for it in f["items"]:
            assert textnorm.clean(it["herb"]) == it["herb"]
            assert textnorm.clean(it["processing"]) == it["processing"]
            don = it["don"]
            assert don is None or numfmt.format_exact(rules.parse_number(don)) == don, don


def check_content(path: Path) -> None:
    seen: set[tuple] = set()
    for f in _formulas(path):
        name = f["name"]
        assert name and len(name) <= rules.MAX_SHORT_TEXT
        assert not _HANJA.search(name), f"한자 처방명 {name!r}"
        assert 1 <= len(f["items"]) <= _MAX_HERBS, f"약재 수 {name!r}"
        for it in f["items"]:
            assert it["herb"]
            assert len(it["herb"]) <= rules.MAX_SHORT_TEXT
            assert len(it["processing"]) <= rules.MAX_SHORT_TEXT
        key = (name, tuple((i["herb"], i["processing"], i["don"]) for i in f["items"]))
        assert key not in seen, f"완전 중복 {name!r}"
        seen.add(key)


def check_roundtrip(files: tuple[Path, ...], work_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "BUILTIN_FORMULA_FILES", tuple(files))
    db_file = work_dir / "roundtrip.db"
    db.open_or_die(db_file)
    assert builtinformula.sync(db_file) is True
    with db.connect(db_file) as conn:
        for path in files:
            data = json.loads(path.read_text(encoding="utf-8"))
            taken: dict[str, int] = {}
            for f in data["formulas"]:
                found = [
                    s
                    for s in formulary.search_templates(conn, f["name"], limit=100000)
                    if s.formula_name == f["name"] and s.formula_source == data["book"]
                ]
                nth = taken.get(f["name"], 0)
                taken[f["name"]] = nth + 1
                applied = formulary.applied_template(conn, found[nth].id)  # 동명은 id순 = 파일 순
                assert applied.formula_name == f["name"]
                assert applied.formula_source == data["book"]
                assert [(i.herb_name, i.processing, i.don) for i in applied.items] == [
                    (it["herb"], it["processing"], it["don"]) for it in f["items"]
                ]
                for value in (applied.chub_count, applied.dose_cc, applied.po_count, applied.don_to_gram, applied.caution_tags):
                    assert value is None


# ── 실제 자료 파일 ──────────────────────────────────────────────────────────


@real_files
def test_data_file_has_exact_format(path):
    check_shape(path)
    check_canonical(path)


@real_files
def test_data_file_is_normalized_and_idempotent(path):
    check_normalized(path)


@real_files
def test_data_file_content_rules(path):
    check_content(path)


@real_files
def test_data_file_loads_and_reads_back_same(path, tmp_path, monkeypatch):
    check_roundtrip(_FILES, tmp_path, monkeypatch)


@pytest.mark.skipif(not _FILES, reason="자료 파일 없음")
def test_each_data_file_has_a_distinct_book():
    books = [json.loads(p.read_text(encoding="utf-8"))["book"] for p in _FILES]
    assert len(books) == len(set(books))


# ── 자기 점검: 검사 함수가 좋은 파일은 통과시키고 나쁜 파일은 잡는가 ─────────────


def _write(path: Path, formulas: list[dict], *, head_extra: dict | None = None, book: str = "동의보감") -> Path:
    data = {"format": 1, "book": book, "source": "가짜 출처", "data_version": "2026-01-01", **(head_extra or {})}
    data["formulas"] = formulas
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return path


def _good_formulas() -> list[dict]:
    return [
        {"name": "가짜처방갑", "items": [{"herb": "가짜약재가", "processing": "가짜법제", "don": "1.5"}, {"herb": "가짜약재나", "processing": "", "don": None}]},
        {"name": "가짜처방을", "items": [{"herb": "가짜약재가", "processing": "", "don": "3"}]},
    ]


ALL_CHECKS = (check_shape, check_canonical, check_normalized, check_content)


def test_checks_pass_on_a_good_fake_file(tmp_path, monkeypatch):
    path = _write(tmp_path / "good.json", _good_formulas())

    for check in ALL_CHECKS:
        check(path)
    check_roundtrip((path,), tmp_path, monkeypatch)


def test_checks_reject_forbidden_column_and_hanja_name(tmp_path):
    forbidden = _good_formulas()
    forbidden[0]["items"][0]["chub_count"] = "2"
    hanja = _good_formulas()
    hanja[0]["name"] = "加味처방"

    with pytest.raises(AssertionError):
        check_shape(_write(tmp_path / "forbidden.json", forbidden))
    with pytest.raises(AssertionError):
        check_content(_write(tmp_path / "hanja.json", hanja))


def test_checks_reject_non_canonical_don_too_many_herbs_and_duplicates(tmp_path):
    bad_don = _good_formulas()
    bad_don[0]["items"][0]["don"] = "1.50"
    many = [{"name": "가짜처방갑", "items": [{"herb": f"가짜약재{n}", "processing": "", "don": "1"} for n in range(31)]}]
    dup = _good_formulas() + _good_formulas()[:1]
    spaced = tmp_path / "spaced.json"
    spaced.write_text(json.dumps({"format": 1}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    with pytest.raises(AssertionError):
        check_normalized(_write(tmp_path / "don.json", bad_don))
    with pytest.raises(AssertionError):
        check_content(_write(tmp_path / "many.json", many))
    with pytest.raises(AssertionError):
        check_content(_write(tmp_path / "dup.json", dup))
    with pytest.raises(AssertionError):
        check_canonical(spaced)


def test_data_files_are_pinned_to_lf_line_endings_for_windows_checkout():
    # 윈도우 빌드 러너는 체크아웃 때 줄 끝을 CRLF로 바꾼다 — 정규형 바이트 단언(check_canonical)이 실패하고
    # 지문도 맥과 달라진다. 자료 폴더는 저장소 설정으로 LF에 고정한다(ADR-008 미룬 방어를 되살림).
    root = Path(__file__).resolve().parents[1]
    attributes = (root / ".gitattributes").read_text(encoding="utf-8") if (root / ".gitattributes").exists() else ""
    assert "src/yakdong_rx/resources/builtin_formulas/*.json text eol=lf" in attributes.splitlines()
