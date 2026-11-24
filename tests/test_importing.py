"""엑셀 처방전 가져오기 — 판정 순서·저장·트랜잭션·로그 위생. 가짜 값만 쓴다."""
from __future__ import annotations

import dataclasses
import logging
import os
import struct
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

import openpyxl
import pytest

from yakdong_rx import config, importing, patients, prescriptions, rules
from yakdong_rx import import_template as tpl
from yakdong_rx import settings as settings_module

TODAY = date(2026, 10, 6)
BATCH = "2026-10-06T10:00:00.000000"


def fake(
    chart=1,
    name="홍길동",
    formula="보중익기탕",
    day=datetime(2026, 1, 5),
    gram=7.5,
    total_g="same",
    don_to_gram=None,
    extra_sheet_value=None,
    mutate=None,
) -> bytes:
    """내장 서식 사본에 가짜 값을 채운 xlsx 바이트 — 시험 픽스처 전용."""
    wb = openpyxl.load_workbook(config.BUNDLED_TEMPLATE_PATH)
    ws = wb.worksheets[0]
    ws["C1"] = chart
    ws["G1"] = day
    ws["B2"] = name
    ws["G3"] = formula
    ws["C5"] = "황기"
    ws["E5"] = 2
    ws["F5"] = gram
    ws["H28"] = gram if total_g == "same" else total_g
    ws["H34"] = don_to_gram
    if extra_sheet_value is not None:
        wb.worksheets[1]["A1"] = extra_sheet_value
    if mutate is not None:
        mutate(ws)
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


_ids = iter(range(1, 10_000))


def src(data: bytes, display: str = "a.xlsx") -> importing.Source:
    return importing.Source(next(_ids), display, data=data)


@pytest.fixture(autouse=True)
def _fresh_session():
    importing.SESSION.reset()
    yield
    importing.SESSION.reset()


@pytest.fixture
def template(conn) -> tpl.Template:
    return tpl.save(conn, tpl.APP_MAPPING, tpl.app_labels(), now="2026-10-06T09:00:00")


def run_commit(conn, template, sources, **kwargs):
    return importing.commit(conn, sources, template, batch=BATCH, today=TODAY, **kwargs)


def rows(conn, sql, params=()):
    return [tuple(r) for r in conn.execute(sql, params).fetchall()]


# ── 저장 값: 파일 그대로 ─────────────────────────────────────────────────────


def test_imported_prescription_keeps_file_values_without_recomputation(conn, template):
    # 재계산하면 7.5 * ... 가 되는 자리에 재계산과 다른 값(99)을 넣는다.
    data = fake(gram=99, total_g=123.5)

    results = run_commit(conn, template, [src(data)])

    assert results[0].status == "imported"
    assert rows(conn, "SELECT gram FROM prescription_item") == [(99.0,)]
    assert rows(conn, "SELECT total_herb_g FROM prescription") == [(123.5,)]


def test_blank_don_to_gram_is_stored_as_null_not_a_default(conn, template):
    run_commit(conn, template, [src(fake(don_to_gram=None))])

    assert rows(conn, "SELECT don_to_gram FROM prescription") == [(None,)]


def test_filled_don_to_gram_is_stored_as_given(conn, template):
    run_commit(conn, template, [src(fake(don_to_gram=3.75))])

    assert rows(conn, "SELECT don_to_gram FROM prescription") == [(3.75,)]


def test_import_marks_batch_and_manual_liquid_source_and_copies_patient_from_master(conn, template):
    run_commit(conn, template, [src(fake(chart="0001"))])

    row = rows(
        conn, "SELECT import_batch, total_liquid_source, patient_no, patient_name, revision FROM prescription"
    )
    assert row == [(BATCH, "manual", "1", "홍길동", 1)]


def test_unread_optional_totals_are_null_and_noted_not_guessed(conn, template):
    def garble(ws):
        ws["H24"] = "여러 첩"

    result = run_commit(conn, template, [src(fake(mutate=garble))])[0]

    assert result.status == "imported"
    assert "첩수" in result.notes
    assert rows(conn, "SELECT chub_count FROM prescription") == [(None,)]


def test_blank_row_between_herbs_does_not_stop_reading(conn, template):
    def gap(ws):
        ws["C7"] = "감초"
        ws["F7"] = 1.5

    run_commit(conn, template, [src(fake(mutate=gap))])

    assert rows(conn, "SELECT herb_name, gram FROM prescription_item ORDER BY item_no") == [
        ("황기", 7.5),
        ("감초", 1.5),
    ]


