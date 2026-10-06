"""샘플 템플릿 — 셀 → 글자·이름표·앱 서식 인식·저장 조건·저장/읽기. 가짜 값만 쓴다."""
from __future__ import annotations

import json
import warnings
from datetime import date, datetime, time
from io import BytesIO

import openpyxl
import pytest

from yakdong_rx import config
from yakdong_rx import import_template as tpl


def app_copy_bytes(mutate=None) -> bytes:
    """내장 서식 사본 — 가짜 값을 채운 픽스처. 시험 전용이다(저장은 가져오기 코드가 하지 않는다)."""
    wb = openpyxl.load_workbook(config.BUNDLED_TEMPLATE_PATH)
    ws = wb.worksheets[0]
    ws["C1"] = 1
    ws["G1"] = datetime(2026, 1, 5)
    ws["B2"] = "홍길동"
    ws["G3"] = "보중익기탕"
    ws["C5"] = "황기"
    ws["E5"] = 2
    ws["F5"] = 7.5
    if mutate is not None:
        mutate(wb)
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def open_sheet(data: bytes) -> tpl.Sheet:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(BytesIO(data), data_only=True)
    return tpl.Sheet(wb.worksheets[0])


# ── cell_text ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "value, expected",
    [
        (None, ""),
        ("  홍길동 ", "  홍길동 "),  # 정규화는 다음 단계의 일이다
        (datetime(2026, 1, 5, 13, 30), "2026-01-05"),
        (date(2026, 1, 5), "2026-01-05"),
        (time(9, 0), ""),
        (True, ""),
        (7, "7"),
        (1.0, "1"),
        (1.5, "1.5"),
        (float("nan"), ""),
        (float("inf"), ""),
        (object(), ""),
    ],
)
def test_cell_text_converts_each_cell_kind_to_text(value, expected):
    assert tpl.cell_text(value) == expected


def test_cell_text_never_gives_python_float_repr_for_whole_numbers():
    assert tpl.cell_text(12323.0) == "12323"


@pytest.mark.parametrize("value", [1.5, 1e15, 1e20])
def test_chart_text_cannot_read_fractional_or_overlong_float(value):
    assert tpl.chart_text(value) is None


def test_chart_text_keeps_string_with_leading_zeros_for_later_normalisation():
    assert tpl.chart_text("0001") == "0001"
    assert tpl.chart_text(1.0) == "1"


# ── 앱 서식 지문 ─────────────────────────────────────────────────────────────


def test_app_template_copy_is_recognised_as_app_with_every_field():
    sheet = open_sheet(app_copy_bytes())

    mapping, source = tpl.guess(sheet)

    assert source == "app"
    assert set(mapping.fields) == set(tpl.FIELD_KEYS)
    assert mapping.fields["chart_no"] == "C1"
    assert mapping.fields["date"] == "G1"
    assert mapping.items is not None
    assert mapping.items.herb_name == "C"
    assert mapping.items.start_row == 5


def test_app_template_copy_resolves_values_without_correction():
    sheet = open_sheet(app_copy_bytes())
    mapping, _ = tpl.guess(sheet)

    resolved = {r.key: r for r in tpl.resolve(sheet, mapping)}

    assert resolved["chart_no"].value == "1"
    assert resolved["date"].value == "2026-01-05"
    assert resolved["name"].value == "홍길동"
    assert resolved["formula_name"].value == "보중익기탕"
    assert all(r.problem is None for r in resolved.values())


def test_one_changed_label_makes_the_copy_not_app_form():
    def tamper(wb):
        wb.worksheets[0]["A2"] = "성함"

    sheet = open_sheet(app_copy_bytes(tamper))

    _, source = tpl.guess(sheet)

    assert source != "app"
    assert tpl.form_matches(sheet, tpl.app_labels()) is False


def test_form_matches_ignores_label_whitespace_and_nfc_differences():
    def pad(wb):
        wb.worksheets[0]["A2"] = " 이름 "

    sheet = open_sheet(app_copy_bytes(pad))

    assert tpl.form_matches(sheet, tpl.app_labels()) is True


