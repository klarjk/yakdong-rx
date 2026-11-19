"""확장 창구의 내 서식 함수(`extension.formulas`)와 그 밑받침 — 덮어쓰기 지문·DB 열기·로그 파일 이름.

되돌릴 수 없는 덮어쓰기라 경계를 꼼꼼히 본다. 가짜 값만 쓰고, DB는 전부 임시 폴더에 둔다.
"""
from __future__ import annotations

import dataclasses
import logging
import sqlite3
import unicodedata
from pathlib import Path

import pytest

from yakdong_rx import config, db, logsetup, settings, userformula
from yakdong_rx.extension import (
    GRAM_DROPPED,
    FormulaBlocked,
    FormulaNameTaken,
    FormulaRefused,
    FormulaSaved,
    formulas,
)
from yakdong_rx.prescriptions import DraftItem


@pytest.fixture
def db_file(tmp_path: Path, boot_settings) -> Path:
    """부트 설정이 가리키는 DB 자리. 아직 만들어지지 않았고 폴더도 없다."""
    path = tmp_path / "data" / "rx.db"
    boot_settings({"db_path": str(path)})
    return path


@pytest.fixture
def ready(db_file: Path) -> Path:
    """본체가 한 번 켜서 스키마가 맞춰진 DB."""
    db.open_or_die(db_file)
    return db_file


def draft(name="가짜탕", items=None, **overrides) -> dict:
    body = {
        "name": name,
        "source": "",
        "packs": "2",
        "volume": "100",
        "doses": "3",
        "gram_per_don": "4",
        "items": items
        if items is not None
        else [{"herb_name": "황기", "don": "3.75"}, {"herb_name": "감초", "don": "1"}],
        "cautions": [],
    }
    body.update(overrides)
    return body


def rows(path: Path, sql: str, params=()):
    with db.connect(path) as conn:
        return conn.execute(sql, params).fetchall()


def screen_save(path: Path, name: str, herbs: list[tuple[str, str]], packs="5"):
    """화면 저장 경로(덮어쓰기 허용) — 창 앱이 하는 일."""
    with db.connect(path) as conn:
        return userformula.save(
            conn,
            userformula.Draft(
                formula_name=name,
                formula_source="",
                chub_count=packs,
                dose_cc="100",
                po_count="3",
                don_to_gram="4",
                items=tuple(DraftItem(herb_name=h, processing="", don=d) for h, d in herbs),
                caution_tags=(),
            ),
            settings=settings.load_snapshot(conn),
            overwrite=True,
        )


# --------------------------------------------------------------------------- 1. DB 열기


def test_list_refuses_and_creates_nothing_when_db_file_missing(db_file: Path):
    # Arrange — db_file도 그 폴더도 없다
    assert not db_file.parent.exists()

    # Act / Assert
    with pytest.raises(FormulaRefused, match="앱을 한 번 켜 주세요."):
        formulas.list()
    assert not db_file.exists()
    assert not db_file.parent.exists()


def test_connect_without_create_raises_and_makes_no_folder(tmp_path: Path):
    # Arrange
    target = tmp_path / "nope" / "rx.db"

    # Act / Assert
    with pytest.raises(sqlite3.OperationalError):
        with db.connect(target, create=False):
            pass
    assert not target.parent.exists()


def test_connect_without_create_raises_when_only_folder_exists(tmp_path: Path):
    # Arrange
    target = tmp_path / "rx.db"

    # Act / Assert
    with pytest.raises(sqlite3.OperationalError):
        with db.connect(target, create=False):
            pass
    assert not target.exists()


def test_list_refuses_to_use_db_newer_than_this_version(ready: Path):
    # Arrange
    with db.connect(ready) as conn:
        conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION + 1}")

    # Act / Assert
    with pytest.raises(FormulaRefused, match="AI 비서를 다시 켜 주세요."):
        formulas.list()