def test_prescription_without_any_herb_is_importable(conn, template):
    def no_herb(ws):
        ws["C5"] = None
        ws["E5"] = None
        ws["F5"] = None

    result = run_commit(conn, template, [src(fake(mutate=no_herb))])[0]

    assert result.status == "imported"
    assert rows(conn, "SELECT COUNT(*) FROM prescription_item") == [(0,)]


def test_new_patient_is_registered_with_normalised_chart_no(conn, template):
    result = run_commit(conn, template, [src(fake(chart="000123"))])[0]

    assert result.new_patient is True
    assert rows(conn, "SELECT chart_no, name FROM patient") == [("123", "홍길동")]


def test_existing_patient_is_reused_not_registered_again(conn, template):
    patients.register(conn, "0001", "홍길동")

    result = run_commit(conn, template, [src(fake(chart=1))])[0]

    assert result.new_patient is False
    assert rows(conn, "SELECT COUNT(*) FROM patient") == [(1,)]


# ── 시트 판정 ────────────────────────────────────────────────────────────────


def test_second_sheet_with_a_value_is_skipped_as_multi_sheet(conn, template):
    result = run_commit(conn, template, [src(fake(extra_sheet_value="다른 처방"))])[0]

    assert (result.status, result.reason) == ("skipped", "multi_sheet")
    assert rows(conn, "SELECT COUNT(*) FROM prescription") == [(0,)]


def test_whitespace_only_second_sheet_counts_as_empty(conn, template):
    result = run_commit(conn, template, [src(fake(extra_sheet_value="   "))])[0]

    assert result.status == "imported"


def test_app_copy_with_two_empty_extra_sheets_passes(conn, template):
    result = run_commit(conn, template, [src(fake())])[0]

    assert result.status == "imported"


def test_one_changed_label_is_skipped_as_form_mismatch(conn, template):
    def rename(ws):
        ws["A2"] = "성함"

    result = run_commit(conn, template, [src(fake(mutate=rename))])[0]

    assert (result.status, result.reason) == ("skipped", "form_mismatch")


@pytest.mark.parametrize(
    "cell, label",
    [("G1", "날짜"), ("C1", "차트번호"), ("B2", "이름"), ("G3", "처방명")],
)
def test_missing_any_required_field_is_skipped_naming_that_field(conn, template, cell, label):
    def blank(ws):
        ws[cell] = None

    result = run_commit(conn, template, [src(fake(mutate=blank))])[0]

    assert (result.status, result.reason) == ("skipped", "missing_required")
    assert label in result.message
    assert rows(conn, "SELECT COUNT(*) FROM prescription") == [(0,)]


def test_all_missing_required_fields_are_listed_together(conn, template):
    def blank(ws):
        ws["G1"] = None
        ws["B2"] = None

    result = run_commit(conn, template, [src(fake(mutate=blank))])[0]

    assert "날짜" in result.message and "이름" in result.message


def test_serial_number_date_is_not_guessed_and_counts_as_missing(conn, template):
    def general_format(ws):
        ws["G1"].number_format = "General"  # 서식 날짜 칸이면 openpyxl이 날짜로 읽는다

    result = run_commit(conn, template, [src(fake(day=45356, mutate=general_format))])[0]

    assert (result.status, result.reason) == ("skipped", "missing_required")


def test_future_pres_date_is_skipped_as_invalid(conn, template):
    result = run_commit(conn, template, [src(fake(day=datetime(2026, 10, 7)))])[0]

    assert (result.status, result.reason) == ("skipped", "invalid")
    assert "미래" in result.message


def test_today_pres_date_is_accepted(conn, template):
    result = run_commit(conn, template, [src(fake(day=datetime(2026, 10, 6)))])[0]

    assert result.status == "imported"


# ── 파일 단계 판정 ───────────────────────────────────────────────────────────


def test_non_xlsx_extension_is_skipped_before_reading_content(conn, template):
    result = run_commit(conn, template, [src(fake(), "old.xls")])[0]

    assert (result.status, result.reason) == ("skipped", "not_xlsx")


def test_ole2_header_is_skipped_as_locked_or_old(conn, template):
    data = bytes.fromhex("D0CF11E0A1B11AE1") + b"\x00" * 64

    result = run_commit(conn, template, [src(data)])[0]

    assert (result.status, result.reason) == ("skipped", "locked_or_old")


