"""엑셀 가져오기 서식 갈래 — 분류·판정·덮어쓰기·복용주의 읽기·묶음 저장(ADR-007). 가짜 값만 쓴다."""
from __future__ import annotations

import logging
import sqlite3
import unicodedata
import zipfile
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

import openpyxl
import pytest
from lxml import etree

from yakdong_rx import config, db, desktop, drawing, export, importformula, importing, prescriptions
from yakdong_rx import import_template as tpl
from yakdong_rx import settings as settings_module
from yakdong_rx import sheetmap, userformula
from yakdong_rx.prescriptions import DraftItem

TODAY = date(2026, 10, 6)
BATCH = "2026-10-06T10:00:00.000000"
ORIGIN = "http://127.0.0.1:1"


# --------------------------------------------------------------------------- 헬퍼


def formula_xlsx(name="가상탕", source="가상출전", herbs=(("황기", "", 2),), patient=False, mutate=None) -> bytes:
    """내장 서식 사본에 서식 칸만 채운 xlsx(openpyxl 저장이라 도형이 없다). `patient`면 환자 칸도 채운다."""
    wb = openpyxl.load_workbook(config.BUNDLED_TEMPLATE_PATH)
    ws = wb.worksheets[0]
    ws["G3"] = name
    ws["G2"] = source
    for offset, (herb, processing, don) in enumerate(herbs):
        row = 5 + offset
        ws[f"C{row}"] = herb
        ws[f"D{row}"] = processing or None
        ws[f"E{row}"] = don
    if patient:
        ws["C1"] = 1
        ws["G1"] = datetime(2026, 1, 5)
        ws["B2"] = "홍길동"
    if mutate is not None:
        mutate(ws)
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def patient_xlsx(chart=1, name="홍길동", formula="보중익기탕", day=datetime(2026, 1, 5), gram=7.5) -> bytes:
    wb = openpyxl.load_workbook(config.BUNDLED_TEMPLATE_PATH)
    ws = wb.worksheets[0]
    ws["C1"] = chart
    ws["G1"] = day
    ws["B2"] = name
    ws["G3"] = formula
    ws["C5"] = "황기"
    ws["E5"] = 2
    ws["F5"] = gram
    ws["H28"] = gram
    ws["H34"] = 4
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def prescription_row(**overrides) -> dict:
    base = {
        "patient_no": "0001", "patient_name": "홍길동", "date": "2026-07-24", "formula_name": "가상탕",
        "formula_source": "가상출전", "reference": "", "etc_caution": "", "memo": "", "chub_count": 10,
        "dose_cc": 120, "po_count": 20, "don_to_gram": 4.0, "total_herb_g": 120.0, "total_liquid_cc": 1500,
        "total_liquid2_cc": 2000, "payment_amount": 100000, "payment_text": None, "payment_date": None,
        "payment_method": None, "caution_tags": "", "reference_tags": "",
    }
    base.update(overrides)
    return base


def published(tmp_path: Path, name: str = "pub.xlsx", **overrides) -> bytes:
    """앱 발행 함수로 만든 가짜 처방전(도형 강조 포함) 바이트."""
    target = tmp_path / name
    items = [
        {"herb_name": "감초", "processing": "법제", "don": 1.5, "gram": 6.0},
        {"herb_name": "생강", "processing": "", "don": 2.0, "gram": 8.0},
    ]
    export.export_prescription(
        prescription_row(**overrides), items, template=config.BUNDLED_TEMPLATE_PATH, target=target,
        payment_print=False, mono_print=False, liquid2_enabled=True,
    )
    return target.read_bytes()