def test_list_refuses_to_use_db_older_than_this_version(ready: Path):
    # Arrange
    with db.connect(ready) as conn:
        conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION - 1}")

    # Act / Assert
    with pytest.raises(FormulaRefused, match="앱을 한 번 켜 주세요."):
        formulas.list()


# --------------------------------------------------------------------------- 2. save 정상·거절


def test_save_new_name_computes_grams_on_server_and_ignores_client_gram(ready: Path):
    # Arrange — 약재 줄에 엉뚱한 gram을 싣는다
    body = draft(items=[{"herb_name": "황기", "don": 3.75, "gram": 9999}, {"herb_name": "감초", "don": 1}])

    # Act
    result = formulas.save(body)

    # Assert
    assert isinstance(result, FormulaSaved)
    assert result.replaced is False
    assert GRAM_DROPPED in result.notes
    stored = rows(ready, "SELECT herb_name, don, gram FROM user_formula_item ORDER BY item_no")
    assert [(r["herb_name"], r["don"], r["gram"]) for r in stored] == [("황기", 3.75, 30.0), ("감초", 1.0, 8.0)]  # 돈 × 환산 4 × 첩수 2


def test_save_without_gram_gives_no_dropped_note(ready: Path):
    # Act
    result = formulas.save(draft())

    # Assert
    assert isinstance(result, FormulaSaved)
    assert result.notes == ()


def test_save_accepts_json_numbers_as_text_for_header_fields(ready: Path):
    # Arrange
    body = draft(packs=2, volume=100.5, doses=3, gram_per_don=3.75)

    # Act
    result = formulas.save(body)

    # Assert
    assert isinstance(result, FormulaSaved)
    full = formulas.get(result.id)
    assert (full.packs, full.volume, full.doses, full.gram_per_don) == ("2", "100.5", "3", "3.75")


@pytest.mark.parametrize("bad", [True, False, float("nan"), float("inf"), float("-inf"), None, ["1"]])
def test_save_blocks_bool_nan_inf_and_non_scalars(ready: Path, bad):
    # Act
    header = formulas.save(draft(packs=bad))
    herb = formulas.save(draft(items=[{"herb_name": "황기", "don": bad}]))

    # Assert
    assert isinstance(header, FormulaBlocked)
    assert isinstance(herb, FormulaBlocked)
    assert rows(ready, "SELECT COUNT(*) AS n FROM user_formula")[0]["n"] == 0


def test_save_blocks_unknown_top_level_field(ready: Path):
    # Act
    result = formulas.save(draft(patient="홍길동"))

    # Assert
    assert isinstance(result, FormulaBlocked)
    assert "patient" in result.reasons[0]
    assert rows(ready, "SELECT COUNT(*) AS n FROM user_formula")[0]["n"] == 0


def test_save_blocks_unknown_herb_field(ready: Path):
    # Act
    result = formulas.save(draft(items=[{"herb_name": "황기", "don": "1", "price": "5"}]))

    # Assert
    assert isinstance(result, FormulaBlocked)
    assert "price" in result.reasons[0]


def test_save_blocks_31_herbs_but_accepts_30(ready: Path):
    # Arrange
    def herbs(count):
        return [{"herb_name": f"가짜약{n}", "don": "1"} for n in range(count)]

    # Act
    over = formulas.save(draft(name="서른한줄", items=herbs(31)))
    exact = formulas.save(draft(name="서른줄", items=herbs(30)))

    # Assert
    assert isinstance(over, FormulaBlocked)
    assert isinstance(exact, FormulaSaved)
    assert rows(ready, "SELECT COUNT(*) AS n FROM user_formula_item")[0]["n"] == 30


def test_save_normalizes_herb_name_to_nfc_without_changing_it(ready: Path):
    # Arrange
    nfd = unicodedata.normalize("NFD", "황기")
    assert nfd != "황기"

    # Act
    result = formulas.save(draft(items=[{"herb_name": nfd, "don": "1"}]))

    # Assert
    assert isinstance(result, FormulaSaved)
    names = [r["herb_name"] for r in rows(ready, "SELECT herb_name FROM user_formula_item")]
    assert names == ["황기"]
    assert unicodedata.is_normalized("NFC", names[0])