def test_file_over_size_limit_is_skipped_as_too_large(conn, template):
    data = b"\x00" * (importing.MAX_SOURCE_BYTES + 1)

    result = run_commit(conn, template, [src(data)])[0]

    assert (result.status, result.reason) == ("skipped", "too_large")


@pytest.mark.parametrize("cell, label", [("B2", "이름"), ("C1", "차트번호"), ("G3", "처방명")])
def test_formula_error_value_counts_as_missing_not_as_text(conn, template, cell, label):
    # 깨진 수식의 캐시값(#REF! 등)은 값이 아니다 — 「#REF!」 환자·처방이 생기면 안 된다.
    data = fake(mutate=lambda ws: ws.__setitem__(cell, "#REF!"))

    result = run_commit(conn, template, [src(data)])[0]

    assert (result.status, result.reason) == ("skipped", "missing_required")
    assert label in result.message
    assert rows(conn, "SELECT COUNT(*) FROM patient") == [(0,)]


def test_error_value_in_herb_name_is_not_stored(conn, template):
    data = fake(mutate=lambda ws: ws.__setitem__("C6", "#N/A"))

    result = run_commit(conn, template, [src(data)])[0]

    assert result.status == "imported"
    assert rows(conn, "SELECT COUNT(*) FROM prescription_item WHERE herb_name = '#N/A'") == [(0,)]


def test_preview_rejects_new_patient_name_too_long_like_commit_does(conn, template):
    data = fake(name="가" * (patients.MAX_NAME + 1))

    preview = importing.check(conn, [src(data)], template, restart=True, today=TODAY)[0]
    committed = run_commit(conn, template, [src(data)])[0]

    assert (preview.status, preview.reason) == ("skipped", "invalid")
    assert (committed.status, committed.reason) == ("skipped", "invalid")


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="윈도우에는 FIFO가 없다")
def test_path_to_fifo_is_skipped_without_blocking(conn, template, tmp_path):
    # 폴더 안의 링크·특수 파일이 FIFO를 가리키면 읽기가 영영 멎는다 — 열기 전에 일반 파일만 받는다.
    fifo = tmp_path / "a.xlsx"
    os.mkfifo(fifo)

    result = run_commit(conn, template, [importing.Source(next(_ids), "a.xlsx", path=fifo)])[0]

    assert (result.status, result.reason) == ("skipped", "unreadable")


def test_file_grown_past_limit_after_stat_is_skipped_as_too_large(conn, template, tmp_path, monkeypatch):
    # 크기 검사 뒤에 커진 파일(또는 크기를 0으로 알리는 장치)도 상한까지만 읽는다.
    monkeypatch.setattr(importing, "MAX_SOURCE_BYTES", 10)
    path = tmp_path / "a.xlsx"
    path.write_bytes(b"\x00" * 11)
    real_stat = Path.stat

    def small_stat(self, **kwargs):
        values = list(real_stat(self, **kwargs))
        values[6] = 0  # st_size
        return os.stat_result(values)

    monkeypatch.setattr(Path, "stat", small_stat)

    result = run_commit(conn, template, [importing.Source(next(_ids), "a.xlsx", path=path)])[0]

    assert (result.status, result.reason) == ("skipped", "too_large")


def test_garbage_bytes_are_skipped_as_unreadable(conn, template):
    result = run_commit(conn, template, [src(b"not zip")])[0]

    assert (result.status, result.reason) == ("skipped", "unreadable")


@pytest.mark.parametrize("error", [UnicodeDecodeError("utf-8", b"\xff", 0, 1, "x"), EOFError(), struct.error("x")])
def test_any_exception_in_file_reading_stage_becomes_unreadable_and_batch_continues(
    conn, template, monkeypatch, error
):
    real = importing.xlsxsafe.read_entries
    calls = {"n": 0}

    def flaky(data):
        calls["n"] += 1
        if calls["n"] == 1:
            raise error
        return real(data)

    monkeypatch.setattr(importing.xlsxsafe, "read_entries", flaky)

    results = run_commit(conn, template, [src(fake(chart=1)), src(fake(chart=2, name="김철수"))])

    assert [(r.status, r.reason) for r in results] == [("skipped", "unreadable"), ("imported", None)]
    assert rows(conn, "SELECT patient_no FROM prescription") == [("2",)]