def test_labels_for_does_not_store_sample_values():
    sheet = open_sheet(app_copy_bytes())

    labels = tpl.labels_for(sheet, tpl.APP_MAPPING)

    texts = {lb.text for lb in labels}
    assert {"날짜", "차트번호", "이름"} <= texts
    assert "홍길동" not in texts
    assert "보중익기탕" not in texts


# ── 이름표로 찾기 ────────────────────────────────────────────────────────────


def make_labelled_sheet() -> tpl.Sheet:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "성명"
    ws["B1"] = "홍길동"
    ws["A2"] = "차트번호:"
    ws["B2"] = 1
    ws["A3"] = "일자"
    ws["B3"] = datetime(2026, 1, 5)
    ws["A4"] = "처방명"
    ws["B4"] = "보중익기탕"
    ws["A6"] = "약재"
    ws["B6"] = "수치"
    ws["C6"] = "돈"
    ws["A7"] = "황기"
    buffer = BytesIO()
    wb.save(buffer)
    return open_sheet(buffer.getvalue())


def test_label_search_finds_required_fields_beside_synonym_labels():
    sheet = make_labelled_sheet()

    mapping, source = tpl.guess(sheet)

    assert source == "labels"
    assert mapping.fields["name"] == "B1"
    assert mapping.fields["chart_no"] == "B2"
    assert mapping.fields["date"] == "B3"
    assert mapping.fields["formula_name"] == "B4"
    assert mapping.items is not None
    assert mapping.items.start_row == 7
    assert mapping.items.herb_name == "A"


def test_unrecognisable_sheet_gives_empty_mapping():
    wb = openpyxl.Workbook()
    wb.active["A1"] = "아무 글자"
    buffer = BytesIO()
    wb.save(buffer)

    mapping, source = tpl.guess(open_sheet(buffer.getvalue()))

    assert source == "none"
    assert mapping.fields == {}
    assert mapping.items is None


# ── 해석 값 ──────────────────────────────────────────────────────────────────


def test_interpret_normalises_chart_number_and_dates():
    assert tpl.interpret("chart_no", "0001") == ("1", None)
    assert tpl.interpret("chart_no", 1.0) == ("1", None)
    assert tpl.interpret("date", datetime(2026, 1, 5)) == ("2026-01-05", None)
    assert tpl.interpret("date", None) == ("", None)


def test_interpret_reports_problem_instead_of_guessing():
    assert tpl.interpret("chart_no", 1.5)[1] is not None
    assert tpl.interpret("date", 45356)[1] is not None  # 일련번호는 날짜로 짐작하지 않는다
    assert tpl.interpret("chub_count", "abc")[1] is not None


def test_interpret_number_cell_is_kept_exact():
    assert tpl.interpret("total_herb_g", 7.5) == ("7.5", None)


# ── 저장 조건 ────────────────────────────────────────────────────────────────


def labels_of(mapping: tpl.Mapping) -> tuple[tpl.Label, ...]:
    return (tpl.Label("name", "A2", "이름"),)


def required_fields() -> dict[str, str]:
    return {"date": "G1", "chart_no": "C1", "name": "B2", "formula_name": "G3"}


def test_validate_accepts_app_mapping_with_labels():
    assert tpl.validate(tpl.APP_MAPPING, tpl.app_labels()) == []


def test_validate_requires_the_four_required_fields():
    fields = required_fields()
    del fields["chart_no"]

    problems = tpl.validate(tpl.Mapping(fields=fields), labels_of(None))

    assert any("차트번호" in p for p in problems)


def test_validate_rejects_two_fields_on_one_cell():
    fields = {**required_fields(), "name": "C1"}

    problems = tpl.validate(tpl.Mapping(fields=fields), labels_of(None))

    assert any("겹칩니다" in p for p in problems)


def test_validate_rejects_single_field_inside_item_table():
    items = tpl.Items(start_row=5, end_row=34, herb_name="C", gram="F")
    fields = {**required_fields(), "payment_amount": "F10"}

    problems = tpl.validate(tpl.Mapping(fields=fields, items=items), labels_of(None))

    assert any("약재 표와 칸이 겹칩니다" in p for p in problems)