def test_save_blocks_when_no_herb_or_name(ready: Path):
    # Act
    no_herb = formulas.save(draft(items=[]))
    no_name = formulas.save(draft(name=""))

    # Assert
    assert isinstance(no_herb, FormulaBlocked)
    assert isinstance(no_name, FormulaBlocked)


# --------------------------------------------------------------------------- 3. 같은 이름·덮어쓰기


def test_same_name_without_replace_returns_name_taken_and_leaves_db_unchanged(ready: Path):
    # Arrange
    first = formulas.save(draft())
    before = formulas.get(first.id)

    # Act
    result = formulas.save(draft(items=[{"herb_name": "인삼", "don": "9"}], packs="7"))

    # Assert
    assert isinstance(result, FormulaNameTaken)
    assert result.existing == before
    assert formulas.get(first.id) == before


def test_replace_with_matching_fingerprint_overwrites_and_leaves_no_stale_herb_rows(ready: Path):
    # Arrange — 약재 2줄짜리를 1줄짜리로 덮는다
    first = formulas.save(draft())
    taken = formulas.save(draft(items=[{"herb_name": "인삼", "don": "9"}], packs="7"))
    assert isinstance(taken, FormulaNameTaken)

    # Act
    result = formulas.save(
        draft(items=[{"herb_name": "인삼", "don": "9"}], packs="7"),
        replace=(taken.existing.id, taken.existing.fingerprint),
    )

    # Assert
    assert isinstance(result, FormulaSaved)
    assert result.replaced is True
    assert rows(ready, "SELECT COUNT(*) AS n FROM user_formula")[0]["n"] == 1
    herbs = rows(ready, "SELECT formula_id, herb_name FROM user_formula_item")
    assert [(r["formula_id"], r["herb_name"]) for r in herbs] == [(result.id, "인삼")]
    assert formulas.get(result.id).packs == "7"
    assert first.id == taken.existing.id


def test_replace_with_stale_fingerprint_after_screen_save_is_name_taken_and_not_overwritten(ready: Path):
    # Arrange — 확장이 읽은 뒤 화면이 같은 이름을 바꿔 저장했다
    formulas.save(draft())
    seen = formulas.save(draft(packs="9"))
    assert isinstance(seen, FormulaNameTaken)
    screen_save(ready, "가짜탕", [("작약", "2")], packs="5")
    after_screen = rows(ready, "SELECT id FROM user_formula WHERE formula_name = '가짜탕'")[0]["id"]

    # Act
    result = formulas.save(draft(packs="9"), replace=(seen.existing.id, seen.existing.fingerprint))

    # Assert
    assert isinstance(result, FormulaNameTaken)
    assert result.existing.fingerprint != seen.existing.fingerprint
    assert result.existing.id == after_screen
    assert result.existing == formulas.get(after_screen)
    assert result.existing.packs == "5"
    assert [h.herb_name for h in result.existing.items] == ["작약"]


def test_replace_with_different_id_is_name_taken(ready: Path):
    # Arrange — 지우고 같은 이름으로 새로 만들었다(사이에 다른 서식을 끼워 번호가 달라지게)
    first = formulas.save(draft())
    old = formulas.get(first.id)
    formulas.save(draft(name="끼움탕"))
    with db.connect(ready) as conn:
        userformula.delete(conn, first.id)
    recreated = formulas.save(draft(packs="8"))
    assert isinstance(recreated, FormulaSaved)
    assert recreated.id != old.id

    # Act
    result = formulas.save(draft(packs="1"), replace=(old.id, old.fingerprint))

    # Assert
    assert isinstance(result, FormulaNameTaken)
    assert result.existing.id == recreated.id
    assert formulas.get(recreated.id).packs == "8"