def test_broken_zip_among_good_files_leaves_good_ones_imported(conn, template):
    broken = b"PK\x03\x04" + b"\x00" * 40
    sources = [src(fake(chart=1)), src(broken), src(fake(chart=2, name="김철수"))]

    results = run_commit(conn, template, sources)

    assert [r.status for r in results] == ["imported", "skipped", "imported"]
    assert results[1].reason == "unreadable"
    assert rows(conn, "SELECT COUNT(*) FROM prescription") == [(2,)]


def test_doctype_file_is_skipped_as_unreadable(conn, template):
    import zipfile

    original = fake()
    out = BytesIO()
    with zipfile.ZipFile(BytesIO(original)) as zin, zipfile.ZipFile(out, "w") as zout:
        for info in zin.infolist():
            body = zin.read(info.filename)
            if info.filename == "xl/workbook.xml":
                body = b'<!DOCTYPE x [<!ENTITY e "boom">]>' + body
            zout.writestr(info, body)

    result = run_commit(conn, template, [src(out.getvalue())])[0]

    assert (result.status, result.reason) == ("skipped", "unreadable")


# ── 환자·중복 ────────────────────────────────────────────────────────────────


def test_same_chart_no_with_different_name_is_skipped_as_name_mismatch(conn, template):
    patients.register(conn, "1", "홍길동")

    result = run_commit(conn, template, [src(fake(chart=1, name="김철수"))])[0]

    assert (result.status, result.reason) == ("skipped", "name_mismatch")
    assert rows(conn, "SELECT COUNT(*) FROM prescription") == [(0,)]


def test_name_mismatch_inside_one_batch_skips_the_later_file(conn, template):
    sources = [src(fake(chart=1, name="홍길동")), src(fake(chart=1, name="김철수", formula="다른탕"))]

    results = run_commit(conn, template, sources)

    assert [(r.status, r.reason) for r in results] == [("imported", None), ("skipped", "name_mismatch")]


def test_same_patient_date_formula_already_in_db_is_skipped_as_duplicate(conn, template):
    run_commit(conn, template, [src(fake(chart=1))])

    result = run_commit(conn, template, [src(fake(chart="0001"))])[0]

    assert (result.status, result.reason) == ("skipped", "duplicate")
    assert rows(conn, "SELECT COUNT(*) FROM prescription") == [(1,)]


def test_duplicate_inside_one_commit_batch_is_imported_once(conn, template):
    results = run_commit(conn, template, [src(fake()), src(fake())])

    assert [(r.status, r.reason) for r in results] == [("imported", None), ("skipped", "duplicate")]
    assert rows(conn, "SELECT COUNT(*) FROM prescription") == [(1,)]


def test_same_formula_on_other_date_is_not_a_duplicate(conn, template):
    sources = [src(fake()), src(fake(day=datetime(2026, 2, 5)))]

    results = run_commit(conn, template, sources)

    assert [r.status for r in results] == ["imported", "imported"]


def test_soft_deleted_prescription_does_not_block_reimport(conn, template):
    run_commit(conn, template, [src(fake())])
    conn.execute("UPDATE prescription SET deleted_at = '2026-10-06T00:00:00'")
    conn.commit()

    result = run_commit(conn, template, [src(fake())])[0]

    assert result.status == "imported"


def test_preview_flags_duplicate_across_chunks_and_writes_nothing(conn, template):
    first = importing.check(conn, [src(fake())], template, restart=True, today=TODAY)
    second = importing.check(conn, [src(fake())], template, restart=False, today=TODAY)

    assert first[0].status == "ok" and first[0].new_patient is True
    assert (second[0].status, second[0].reason) == ("skipped", "duplicate")
    assert rows(conn, "SELECT COUNT(*) FROM patient") == [(0,)]
    assert rows(conn, "SELECT COUNT(*) FROM prescription") == [(0,)]


def test_preview_restart_forgets_previous_state(conn, template):
    importing.check(conn, [src(fake())], template, restart=True, today=TODAY)

    again = importing.check(conn, [src(fake())], template, restart=True, today=TODAY)

    assert again[0].status == "ok"


def test_preview_and_commit_agree_on_every_file(conn, template):
    def files():
        return [
            src(fake(chart=1)),
            src(fake(chart=1)),
            src(fake(chart=1, name="김철수", formula="다른탕")),
            src(b"not zip"),
            src(fake(extra_sheet_value="x")),
        ]

    batch = files()
    preview = importing.check(conn, batch, template, restart=True, today=TODAY)
    committed = run_commit(conn, template, batch)

    assert [(p.status == "ok", p.reason) for p in preview] == [
        (c.status == "imported", c.reason) for c in committed
    ]


