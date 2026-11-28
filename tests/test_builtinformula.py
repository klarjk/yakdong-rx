"""기본 서식 적재 장치 시험 — ADR-008 결정 2·3·4·8·10.

가짜 자료 파일(tmp_path)과 가짜 처방명만 쓴다. 실제 자료 파일은 `test_builtin_data.py`가 맡는다.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from yakdong_rx import app as app_module
from yakdong_rx import builtinformula, config, db, formulary

TOKEN = "test-token-0123456789"


def item(herb: str, don: str | None = "1.5", processing: str = "") -> dict:
    return {"herb": herb, "processing": processing, "don": don}


def book_file(directory: Path, name: str, formulas: list[dict], book: str = "동의보감") -> Path:
    """형식 판 1 정규형 직렬화로 가짜 자료 파일을 쓴다."""
    data = {"format": 1, "book": book, "source": "가짜 출처", "data_version": "2026-01-01", "formulas": formulas}
    path = directory / name
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


def formula(name: str, *items: dict) -> dict:
    return {"name": name, "items": list(items) or [item("가짜약재")]}


@pytest.fixture
def db_file(tmp_path: Path) -> Path:
    path = tmp_path / "rx.db"
    db.open_or_die(path)
    return path


@pytest.fixture
def use_files(monkeypatch: pytest.MonkeyPatch):
    def set_files(*paths: Path) -> None:
        monkeypatch.setattr(config, "BUILTIN_FORMULA_FILES", tuple(paths))

    return set_files


def names(db_file: Path) -> list[str]:
    with db.connect(db_file) as conn:
        return [r["formula_name"] for r in conn.execute("SELECT formula_name FROM formula_template ORDER BY id")]


def ids(db_file: Path) -> list[int]:
    with db.connect(db_file) as conn:
        return [r["id"] for r in conn.execute("SELECT id FROM formula_template ORDER BY id")]


def stored_fingerprint(db_file: Path) -> str:
    with db.connect(db_file) as conn:
        return conn.execute("SELECT fingerprint FROM builtin_formula_state WHERE id = 1").fetchone()[0]


# ── 지문·갈아끼움 ────────────────────────────────────────────────────────────


def test_first_sync_loads_rows_and_records_fingerprint(tmp_path, db_file, use_files):
    path = book_file(tmp_path, "a.json", [formula("가짜처방갑"), formula("가짜처방을")])
    use_files(path)

    changed = builtinformula.sync(db_file)

    assert changed is True
    assert names(db_file) == ["가짜처방갑", "가짜처방을"]
    assert stored_fingerprint(db_file) == builtinformula.fingerprint([path])


def test_same_fingerprint_writes_nothing(tmp_path, db_file, use_files):
    use_files(book_file(tmp_path, "a.json", [formula("가짜처방갑"), formula("가짜처방을")]))
    builtinformula.sync(db_file)
    before = ids(db_file)

    second = builtinformula.sync(db_file)

    assert second is False
    assert ids(db_file) == before


def test_changed_fingerprint_replaces_old_rows_with_new_ones(tmp_path, db_file, use_files):
    path = book_file(tmp_path, "a.json", [formula("가짜처방갑"), formula("가짜처방을")], book="동의보감")
    use_files(path)
    builtinformula.sync(db_file)
    book_file(tmp_path, "a.json", [formula("가짜처방병")], book="동의수세보원")

    changed = builtinformula.sync(db_file)

    assert changed is True
    assert names(db_file) == ["가짜처방병"]
    with db.connect(db_file) as conn:
        assert [r[0] for r in conn.execute("SELECT formula_source FROM formula_template")] == ["동의수세보원"]
        # 옛 처방의 약재 행이 남지 않는다(CASCADE) — 새 처방 약재 1줄뿐.
        assert conn.execute("SELECT COUNT(*) FROM formula_template_item").fetchone()[0] == 1
    assert stored_fingerprint(db_file) == builtinformula.fingerprint([path])


def test_failure_inside_transaction_keeps_rows_and_fingerprint(tmp_path, db_file, use_files):
    path = book_file(tmp_path, "a.json", [formula("가짜처방갑")])
    use_files(path)
    builtinformula.sync(db_file)
    old_fp, old_ids = stored_fingerprint(db_file), ids(db_file)
    # 둘째 처방 약재를 넣는 순간 실패하게 한다 — 첫 처방 삽입·옛 행 삭제가 이미 끝난 뒤의 실패다.
    with db.connect(db_file) as conn:
        conn.execute(
            "CREATE TRIGGER fail_item BEFORE INSERT ON formula_template_item WHEN NEW.herb_name = '가짜실패약' "
            "BEGIN SELECT RAISE(ABORT, 'boom'); END"
        )
        conn.commit()
    book_file(tmp_path, "a.json", [formula("가짜처방병"), formula("가짜처방정", item("가짜실패약"))])

    changed = builtinformula.sync(db_file)  # 예외를 올리지 않는다

    assert changed is False
    assert names(db_file) == ["가짜처방갑"]
    assert ids(db_file) == old_ids
    assert stored_fingerprint(db_file) == old_fp


def test_unreadable_data_keeps_rows_and_fingerprint(tmp_path, db_file, use_files):
    path = book_file(tmp_path, "a.json", [formula("가짜처방갑")])
    use_files(path)
    builtinformula.sync(db_file)
    old_fp = stored_fingerprint(db_file)
    path.write_text("{ 깨진 json", encoding="utf-8")

    changed = builtinformula.sync(db_file)

    assert changed is False
    assert names(db_file) == ["가짜처방갑"]
    assert stored_fingerprint(db_file) == old_fp


def test_empty_list_with_empty_fingerprint_writes_nothing(db_file, use_files):
    use_files()
    with db.connect(db_file) as conn:  # 시험이 직접 넣은 가짜 행은 그대로여야 한다
        conn.execute("INSERT INTO formula_template (formula_name) VALUES ('가짜직접행')")
        conn.commit()

    changed = builtinformula.sync(db_file)

    assert changed is False
    assert names(db_file) == ["가짜직접행"]
    assert builtinformula.fingerprint([]) == ""


def test_empty_list_replaces_rows_when_db_holds_a_fingerprint(tmp_path, db_file, use_files):
    use_files(book_file(tmp_path, "a.json", [formula("가짜처방갑")]))
    builtinformula.sync(db_file)
    use_files()

    changed = builtinformula.sync(db_file)

    assert changed is True
    assert names(db_file) == []
    assert stored_fingerprint(db_file) == ""


def test_restored_db_with_other_fingerprint_is_reloaded(tmp_path, db_file, use_files):
    path = book_file(tmp_path, "a.json", [formula("가짜처방갑")])
    use_files(path)
    builtinformula.sync(db_file)
    with db.connect(db_file) as conn:  # 옛 사본을 되돌린 흉내
        conn.execute("UPDATE builtin_formula_state SET fingerprint = 'old-fingerprint'")
        conn.execute("UPDATE formula_template SET formula_name = '가짜옛행'")
        conn.commit()

    changed = builtinformula.sync(db_file)

    assert changed is True
    assert names(db_file) == ["가짜처방갑"]
    assert stored_fingerprint(db_file) == builtinformula.fingerprint([path])


def test_fingerprint_depends_on_file_name_and_content_not_directory(tmp_path):
    first = tmp_path / "x"
    second = tmp_path / "y"
    first.mkdir()
    second.mkdir()
    a = book_file(first, "a.json", [formula("가짜처방갑")])
    b = book_file(second, "a.json", [formula("가짜처방갑")])
    c = book_file(second, "c.json", [formula("가짜처방갑")])

    assert builtinformula.fingerprint([a]) == builtinformula.fingerprint([b])
    assert builtinformula.fingerprint([a]) != builtinformula.fingerprint([c])


# ── 싣는 값 ─────────────────────────────────────────────────────────────────


def test_screen_value_columns_are_null_and_items_follow_file_order(tmp_path, db_file, use_files):
    use_files(
        book_file(
            tmp_path,
            "a.json",
            [formula("가짜처방갑", item("가짜약재가", "1.5", "가짜법제"), item("가짜약재나", None, ""), item("가짜약재다", "3"))],
        )
    )
    builtinformula.sync(db_file)

    with db.connect(db_file) as conn:
        head = conn.execute("SELECT * FROM formula_template").fetchone()
        rows = conn.execute(
            "SELECT item_no, herb_name, processing, don, gram FROM formula_template_item ORDER BY item_no"
        ).fetchall()

    for column in ("chub_count", "dose_cc", "po_count", "total_herb_g", "total_liquid_cc", "don_to_gram", "caution_tags"):
        assert head[column] is None, column
    assert head["formula_source"] == "동의보감"
    assert [tuple(r) for r in rows] == [
        (1, "가짜약재가", "가짜법제", 1.5, None),  # don 문자열 "1.5" → 1.5
        (2, "가짜약재나", None, None, None),  # 빈 법제는 NULL, don null은 NULL
        (3, "가짜약재다", None, 3.0, None),
    ]


def test_loaded_template_applies_without_touching_screen_values(tmp_path, db_file, use_files):
    use_files(book_file(tmp_path, "a.json", [formula("가짜처방갑", item("가짜약재가", "1.5", "가짜법제"), item("가짜약재나", None))]))
    builtinformula.sync(db_file)

    with db.connect(db_file) as conn:
        found = formulary.search_templates(conn, "가짜처방갑")
        applied = formulary.applied_template(conn, found[0].id)

    assert applied.chub_count is None and applied.dose_cc is None and applied.po_count is None
    assert applied.don_to_gram is None and applied.caution_tags is None
    assert [(i.herb_name, i.processing, i.don) for i in applied.items] == [
        ("가짜약재가", "가짜법제", "1.5"),
        ("가짜약재나", "", None),
    ]


# ── SQL 정렬 = rank 정렬 ───────────────────────────────────────────────────


def _rank_expected(db_file: Path, query: str, limit: int) -> list[int]:
    with db.connect(db_file) as conn:
        rows = conn.execute(
            "SELECT id, formula_name, formula_source FROM formula_template WHERE formula_name LIKE ? ESCAPE '\\' ORDER BY id",
            (f"%{formulary.escape_like(query)}%",),
        ).fetchall()
    return [s.id for s in formulary.rank(rows, query, limit)]


def _insert_names(db_file: Path, listed: list[str]) -> None:
    with db.connect(db_file) as conn:
        conn.executemany("INSERT INTO formula_template (formula_name) VALUES (?)", [(n,) for n in listed])
        conn.commit()


def test_search_orders_prefix_first_then_name_then_id(db_file):
    _insert_names(db_file, ["나가짜처방", "가짜처방을", "다가짜", "가짜처방갑", "가짜처방을", "가짜"])

    with db.connect(db_file) as conn:
        found = formulary.search_templates(conn, "가짜", limit=20)

    assert [s.formula_name for s in found] == ["가짜", "가짜처방갑", "가짜처방을", "가짜처방을", "나가짜처방", "다가짜"]
    same = [s.id for s in found if s.formula_name == "가짜처방을"]
    assert same == sorted(same)  # 동명은 id순
    assert [s.id for s in found] == _rank_expected(db_file, "가짜", 20)


def test_search_matches_rank_for_mixed_case_latin_names(db_file):
    _insert_names(db_file, ["zab가짜", "aBy가짜", "Abx가짜", "ABz가짜", "xAB", "abc"])

    with db.connect(db_file) as conn:
        found = formulary.search_templates(conn, "ab", limit=20)

    assert [s.formula_name for s in found] == ["ABz가짜", "Abx가짜", "aBy가짜", "abc", "xAB", "zab가짜"]
    assert [s.id for s in found] == _rank_expected(db_file, "ab", 20)


@pytest.mark.parametrize("limit", [0, 1, 3, 100])
def test_search_limit_cuts_after_ordering(db_file, limit):
    _insert_names(db_file, ["다가짜", "가짜처방을", "나가짜", "가짜처방갑", "가짜"])

    with db.connect(db_file) as conn:
        found = formulary.search_templates(conn, "가짜", limit=limit)

    assert [s.id for s in found] == _rank_expected(db_file, "가짜", 100)[:limit]
    assert len(found) == min(limit, 5)


# ── 기동(lifespan) 경로 ────────────────────────────────────────────────────


def test_app_startup_loads_builtin_formulas(tmp_path, boot_settings, use_files):
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    rx = tmp_path / "start.db"
    boot_settings({"db_path": str(rx), "backup_dir": str(backup_dir)})
    use_files(book_file(tmp_path, "a.json", [formula("가짜처방갑", item("가짜약재가", "2"))], book="동의수세보원"))
    application = app_module.create_app(web_dir=None)
    application.state.api_token = TOKEN

    with TestClient(application, base_url="http://127.0.0.1"):
        with sqlite3.connect(rx) as conn:
            head = conn.execute("SELECT formula_name, formula_source FROM formula_template").fetchall()
            herbs = conn.execute("SELECT herb_name, don FROM formula_template_item").fetchall()

    assert head == [("가짜처방갑", "동의수세보원")]
    assert herbs == [("가짜약재가", 2.0)]