def test_replace_with_right_id_but_wrong_fingerprint_does_not_overwrite(ready: Path):
    # Arrange
    first = formulas.save(draft())
    before = formulas.get(first.id)

    # Act
    result = formulas.save(draft(packs="1"), replace=(first.id, "0" * 64))

    # Assert
    assert isinstance(result, FormulaNameTaken)
    assert formulas.get(first.id) == before


def test_replace_with_malformed_pair_is_blocked_and_leaves_db_unchanged(ready: Path):
    # Arrange
    first = formulas.save(draft())
    before = formulas.get(first.id)

    # Act
    result = formulas.save(draft(packs="1"), replace=("1", 5))  # type: ignore[arg-type]

    # Assert
    assert isinstance(result, FormulaBlocked)
    assert formulas.get(first.id) == before


def test_replace_for_a_new_name_just_inserts(ready: Path):
    # Arrange — 없는 이름에 replace를 실어도 덮을 것이 없으니 새로 들어간다
    # Act
    result = formulas.save(draft(), replace=(1, "0" * 64))

    # Assert
    assert isinstance(result, FormulaSaved)
    assert result.replaced is False


def test_replace_matches_name_after_normalization(ready: Path):
    # Arrange — 이름이 분해형(NFD)으로 와도 같은 이름으로 본다
    first = formulas.save(draft(name="보중익기탕"))
    nfd = unicodedata.normalize("NFD", "보중익기탕")

    # Act
    result = formulas.save(draft(name=nfd))

    # Assert
    assert isinstance(result, FormulaNameTaken)
    assert result.existing.id == first.id
    assert rows(ready, "SELECT COUNT(*) AS n FROM user_formula")[0]["n"] == 1


# --------------------------------------------------------------------------- 4. 쓰기 잠금