# ── 트랜잭션 ─────────────────────────────────────────────────────────────────


def test_unexpected_db_error_mid_batch_rolls_back_everything(conn, template, monkeypatch):
    real = prescriptions.insert_imported
    calls = {"n": 0}

    def explode_on_second(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("홍길동 0001 disk full")
        return real(*args, **kwargs)

    monkeypatch.setattr(prescriptions, "insert_imported", explode_on_second)
    sources = [src(fake(chart=1)), src(fake(chart=2, name="김철수"))]

    with pytest.raises(importing.BatchFailed):
        run_commit(conn, template, sources)

    assert rows(conn, "SELECT COUNT(*) FROM prescription") == [(0,)]
    assert rows(conn, "SELECT COUNT(*) FROM prescription_item") == [(0,)]
    assert rows(conn, "SELECT COUNT(*) FROM patient") == [(0,)]
    assert conn.in_transaction is False


def test_connection_is_usable_after_rollback(conn, template, monkeypatch):
    monkeypatch.setattr(
        prescriptions, "insert_imported", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x"))
    )
    with pytest.raises(importing.BatchFailed):
        run_commit(conn, template, [src(fake())])
    monkeypatch.undo()

    result = run_commit(conn, template, [src(fake())])[0]

    assert result.status == "imported"


def test_skipped_files_do_not_break_the_batch_transaction(conn, template):
    results = run_commit(conn, template, [src(b"junk"), src(fake()), src(fake(extra_sheet_value="x"))])

    assert [r.status for r in results] == ["skipped", "imported", "skipped"]
    assert rows(conn, "SELECT COUNT(*) FROM prescription") == [(1,)]


# ── 재저장 ───────────────────────────────────────────────────────────────────


def resave_draft(conn) -> prescriptions.Draft:
    loaded = prescriptions.load(conn, 1)
    return loaded.draft


def test_resaving_an_imported_prescription_keeps_import_batch_and_clears_original_flag(conn, template):
    def fill(ws):
        ws["H24"] = 2
        ws["H25"] = 100
        ws["H26"] = 3

    run_commit(conn, template, [src(fake(don_to_gram=4, mutate=fill))])
    before = prescriptions.load(conn, 1)
    assert before.imported_original is True
    # 가져온 총물량은 manual이라 비어 있으면 저장이 막힌다(의도) — 사람이 자동으로 바꿔 저장한다.
    draft = dataclasses.replace(before.draft, liquid_source=prescriptions.LIQUID_AUTO)

    prescriptions.save(
        conn,
        draft,
        patient_id=before.patient.id,
        prescription_id=1,
        settings=prescriptions_settings(conn),
        kinds=[],
        confirm_warnings=True,
        today=TODAY,
    )

    after = prescriptions.load(conn, 1)
    assert after.revision == 2
    assert after.imported_original is False
    assert rows(conn, "SELECT import_batch FROM prescription WHERE id = 1") == [(BATCH,)]


def prescriptions_settings(conn):
    return settings_module.load_snapshot(conn)


# ── 로그 위생 ────────────────────────────────────────────────────────────────


def test_logs_contain_no_file_name_patient_name_or_chart_no(conn, template, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    sources = [
        src(fake(chart="0777", name="홍길동"), "홍길동_0777.xlsx"),
        src(b"not zip", "홍길동_0778.xlsx"),
        src(fake(chart="0779", name="홍길동", extra_sheet_value="x"), "홍길동_0779.xlsx"),
    ]
    run_commit(conn, template, sources)
    real = prescriptions.insert_imported
    monkeypatch.setattr(
        prescriptions, "insert_imported", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("홍길동 0777"))
    )
    with pytest.raises(importing.BatchFailed) as caught:
        run_commit(conn, template, [src(fake(chart="0888", name="홍길동"), "홍길동_0888.xlsx")])
    assert ".xlsx" not in str(caught.value)  # 이름은 display 속성으로만 — 예외 문장에 실리지 않는다
    monkeypatch.setattr(prescriptions, "insert_imported", real)

    assert caplog.records, "경고·정보 로그는 남아야 한다"
    for needle in ("홍길동", "0777", "0778", "0779", "0888", ".xlsx"):
        assert needle not in caplog.text


# ── 목록(세션)·경로 ──────────────────────────────────────────────────────────


def test_display_name_keeps_only_last_path_component():
    assert importing.display_name("C:\\a\\b\\홍길동_0001.xlsx") == "홍길동_0001.xlsx"
    assert importing.display_name("../../etc/x.xlsx") == "x.xlsx"
    assert importing.display_name("") == "이름 없음.xlsx"


def test_session_rejects_whole_addition_when_over_limit(monkeypatch):
    monkeypatch.setattr(importing, "MAX_SOURCES", 3)
    importing.SESSION.add_paths([("a.xlsx", Path("a")), ("b.xlsx", Path("b"))])

    with pytest.raises(importing.SourceLimit):
        importing.SESSION.add_paths([("c.xlsx", Path("c")), ("d.xlsx", Path("d"))])

    _, listed = importing.SESSION.snapshot()
    assert [s.display for s in listed] == ["a.xlsx", "b.xlsx"]


def test_session_find_returns_only_known_ids_in_request_order():
    importing.SESSION.add_paths([("a.xlsx", Path("a")), ("b.xlsx", Path("b"))])
    _, listed = importing.SESSION.snapshot()

    found = importing.SESSION.find([listed[1].id, 99999, listed[0].id])

    assert [s.display for s in found] == ["b.xlsx", "a.xlsx"]


def test_expand_paths_skips_lock_files_and_symlinked_dirs_and_sorts(tmp_path: Path):
    root = tmp_path / "폴더"
    (root / "b").mkdir(parents=True)
    (root / "a").mkdir()
    (root / "b" / "2.xlsx").write_bytes(b"x")
    (root / "a" / "1.XLSX").write_bytes(b"x")
    (root / "a" / "~$1.xlsx").write_bytes(b"x")
    (root / "a" / "._1.xlsx").write_bytes(b"x")
    (root / "a" / "memo.txt").write_bytes(b"x")
    (root / "a" / "old.xls").write_bytes(b"x")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "leak.xlsx").write_bytes(b"x")
    (root / "link").symlink_to(outside, target_is_directory=True)

    entries = importing.expand_paths([root])

    assert [display for display, _ in entries] == ["폴더/a/1.XLSX", "폴더/a/old.xls", "폴더/b/2.xlsx"]