def test_validate_rejects_item_table_taller_than_limit_or_inverted():
    tall = tpl.Items(start_row=1, end_row=tpl.MAX_ITEM_SPAN + 1, herb_name="C")
    inverted = tpl.Items(start_row=10, end_row=9, herb_name="C")
    far = {"date": "Z1", "chart_no": "Z2", "name": "Z3", "formula_name": "Z4"}

    assert tpl.validate(tpl.Mapping(fields=far, items=tall), labels_of(None))
    assert tpl.validate(tpl.Mapping(fields=far, items=inverted), labels_of(None))


def test_validate_boundary_item_table_of_exactly_limit_rows_is_accepted():
    items = tpl.Items(start_row=10, end_row=10 + tpl.MAX_ITEM_SPAN - 1, herb_name="C")
    far = {"date": "Z1", "chart_no": "Z2", "name": "Z3", "formula_name": "Z4"}

    assert tpl.validate(tpl.Mapping(fields=far, items=items), labels_of(None)) == []


def test_validate_rejects_when_no_label_was_found():
    problems = tpl.validate(tpl.Mapping(fields=required_fields()), ())

    assert any("이름표" in p for p in problems)


# ── DB 저장·읽기 ─────────────────────────────────────────────────────────────


def test_load_without_saved_template_gives_none_not_broken(conn):
    loaded = tpl.load(conn)

    assert loaded.template is None
    assert loaded.broken is False


def test_save_then_load_round_trips_mapping_and_labels(conn):
    tpl.save(conn, tpl.APP_MAPPING, tpl.app_labels(), now="2026-01-05T10:00:00")

    loaded = tpl.load(conn)

    assert loaded.broken is False
    assert loaded.template.mapping == tpl.APP_MAPPING
    assert loaded.template.labels == tpl.app_labels()
    assert loaded.template.saved_at == "2026-01-05T10:00:00"


def test_save_replaces_previous_template_keeping_one_row(conn):
    tpl.save(conn, tpl.APP_MAPPING, tpl.app_labels(), now="2026-01-05T10:00:00")
    other = tpl.Mapping(fields=required_fields())

    tpl.save(conn, other, (tpl.Label("name", "A2", "이름"),), now="2026-01-06T10:00:00")

    assert conn.execute("SELECT COUNT(*) FROM import_template").fetchone()[0] == 1
    loaded = tpl.load(conn).template
    assert loaded.mapping == other
    assert loaded.saved_at == "2026-01-06T10:00:00"


def test_stored_body_has_no_patient_values_only_coordinates_and_label_texts(conn):
    tpl.save(conn, tpl.APP_MAPPING, tpl.app_labels())

    body = conn.execute("SELECT body FROM import_template").fetchone()[0]

    data = json.loads(body)
    assert data["version"] == tpl.TEMPLATE_VERSION
    assert "홍길동" not in body


@pytest.mark.parametrize(
    "body",
    [
        "{not json",
        json.dumps({"version": 999, "fields": {}, "items": None, "labels": []}),
        json.dumps({"version": 1, "fields": {"date": "not-a-cell"}, "items": None, "labels": []}),
        json.dumps({"version": 1, "fields": {}, "items": {"start_row": "x"}, "labels": []}),
        json.dumps({"version": 1, "fields": {}, "items": None, "labels": [{"for": "name"}]}),
    ],
)
def test_load_treats_unknown_version_or_corrupt_body_as_broken(conn, body):
    conn.execute("INSERT INTO import_template (id, body, saved_at) VALUES (1, ?, 'x')", (body,))
    conn.commit()

    loaded = tpl.load(conn)

    assert loaded.template is None
    assert loaded.broken is True


# ── 격자 ─────────────────────────────────────────────────────────────────────


def test_grid_is_clamped_to_limits_and_flags_truncation():
    wb = openpyxl.Workbook()
    wb.active["A1"] = "x"
    wb.active.cell(row=tpl.GRID_MAX_ROWS + 10, column=tpl.GRID_MAX_COLS + 5, value="far")
    buffer = BytesIO()
    wb.save(buffer)

    grid = tpl.grid(open_sheet(buffer.getvalue()))

    assert grid.truncated is True
    assert grid.rows == tpl.GRID_MAX_ROWS
    assert grid.cols == tpl.GRID_MAX_COLS
    assert all(cell["r"] <= grid.rows and cell["c"] <= grid.cols for cell in grid.cells)