def test_save_with_expect_takes_write_lock_before_comparing(ready: Path):
    # Arrange — 서식이 있고, 다른 연결이 쓰기 트랜잭션을 쥐고 있다
    first = formulas.save(draft())
    seen = formulas.get(first.id)
    blocker = sqlite3.connect(ready, isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")
    mine = sqlite3.connect(ready, timeout=0.2)
    mine.row_factory = sqlite3.Row
    mine.execute("PRAGMA foreign_keys=ON")
    parsed = userformula.Draft("가짜탕", "", "9", "100", "3", "4", (DraftItem("인삼", "", "1"),), ())
    try:
        # Act / Assert — 잠금을 못 잡아 대조까지 가지 못하고 잠금 오류로 끝난다
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            userformula.save(
                mine,
                parsed,
                settings=settings.load_snapshot(mine),
                overwrite=False,
                expect=(seen.id, seen.fingerprint),
            )
    finally:
        mine.close()
        blocker.execute("ROLLBACK")
        blocker.close()

    # Assert — 아무것도 덮이지 않았다
    assert formulas.get(first.id) == seen


# --------------------------------------------------------------------------- 5. list·search·get


def test_list_orders_by_name_and_pages_with_total(ready: Path):
    # Arrange
    for name in ["다탕", "가탕", "나탕", "라탕"]:
        formulas.save(draft(name=name))

    # Act
    page = formulas.list(offset=1, limit=2)

    # Assert
    assert [b.name for b in page.items] == ["나탕", "다탕"]
    assert page.total == 4


def test_list_past_the_end_is_empty_with_total(ready: Path):
    # Arrange
    formulas.save(draft())

    # Act
    page = formulas.list(offset=10)

    # Assert
    assert page.items == ()
    assert page.total == 1


def test_list_truncates_limit_to_50(ready: Path):
    # Arrange
    for n in range(55):
        assert isinstance(formulas.save(draft(name=f"가짜서식{n:02d}")), FormulaSaved)

    # Act
    page = formulas.list(limit=500)

    # Assert
    assert len(page.items) == 50
    assert page.total == 55


def test_search_with_empty_query_returns_empty(ready: Path):
    # Arrange
    formulas.save(draft())

    # Act / Assert
    assert formulas.search("") == ()
    assert formulas.search("   ") == ()


def test_search_finds_by_name_substring(ready: Path):
    # Arrange
    formulas.save(draft(name="보중익기탕"))
    formulas.save(draft(name="사물탕"))

    # Act
    found = formulas.search("익기")

    # Assert
    assert [b.name for b in found] == ["보중익기탕"]


def test_get_unknown_id_returns_none(ready: Path):
    # Act / Assert
    assert formulas.get(424242) is None


def test_get_returns_full_content_and_fingerprint_matching_userformula(ready: Path):
    # Arrange
    saved = formulas.save(draft(source="가짜출전"))

    # Act
    full = formulas.get(saved.id)

    # Assert
    with db.connect(ready) as conn:
        assert full.fingerprint == userformula.fingerprint(conn, saved.id)
    assert (full.name, full.source, full.packs, full.volume, full.doses) == ("가짜탕", "가짜출전", "2", "100", "3")
    assert [(h.herb_name, h.don) for h in full.items] == [("황기", "3.75"), ("감초", "1")]


def test_fingerprint_changes_when_a_herb_line_changes(ready: Path):
    # Arrange
    saved = formulas.save(draft())
    before = formulas.get(saved.id).fingerprint

    # Act
    screen_save(ready, "가짜탕", [("황기", "3.75"), ("감초", "2")], packs="2")

    # Assert
    with db.connect(ready) as conn:
        after_id = conn.execute("SELECT id FROM user_formula").fetchone()["id"]
        assert userformula.fingerprint(conn, after_id) != before
        assert userformula.fingerprint(conn, 424242) is None


def test_responses_carry_no_patient_fields(ready: Path):
    # Arrange
    saved = formulas.save(draft())

    # Act
    full = dataclasses.asdict(formulas.get(saved.id))
    page = dataclasses.asdict(formulas.list())
    hit = [dataclasses.asdict(b) for b in formulas.search("가짜")]

    # Assert
    keys = set(full) | set(page) | {k for item in page["items"] for k in item} | {k for h in hit for k in h}
    assert not {k for k in keys if any(w in k for w in ("patient", "chart", "name_kr", "birth", "visit"))}
    assert keys >= {"id", "name", "fingerprint", "items", "total"}


# --------------------------------------------------------------------------- 6. 로그 파일 이름


@pytest.fixture
def restore_root_logger():
    root = logging.getLogger()
    handlers = list(root.handlers)
    level = root.level
    access = logging.getLogger("uvicorn.access")
    access_disabled = access.disabled
    yield
    for handler in list(root.handlers):
        root.removeHandler(handler)
        if handler not in handlers:
            handler.close()
    for handler in handlers:
        root.addHandler(handler)
    root.setLevel(level)
    access.disabled = access_disabled


def _flush_root() -> None:
    for handler in logging.getLogger().handlers:
        handler.flush()


def test_configure_writes_to_the_given_file_name(tmp_path: Path, restore_root_logger):
    # Arrange
    log_dir = tmp_path / "logs"

    # Act
    logsetup.configure(log_dir, file_name="mcp.log")
    logging.getLogger("t").error("확장 입구 기록")
    _flush_root()

    # Assert
    assert "확장 입구 기록" in (log_dir / "mcp.log").read_text(encoding="utf-8")
    assert not (log_dir / logsetup.LOG_FILE_NAME).exists()


def test_configure_default_file_name_stays_app_log(tmp_path: Path, restore_root_logger):
    # Arrange
    log_dir = tmp_path / "logs"

    # Act
    logsetup.configure(log_dir)
    logging.getLogger("t").error("창 앱 기록")
    _flush_root()

    # Assert
    assert logsetup.LOG_FILE_NAME == "app.log"
    assert "창 앱 기록" in (log_dir / "app.log").read_text(encoding="utf-8")
    assert not (log_dir / "mcp.log").exists()


def test_config_db_path_follows_boot_settings_not_user_home(db_file: Path):
    # Assert — 이 파일의 시험이 사용자 홈을 건드리지 않는다는 전제
    assert config.db_path() == db_file