# ── rules.validate_imported ─────────────────────────────────────────────────


def form(**overrides) -> dict[str, str]:
    base = {"pres_date": "2026.1.5"}
    base.update(overrides)
    return base


def test_validate_imported_passes_with_zero_herbs():
    assert rules.validate_imported(form(), TODAY) == []


def test_validate_imported_blocks_future_date_with_same_sentence_as_screen_save():
    assert rules.validate_imported(form(pres_date="2026.10.7"), TODAY) == ["처방일이 미래입니다."]


def test_validate_imported_blocks_empty_and_unreadable_dates():
    assert rules.validate_imported(form(pres_date=""), TODAY) == ["처방일이 비어 있습니다."]
    assert rules.validate_imported(form(pres_date="abc"), TODAY) != []


def test_validate_imported_blocks_overlong_herb_name():
    problems = rules.validate_imported(form(herb_name_1="가" * (rules.MAX_SHORT_TEXT + 1)), TODAY)

    assert any("약재명" in p for p in problems)


def test_validate_imported_does_not_raise_screen_only_warnings_for_duplicate_herbs():
    problems = rules.validate_imported(form(herb_name_1="황기", herb_name_2="황기"), TODAY)

    assert problems == []


def test_imported_prescription_is_not_unexported_in_open_and_patient_list(conn, template):
    run_commit(conn, template, [src(fake())])
    loaded = prescriptions.load(conn, 1)

    entries, _ = prescriptions.patient_entries(conn, loaded.patient.id)

    assert loaded.unexported is False
    assert [e.unexported for e in entries] == [False]


# ── 후속 F15: 세션 판정 경합·실패 파일 ─────────────────────────────────────────


def test_check_started_before_template_change_does_not_record_old_template_results(conn, template, monkeypatch):
    # 미리보기 도중 템플릿 저장(forget_checks)이 끼면 그 뒤 판정은 옛 템플릿 기준이다 — 세션에 남지 않아야 한다.
    real = importing.classify
    first, second = src(fake(chart=1)), src(fake(chart=2, name="김철수"))

    def classify_then_template_saved(conn_, source, *args, **kwargs):
        out = real(conn_, source, *args, **kwargs)
        if source.id == first.id:
            importing.SESSION.forget_checks()
        return out

    monkeypatch.setattr(importing, "classify", classify_then_template_saved)

    importing.check(conn, [first, second], template, restart=True, today=TODAY)

    assert second.id not in importing.SESSION.results