def zip_parts(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(BytesIO(data)) as z:
        return {info.filename: z.read(info.filename) for info in z.infolist()}


def add(data: bytes, display: str = "a.xlsx", *, formula: bool = True) -> importing.Source:
    return importing.SESSION.add_bytes(display, data, formula=formula)


def table(conn, sql, params=()):
    return [tuple(r) for r in conn.execute(sql, params).fetchall()]


def snapshot(conn):
    return settings_module.load_snapshot(conn)


def draft(name="가상탕", herb="감초", don="1", **kw) -> userformula.Draft:
    base = dict(
        formula_name=name, formula_source="", chub_count="", dose_cc="", po_count="", don_to_gram="",
        items=(DraftItem(herb_name=herb, processing="", don=don),), caution_tags=(),
    )
    base.update(kw)
    return userformula.Draft(**base)


def preview(conn, template, sources, restart=True):
    return importing.check(conn, sources, template, restart=restart, today=TODAY)


def commit(conn, template, sources):
    return importing.commit(conn, sources, template, batch=BATCH, today=TODAY)


@pytest.fixture(autouse=True)
def _fresh_session():
    importing.SESSION.reset()
    yield
    importing.SESSION.reset()


@pytest.fixture
def template(conn) -> tpl.Template:
    return tpl.save(conn, tpl.APP_MAPPING, tpl.app_labels(), now="2026-10-06T09:00:00")


# --------------------------------------------------------------------------- A. 환자 갈래 불변(ADR-007 9절)


def test_folder_without_formula_folder_makes_every_source_patient(tmp_path):
    # Arrange
    root = tmp_path / "처방"
    (root / "서식모음").mkdir(parents=True)
    (root / "2024").mkdir()
    for rel in ("a.xlsx", "서식모음/b.xlsx", "2024/c.xlsx", "서식.xlsx"):
        (root / rel).write_bytes(b"x")

    # Act
    importing.SESSION.add_paths(importing.expand_paths([root]))

    # Assert
    sources = importing.SESSION.snapshot()[1]
    assert len(sources) == 4
    assert {s.kind for s in sources} == {"patient"}


def test_patient_results_are_identical_with_or_without_formula_files_in_session(conn, tmp_path, template):
    # Arrange — 정상·이름 다름·필수 빠짐·중복이 섞인 환자 파일
    patients_files = [
        ("p1.xlsx", patient_xlsx(chart=1, name="홍길동", formula="보중익기탕")),
        ("p2.xlsx", patient_xlsx(chart=1, name="김철수", formula="십전대보탕")),
        ("p3.xlsx", patient_xlsx(chart=2, name="", formula="사물탕")),
        ("p4.xlsx", patient_xlsx(chart=1, name="홍길동", formula="보중익기탕")),
        ("p5.xlsx", patient_xlsx(chart=3, name="이순신", formula="육군자탕")),
    ]
    formulas = [("f1.xlsx", formula_xlsx(name="가상탕")), ("f2.xlsx", formula_xlsx(name="가상환"))]
    with db.connect(tmp_path / "b.db") as other:
        other.executescript(config.SCHEMA_PATH.read_text(encoding="utf-8"))
        other.commit()
        other_template = tpl.save(other, tpl.APP_MAPPING, tpl.app_labels(), now="2026-10-06T09:00:00")

        def run(connection, tmpl, files):
            importing.SESSION.reset()
            for display, data, is_formula in files:
                add(data, display, formula=is_formula)
            checked = preview(connection, tmpl, importing.SESSION.next_round("check"))
            committed = commit(connection, tmpl, importing.SESSION.next_round("commit"))
            by_display = lambda rs: {  # noqa: E731
                r.display: (r.status, r.reason, r.message, r.new_patient) for r in rs if r.kind == "patient"
            }
            return by_display(checked), by_display(committed)

        # Act
        only = run(conn, template, [(d, b, False) for d, b in patients_files])
        mixed = run(other, other_template, [(d, b, True) for d, b in formulas] + [(d, b, False) for d, b in patients_files])

    # Assert
    assert mixed == only
    assert only[0]["p2.xlsx"][1] == "name_mismatch"
    assert only[0]["p3.xlsx"][1] == "missing_required"
    assert only[0]["p4.xlsx"][1] == "duplicate"


def test_patient_prescription_inside_formula_folder_becomes_formula_with_patient_info_and_no_patient_rows(
    conn, tmp_path, template
):
    # Arrange
    root = tmp_path / "처방"
    (root / "서식").mkdir(parents=True)
    (root / "서식" / "x.xlsx").write_bytes(formula_xlsx(name="가상탕", patient=True))
    importing.SESSION.add_paths(importing.expand_paths([root]))
    sources = importing.SESSION.snapshot()[1]

    # Act
    checked = preview(conn, template, sources)
    done = commit(conn, template, importing.SESSION.next_round("commit"))

    # Assert
    assert [s.kind for s in sources] == ["formula"]
    assert checked[0].status == "ok" and checked[0].patient_info is True
    assert done[0].status == "imported" and done[0].kind == "formula" and done[0].patient_info is True
    assert table(conn, "SELECT COUNT(*) FROM prescription") == [(0,)]
    assert table(conn, "SELECT COUNT(*) FROM patient") == [(0,)]
    assert table(conn, "SELECT formula_name FROM user_formula") == [("가상탕",)]


@pytest.mark.parametrize("failure", [RuntimeError("boom"), sqlite3.OperationalError("locked")])
def test_formula_is_not_saved_when_patient_part_of_same_request_fails(conn, template, monkeypatch, failure):
    # Arrange
    patient = add(patient_xlsx(), "p.xlsx", formula=False)
    formula = add(formula_xlsx(name="가상탕"), "f.xlsx")
    preview(conn, template, [patient, formula])

    def boom(*args, **kwargs):
        raise failure

    monkeypatch.setattr(prescriptions, "insert_imported", boom)
    expected = importing.BatchFailed if isinstance(failure, RuntimeError) else sqlite3.OperationalError

    # Act
    with pytest.raises(expected):
        commit(conn, template, [patient, formula])

    # Assert
    assert table(conn, "SELECT COUNT(*) FROM user_formula") == [(0,)]
    assert table(conn, "SELECT COUNT(*) FROM prescription") == [(0,)]
    assert importing.SESSION.results[formula.id].status == "ok"  # 다시 누르면 이어서 저장된다


def test_rounds_without_formula_files_keep_insertion_order(conn, template):
    # Arrange
    sources = [add(patient_xlsx(chart=i, name=f"가명{i}", formula=f"처방{i}"), f"p{i}.xlsx", formula=False) for i in range(1, 5)]
    assert [s.id for s in importing.SESSION.next_round("check")] == [s.id for s in sources]

    # Act — 둘째·넷째만 확인한다
    preview(conn, template, [sources[1], sources[3]])

    # Assert
    assert [s.id for s in importing.SESSION.next_round("check")] == [sources[0].id, sources[2].id]
    assert [s.id for s in importing.SESSION.next_round("commit")] == [sources[1].id, sources[3].id]


# --------------------------------------------------------------------------- B. 분류


@pytest.mark.parametrize(
    "display, expected",
    [
        ("서식/a.xlsx", True),
        ("처방/서식/하위/a.xlsx", True),
        (unicodedata.normalize("NFD", "서식") + "/a.xlsx", True),
        ("처방/" + unicodedata.normalize("NFD", "서식") + "/a.xlsx", True),
        ("서식모음/a.xlsx", False),
        (" 서식/a.xlsx", False),
        ("서식.xlsx", False),
        ("처방/서식.xlsx", False),
        ("처방/서식", False),
        ("a.xlsx", False),
    ],
)
def test_in_formula_folder_matches_exact_nfc_folder_component_only(display, expected):
    assert importing.in_formula_folder(display) is expected


def test_add_paths_formula_true_makes_everything_formula_regardless_of_name(tmp_path):
    # Arrange
    entries = [("처방/a.xlsx", tmp_path / "a.xlsx"), ("b.xlsx", tmp_path / "b.xlsx")]

    # Act
    importing.SESSION.add_paths(entries, formula=True)

    # Assert
    assert {s.kind for s in importing.SESSION.snapshot()[1]} == {"formula"}


def test_picked_folder_itself_named_formula_folder_makes_files_below_formula(tmp_path):
    # Arrange
    root = tmp_path / "서식"
    (root / "하위").mkdir(parents=True)
    (root / "하위" / "a.xlsx").write_bytes(b"x")

    # Act
    importing.SESSION.add_paths(importing.expand_paths([root]))

    # Assert
    assert [s.kind for s in importing.SESSION.snapshot()[1]] == ["formula"]


# --------------------------------------------------------------------------- C. 묶음 안 중복·차례


def test_two_formula_files_with_same_name_are_both_name_repeated_and_not_saved(conn, template):
    # Arrange
    first = add(formula_xlsx(name="가상탕", herbs=(("감초", "", 1),)), "f1.xlsx")
    second = add(formula_xlsx(name="가상탕", herbs=(("황기", "", 2),)), "f2.xlsx")

    # Act
    checked = preview(conn, template, [first, second])
    done = commit(conn, template, importing.SESSION.next_round("commit"))

    # Assert
    assert checked[0].status == "ok"  # 먼저 본 것은 그 순간엔 ok였다가
    results = importing.SESSION.results
    assert (results[first.id].reason, results[second.id].reason) == ("name_repeated", "name_repeated")
    assert results[first.id].status == results[second.id].status == "skipped"
    assert done == []
    assert table(conn, "SELECT COUNT(*) FROM user_formula") == [(0,)]


def test_commit_given_name_repeated_ids_directly_saves_neither(conn, template):
    # Arrange — 화면이 차례(/next)를 따르지 않고 묶음 안 중복 번호를 직접 보낸다
    first = add(formula_xlsx(name="가상탕", herbs=(("감초", "", 1),)), "f1.xlsx")
    second = add(formula_xlsx(name="가상탕", herbs=(("황기", "", 2),)), "f2.xlsx")
    preview(conn, template, [first, second])

    # Act
    done = commit(conn, template, [first, second])

    # Assert — 어느 것도 넣지 않고 사유를 그대로 둔다(ADR-007 3-4)
    assert [(r.status, r.reason) for r in done] == [("skipped", "name_repeated")] * 2
    assert table(conn, "SELECT COUNT(*) FROM user_formula") == [(0,)]


def test_name_repeated_reaches_back_to_file_checked_in_earlier_round(conn, template):
    # Arrange — 먼저 본 파일은 이전 차례에 확인됨
    first = add(formula_xlsx(name="가상탕"), "f1.xlsx")
    preview(conn, template, [first])
    second = add(formula_xlsx(name="가상탕"), "f2.xlsx")

    # Act
    preview(conn, template, [second], restart=False)

    # Assert
    assert importing.SESSION.results[first.id].reason == "name_repeated"
    assert importing.SESSION.results[second.id].reason == "name_repeated"


def test_same_name_added_after_import_is_name_taken_not_name_repeated(conn, template):
    # Arrange
    first = add(formula_xlsx(name="가상탕"), "f1.xlsx")
    preview(conn, template, [first])
    commit(conn, template, importing.SESSION.next_round("commit"))
    second = add(formula_xlsx(name="가상탕", herbs=(("황기", "", 2),)), "f2.xlsx")

    # Act
    result = preview(conn, template, [second], restart=False)[0]

    # Assert
    assert importing.SESSION.results[first.id].status == "imported"
    assert (result.status, result.reason) == ("skipped", "name_taken")


def test_check_round_picks_formula_before_patient_and_commit_holds_formula_while_unchecked_remain(conn, template):
    # Arrange — 넣은 순서: 환자, 서식1, 서식2
    patient = add(patient_xlsx(), "p.xlsx", formula=False)
    f1 = add(formula_xlsx(name="가상탕"), "f1.xlsx")
    f2 = add(formula_xlsx(name="가상환"), "f2.xlsx")
    assert [s.id for s in importing.SESSION.next_round("check")] == [f1.id, f2.id, patient.id]

    # Act — 서식 하나와 환자만 확인
    preview(conn, template, [f1, patient])

    # Assert — 확인 안 된 서식(f2)이 남아 서식은 보류
    assert [s.id for s in importing.SESSION.next_round("commit")] == [patient.id]
    assert importing.SESSION.formula_hold_note() == importing.FORMULA_HOLD_MESSAGE
    preview(conn, template, [f2], restart=False)
    assert importing.SESSION.formula_hold_note() is None
    assert {s.id for s in importing.SESSION.next_round("commit")} == {patient.id, f1.id, f2.id}


# --------------------------------------------------------------------------- D. 덮어쓰기 지문


def _seed(conn, **kw):
    return userformula.save(conn, draft(**kw), settings=snapshot(conn), overwrite=False)


def _herbs(conn):
    return table(conn, "SELECT herb_name FROM user_formula_item ORDER BY item_no")


def test_name_taken_stays_unsaved_until_overwrite_is_chosen_then_replaces(conn, template):
    # Arrange
    _seed(conn, name="가상탕", herb="감초")
    source = add(formula_xlsx(name="가상탕", herbs=(("황기", "", 2),)), "f.xlsx")
    checked = preview(conn, template, [source])[0]
    assert (checked.status, checked.reason, checked.overwrite) == ("skipped", "name_taken", False)

    # Act 1 — 덮어쓰기를 고르지 않은 채 억지로 가져오기
    unchosen = commit(conn, template, [source])[0]

    # Assert 1
    assert (unchosen.status, unchosen.reason) == ("skipped", "name_taken")
    assert _herbs(conn) == [("감초",)]

    # Act 2 — 체크 후 가져오기
    changed, count = importing.SESSION.set_overwrite([source.id], True)
    assert count == 1 and changed[0].status == "ok" and changed[0].overwrite is True
    assert [s.id for s in importing.SESSION.next_round("commit")] == [source.id]
    done = commit(conn, template, importing.SESSION.next_round("commit"))[0]

    # Assert 2
    assert (done.status, done.replaced, done.overwrite) == ("imported", True, True)
    assert _herbs(conn) == [("황기",)]
    assert table(conn, "SELECT COUNT(*) FROM user_formula") == [(1,)]


def test_overwrite_is_skipped_as_formula_changed_when_target_changed_after_preview(conn, template):
    # Arrange
    _seed(conn, name="가상탕", herb="감초")
    source = add(formula_xlsx(name="가상탕", herbs=(("황기", "", 2),)), "f.xlsx")
    preview(conn, template, [source])
    importing.SESSION.set_overwrite([source.id], True)
    userformula.save(conn, draft(name="가상탕", herb="인삼", don="3"), settings=snapshot(conn), overwrite=True)

    # Act
    result = commit(conn, template, [source])[0]

    # Assert — 사람이 본 판이 아니므로 덮지 않고 나중 판이 그대로
    assert (result.status, result.reason, result.overwrite) == ("skipped", "formula_changed", False)
    assert _herbs(conn) == [("인삼",)]


def test_set_overwrite_ignores_ids_that_are_not_name_taken(conn, template):
    # Arrange
    _seed(conn, name="가상탕")
    taken = add(formula_xlsx(name="가상탕"), "t.xlsx")
    fresh = add(formula_xlsx(name="가상환"), "n.xlsx")
    preview(conn, template, [taken, fresh])

    # Act
    changed, count = importing.SESSION.set_overwrite([fresh.id, 9999], True)

    # Assert
    assert (changed, count) == ([], 0)
    assert importing.SESSION.results[fresh.id].overwrite is False


def test_saving_template_clears_overwrite_choice_and_targets(conn, template):
    # Arrange
    _seed(conn, name="가상탕")
    source = add(formula_xlsx(name="가상탕"), "f.xlsx")
    preview(conn, template, [source])
    importing.SESSION.set_overwrite([source.id], True)

    # Act
    importing.SESSION.forget_checks()

    # Assert
    assert importing.SESSION.formula_targets == {}
    assert importing.SESSION.overwrite_selected() == 0
    assert source.id not in importing.SESSION.results


def test_skipped_listing_includes_checked_name_taken_and_splits_by_kind(conn, template):
    # Arrange
    _seed(conn, name="가상탕")
    taken = add(formula_xlsx(name="가상탕"), "t.xlsx")
    bad = add(b"not a zip", "bad.xlsx", formula=False)
    preview(conn, template, [taken, bad])
    importing.SESSION.set_overwrite([taken.id], True)

    # Act
    listed, by_reason = importing.SESSION.skipped()
    by_kind = importing.SESSION.skipped_by_kind()

    # Assert
    assert [r.id for r in listed] == [taken.id, bad.id]
    assert by_reason == {"name_taken": 1, "unreadable": 1}
    assert by_kind == {"patient": {"unreadable": 1}, "formula": {"name_taken": 1}}


# --------------------------------------------------------------------------- 판정 순서(저장 검증 코드)


@pytest.mark.parametrize(
    "kwargs, reason",
    [
        ({"name": ""}, "no_formula_name"),
        ({"herbs": ()}, "no_herbs"),
        ({"herbs": (("황기", "", "많이"),)}, "not_number"),
        ({"name": "가" * 41}, "too_long"),
    ],
)
def test_invalid_formula_file_is_skipped_with_save_check_code(conn, template, kwargs, reason):
    # Arrange
    source = add(formula_xlsx(**kwargs), "f.xlsx")

    # Act
    result = preview(conn, template, [source])[0]

    # Assert
    assert (result.status, result.reason) == ("skipped", reason)
    assert result.message


def test_invalid_file_does_not_take_part_in_name_repeated(conn, template):
    # Arrange — 같은 이름이지만 하나는 저장할 수 없는 파일(숫자 아님)
    good = add(formula_xlsx(name="가상탕"), "g.xlsx")
    bad = add(formula_xlsx(name="가상탕", herbs=(("황기", "", "많이"),)), "b.xlsx")

    # Act
    preview(conn, template, [good, bad])

    # Assert
    assert importing.SESSION.results[good.id].status == "ok"
    assert importing.SESSION.results[bad.id].reason == "not_number"


def test_userformula_check_and_blocked_codes_line_up_with_messages(conn):
    # Arrange
    bad = draft(name="", herb="황기", don="abc")

    # Act
    problems = userformula.check(bad, settings=snapshot(conn))
    with pytest.raises(userformula.Blocked) as caught:
        userformula.save(conn, bad, settings=snapshot(conn), overwrite=False)

    # Assert
    assert [p.code for p in problems] == ["no_formula_name", "not_number"]
    assert caught.value.codes == [p.code for p in problems]
    assert caught.value.reasons == [p.message for p in problems]
    assert userformula.check(draft(), settings=snapshot(conn)) == []


# --------------------------------------------------------------------------- E. 복용주의


def test_run_emphasized_union_rule():
    ns = drawing.NS_A

    def run(rpr: str):
        return etree.fromstring(f'<a:r xmlns:a="{ns}">{rpr}<a:t>x</a:t></a:r>')

    assert drawing.run_emphasized(run('<a:rPr b="1"/>')) is True
    assert drawing.run_emphasized(run('<a:rPr u="sng"/>')) is True
    assert drawing.run_emphasized(run('<a:rPr><a:solidFill><a:srgbClr val="FF0000"/></a:solidFill></a:rPr>')) is True
    assert drawing.run_emphasized(run('<a:rPr b="0" u="none"/>')) is False
    assert drawing.run_emphasized(run('<a:rPr><a:solidFill><a:srgbClr val="000000"/></a:solidFill></a:rPr>')) is False
    assert drawing.run_emphasized(run('<a:rPr><a:solidFill><a:sysClr val="windowText" lastClr="000000"/></a:solidFill></a:rPr>')) is False
    assert drawing.run_emphasized(run("<a:rPr/>")) is False
    assert drawing.run_emphasized(run("")) is False


def test_drawing_part_for_first_sheet_follows_relationships_and_gives_none_when_broken(tmp_path):
    # Arrange
    parts = zip_parts(published(tmp_path))
    broken = {k: v for k, v in parts.items() if not k.startswith("xl/worksheets/_rels/")}
    garbled = {**parts, "xl/_rels/workbook.xml.rels": b"<<<not xml"}

    # Act / Assert
    assert drawing.drawing_part_for_first_sheet(parts) == "xl/drawings/drawing1.xml"
    assert drawing.drawing_part_for_first_sheet(broken) is None
    assert drawing.drawing_part_for_first_sheet(garbled) is None
    assert drawing.drawing_part_for_first_sheet({}) is None


def test_published_file_with_some_cautions_is_read_and_stored_as_those_keys(conn, tmp_path, template):
    # Arrange
    source = add(published(tmp_path, caution_tags="alcohol,coffee"), "pub.xlsx")

    # Act
    checked = preview(conn, template, [source])[0]
    commit(conn, template, [source])

    # Assert
    assert (checked.status, checked.caution, checked.caution_note) == ("ok", "read", None)
    assert checked.patient_info is True  # 발행본에는 가짜 환자 칸이 차 있다
    assert table(conn, "SELECT caution_tags, caution_kept FROM user_formula") == [("alcohol,coffee", 0)]


def test_published_file_without_emphasis_is_none_and_applies_empty_cautions(conn, tmp_path, template):
    # Arrange
    source = add(published(tmp_path, caution_tags=""), "pub.xlsx")

    # Act
    checked = preview(conn, template, [source])[0]
    commit(conn, template, [source])
    formula_id = table(conn, "SELECT id FROM user_formula")[0][0]

    # Assert
    assert checked.caution == "none"
    assert table(conn, "SELECT caution_tags, caution_kept FROM user_formula") == [("", 0)]
    assert tuple(userformula.applied(conn, formula_id).caution_tags) == ()


def test_openpyxl_saved_file_is_unknown_and_kept_untouched_when_applied(conn, template):
    # Arrange
    source = add(formula_xlsx(name="가상탕"), "f.xlsx")

    # Act
    checked = preview(conn, template, [source])[0]
    done = commit(conn, template, [source])[0]
    formula_id = table(conn, "SELECT id FROM user_formula")[0][0]

    # Assert
    assert checked.status == "ok" and checked.caution == "unknown"
    assert "복용주의를 읽지 못했습니다" in checked.caution_note and "복용주의 도형 없음" in checked.caution_note
    assert (done.status, done.caution) == ("imported", "unknown")
    assert table(conn, "SELECT caution_tags, caution_kept FROM user_formula") == [("", 1)]
    assert userformula.applied(conn, formula_id).caution_tags is None
    assert [c.caution_kept for c in userformula.search(conn, "가상")] == [True]
    flagged, truncated = importing.SESSION.formula_flags()
    assert [r.id for r in flagged] == [source.id] and truncated is False


def _rewrite_drawing(parts: dict[str, bytes], edit) -> dict[str, bytes]:
    root = etree.fromstring(parts["xl/drawings/drawing1.xml"], drawing.PARSER)
    edit(root)
    return {**parts, "xl/drawings/drawing1.xml": etree.tostring(root)}


def test_read_cautions_unknown_when_one_label_changed(tmp_path):
    # Arrange
    parts = zip_parts(published(tmp_path, caution_tags="alcohol"))
    label = sheetmap.TAG_LABEL_BY_KEY["coffee"]

    def relabel(root):
        for _shape, runs, text in drawing.iter_shapes(root):
            if text == label:
                runs[0].find(f"{{{drawing.NS_A}}}t").text = "다른 글자"
                for extra in runs[1:]:
                    extra.find(f"{{{drawing.NS_A}}}t").text = ""

    # Act
    read = importformula.read_cautions(_rewrite_drawing(parts, relabel))

    # Assert
    assert (read.state, read.problem, read.keys) == ("unknown", "label_missing", ())


def test_read_cautions_unknown_when_all_nine_are_emphasized(tmp_path):
    # Arrange
    every = ",".join(key for key, _ in sheetmap.CAUTION_ITEMS)

    # Act
    read = importformula.read_cautions(zip_parts(published(tmp_path, caution_tags=every)))

    # Assert
    assert (read.state, read.problem) == ("unknown", "all_emphasized")


def test_read_cautions_without_drawing_is_unknown(tmp_path):
    parts = {k: v for k, v in zip_parts(published(tmp_path)).items() if not k.startswith("xl/drawings/")}

    read = importformula.read_cautions(parts)

    assert (read.state, read.problem) == ("unknown", "no_drawing")


# --------------------------------------------------------------------------- G. 로그 위생


def test_formula_import_logs_contain_no_names(conn, template, caplog, monkeypatch):
    # Arrange
    caplog.set_level(logging.DEBUG)
    ok = add(formula_xlsx(name="특이한처방명", herbs=(("특이약재", "", 1),)), "특이파일.xlsx")
    garbage = add(b"garbage", "깨진특이파일.xlsx")
    boom = add(formula_xlsx(name="터지는처방명"), "터지는파일.xlsx")
    preview(conn, template, [ok, garbage, boom])

    def explode(*args, **kwargs):
        raise RuntimeError("터지는처방명 특이파일")

    monkeypatch.setattr(userformula, "save", explode)

    # Act
    commit(conn, template, [ok, boom])

    # Assert
    text = caplog.text
    for secret in ("특이한처방명", "특이약재", "특이파일", "깨진특이파일", "터지는처방명", "터지는파일"):
        assert secret not in text
    assert "서식 가져오기" in text
    assert importing.SESSION.results[ok.id].reason == "import_failed"


# --------------------------------------------------------------------------- H. 다리


@pytest.mark.parametrize(
    "kind, expected", [("formula_files", "formula"), ("formula_folder", "formula"), ("files", "patient"), ("folder", "patient")]
)
def test_bridge_formula_kinds_add_paths_as_formula_even_without_formula_folder_name(tmp_path, kind, expected):
    # Arrange
    root = tmp_path / "일반폴더"
    root.mkdir()
    path = root / "a.xlsx"
    path.write_bytes(b"x")
    picked = [str(path)] if kind.endswith("files") else [str(root)]
    bridge = desktop.make_bridge("t", ORIGIN, lambda: f"{ORIGIN}/", lambda d: None, pick_import=lambda k: picked)

    # Act
    result = bridge.choose_import(kind)

    # Assert
    assert result == {"added": 1, "error": ""}
    assert [s.kind for s in importing.SESSION.snapshot()[1]] == [expected]