def test_concurrent_checks_are_serialized_so_same_key_is_flagged_once(conn, template, monkeypatch, db_file):
    import threading
    import time

    from yakdong_rx import db

    real = importing.read_file
    entered, release = threading.Event(), threading.Event()

    def slow_first(source, *args, **kwargs):
        if not entered.is_set():
            entered.set()
            release.wait(2)
        return real(source, *args, **kwargs)

    monkeypatch.setattr(importing, "read_file", slow_first)
    a, b = src(fake()), src(fake())
    out: dict[str, list] = {}

    def run(name, source):
        with db.connect(db_file) as c:
            out[name] = importing.check(c, [source], template, restart=False, today=TODAY)

    ta = threading.Thread(target=run, args=("a", a))
    ta.start()
    assert entered.wait(2)
    tb = threading.Thread(target=run, args=("b", b))
    tb.start()
    time.sleep(0.2)
    b_finished_while_a_running = not tb.is_alive()
    release.set()
    ta.join(5)
    tb.join(5)

    assert b_finished_while_a_running is False
    assert sorted(r.status for r in out["a"] + out["b"]) == ["ok", "skipped"]


def test_file_skipped_at_commit_releases_its_preview_key(conn, template):
    first = src(fake(chart=1))
    assert importing.check(conn, [first], template, restart=True, today=TODAY)[0].status == "ok"
    patients.add(conn, "1", "김철수", now="2026-10-06T09:00:00")  # 미리보기 뒤 같은 번호가 다른 이름으로 등록됨
    conn.commit()
    assert run_commit(conn, template, [first])[0].reason == "name_mismatch"
    conn.execute("DELETE FROM patient")  # 시험 전용: 잘못 든 환자를 걷어 내고 같은 파일을 다시 넣는다
    conn.commit()

    again = importing.check(conn, [src(fake(chart=1))], template, restart=False, today=TODAY)

    assert again[0].status == "ok"


def test_failing_file_rolls_back_batch_and_is_named_and_set_aside(conn, template, monkeypatch):
    real = prescriptions.insert_imported
    calls = {"n": 0}

    def explode_on_second(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("boom")
        return real(*args, **kwargs)

    monkeypatch.setattr(prescriptions, "insert_imported", explode_on_second)
    good = importing.SESSION.add_bytes("good.xlsx", fake(chart=1))
    bad = importing.SESSION.add_bytes("bad.xlsx", fake(chart=2, name="김철수"))
    importing.check(conn, [good, bad], template, restart=True, today=TODAY)

    with pytest.raises(importing.BatchFailed) as caught:
        run_commit(conn, template, [good, bad])

    assert caught.value.display == "bad.xlsx"
    assert rows(conn, "SELECT COUNT(*) FROM prescription") == [(0,)]
    assert (importing.SESSION.results[bad.id].status, importing.SESSION.results[bad.id].reason) == (
        "skipped",
        "import_failed",
    )
    assert [s.id for s in importing.SESSION.next_round("commit")] == [good.id]  # 다시 눌러도 그 파일은 빠진다


def test_check_with_generation_taken_before_template_change_judges_nothing(conn, template):
    generation = importing.SESSION.generation
    importing.SESSION.forget_checks()  # 라우트가 템플릿을 읽은 뒤 잠금을 기다리는 사이 저장됨
    source = src(fake())

    out = importing.check(conn, [source], template, restart=False, today=TODAY, generation=generation)

    assert out == [] and source.id not in importing.SESSION.results


def test_failure_at_final_commit_blames_no_file(conn, template, monkeypatch):
    import sqlite3

    good = importing.SESSION.add_bytes("good.xlsx", fake())

    class Wrapped:
        def __init__(self, inner):
            self._inner = inner

        def __getattr__(self, name):
            return getattr(self._inner, name)

        def commit(self):
            raise sqlite3.IntegrityError("deferred")

    with pytest.raises(sqlite3.IntegrityError):
        importing.commit(Wrapped(conn), [good], template, batch=BATCH, today=TODAY)

    assert good.id not in importing.SESSION.results
