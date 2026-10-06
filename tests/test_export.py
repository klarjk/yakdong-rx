"""처방전 발행(export) 테스트 — 발행물 zip을 열어 lxml로 좌표별 대조한다."""
import unicodedata
import zipfile
from pathlib import Path

import pytest
from lxml import etree

from yakdong_rx import drawing, export, sheetmap

TEMPLATE = Path(export.__file__).parent / "resources" / "처방전.xlsx"
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main", "a": drawing.NS_A}
M = "{%s}" % NS["m"]
A = "{%s}" % NS["a"]


# --------------------------------------------------------------------------- 헬퍼


def make_prescription(**overrides) -> dict:
    base = {
        "patient_no": "0001",
        "patient_name": "홍길동",
        "date": "2026-07-24",
        "formula_name": "가상탕",
        "formula_source": "가상출전",
        "reference": "참고사항",
        "etc_caution": "기타주의",
        "memo": "메모",
        "chub_count": 10,
        "dose_cc": 120,
        "po_count": 20,
        "don_to_gram": 4.0,
        "total_herb_g": 120.0,
        "total_liquid_cc": 1500,
        "total_liquid2_cc": 2000,
        "payment_amount": 100000,
        "payment_text": None,
        "payment_date": None,
        "payment_method": None,
        "caution_tags": "",
        "reference_tags": "",
    }
    base.update(overrides)
    return base


def make_items(n=2) -> list[dict]:
    names = ["감초", "생강", "대추", "인삼", "당귀"]
    return [
        {"herb_name": f"{names[i % 5]}{i // 5 or ''}", "processing": "법제", "don": 1.5 + i, "gram": 6.0 + i}
        for i in range(n)
    ]


def run_export(tmp_path, prescription=None, items=None, *, payment_print=False,
               mono_print=False, liquid2_enabled=True, template=TEMPLATE, name="out.xlsx"):
    target = tmp_path / name
    result = export.export_prescription(
        prescription if prescription is not None else make_prescription(),
        items if items is not None else make_items(),
        template=template, target=target,
        payment_print=payment_print, mono_print=mono_print, liquid2_enabled=liquid2_enabled,
    )
    return target, result


def read_part(path, part) -> bytes:
    with zipfile.ZipFile(path) as z:
        return z.read(part)


def cells(path) -> dict:
    root = etree.fromstring(read_part(path, export.SHEET_PART), parser=drawing.PARSER)
    return {c.get("r"): c for c in root.iter(M + "c")}


def num(cell):
    v = cell.find(M + "v")
    return None if v is None else v.text


def inline_text(cell):
    assert cell.get("t") == "inlineStr"
    return cell.find(f"{M}is/{M}t").text


def shared_strings() -> list[str]:
    root = etree.fromstring(read_part(TEMPLATE, "xl/sharedStrings.xml"), parser=drawing.PARSER)
    return ["".join(si.itertext()) for si in root.findall(M + "si")]


def shared_text(cell) -> str:
    assert cell.get("t") == "s"
    return shared_strings()[int(cell.find(M + "v").text)]


def shape_map(path) -> dict:
    """도형 글자 -> (런 목록)."""
    root = etree.fromstring(read_part(path, drawing.DRAWING_PART), parser=drawing.PARSER)
    return {text: runs for _s, runs, text in drawing.iter_shapes(root)}


def rpr_bytes(runs) -> list[bytes]:
    return [etree.tostring(r.find(A + "rPr")) for r in runs]


def rewrite_template(tmp_path, replacements: dict[str, tuple[bytes, bytes]], name="tpl.xlsx") -> Path:
    """서식 사본을 새로 만든다. replacements = {파트: (찾을 바이트, 바꿀 바이트)}."""
    out = tmp_path / name
    with zipfile.ZipFile(TEMPLATE) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename in replacements:
                old, new = replacements[info.filename]
                assert old in data
                data = data.replace(old, new, 1)
            zout.writestr(info, data)
    return out


# --------------------------------------------------------------------------- A. 함정 셋


def test_all_30_item_rows_have_cells_with_front_values_and_blank_tail(tmp_path):
    # Arrange
    items = make_items(2)

    # Act
    target, _ = run_export(tmp_path, items=items)
    c = cells(target)

    # Assert
    for row in range(sheetmap.ITEM_ROW_START, sheetmap.ITEM_ROW_END + 1):
        for col in "CDEF":
            assert f"{col}{row}" in c
    assert inline_text(c["C5"]) == "감초"
    assert inline_text(c["C6"]) == "생강"
    assert num(c["E5"]) == "1.5"
    assert num(c["F5"]) == "6"
    assert num(c["F6"]) == "7"
    for row in range(7, 35):
        assert len(c[f"C{row}"]) == 0 and c[f"C{row}"].get("t") is None
        assert len(c[f"D{row}"]) == 0
        assert len(c[f"E{row}"]) == 0


def test_empty_gram_slots_are_numeric_zero_not_empty_cells(tmp_path):
    # Act
    target, _ = run_export(tmp_path, items=make_items(2))
    c = cells(target)

    # Assert
    for row in range(7, 35):
        cell = c[f"F{row}"]
        assert cell.get("t") is None
        assert num(cell) == "0"


def test_f5_keeps_array_formula_together_with_cached_value(tmp_path):
    # Act
    target, _ = run_export(tmp_path)
    f5 = cells(target)["F5"]

    # Assert
    f = f5.find(M + "f")
    assert f is not None
    assert f.get("t") == "array"
    assert f.get("ref") == "F5:F34"
    assert num(f5) == "6"


# --------------------------------------------------------------------------- B. 수식 보존


def test_every_formula_cell_of_template_keeps_same_formula_and_gets_new_cache(tmp_path):
    # Arrange
    template_cells = cells(TEMPLATE)
    formula_coords = {k for k, c in template_cells.items() if c.find(M + "f") is not None}
    assert {"H27", "H28", "H30", "H31", "F5"} <= formula_coords

    # Act
    target, _ = run_export(tmp_path, make_prescription(), make_items(3))
    out = cells(target)

    # Assert
    for coord in formula_coords:
        before, after = template_cells[coord].find(M + "f"), out[coord].find(M + "f")
        assert after is not None, coord
        assert after.text == before.text
        assert dict(after.attrib) == dict(before.attrib)
        assert num(out[coord]) is not None
    assert num(out["H27"]) == "40"  # 환산1돈 4 x 첩수 10
    assert num(out["H28"]) == "120"
    assert num(out["H30"]) == "1500"
    assert num(out["H31"]) == "2000"
    for row, gram in zip((5, 6, 7), ("6", "7", "8")):
        assert num(out[f"F{row}"]) == gram


# --------------------------------------------------------------------------- C. 단일 셀


def test_chart_number_with_leading_zeros_becomes_number_and_text_stays_string(tmp_path):
    # Act
    t1, _ = run_export(tmp_path, make_prescription(patient_no="0001"), name="a.xlsx")
    t2, _ = run_export(tmp_path, make_prescription(patient_no="A-12"), name="b.xlsx")

    # Assert
    c1 = cells(t1)["C1"]
    assert c1.get("t") is None and num(c1) == "1"
    assert inline_text(cells(t2)["C1"]) == "A-12"


def test_date_is_excel_serial_and_unreadable_date_falls_back_to_text(tmp_path):
    # Act
    t1, _ = run_export(tmp_path, make_prescription(date="2026-07-24"), name="a.xlsx")
    t2, _ = run_export(tmp_path, make_prescription(date="2026/07/24"), name="b.xlsx")

    # Assert
    assert num(cells(t1)["G1"]) == "46227"
    assert inline_text(cells(t2)["G1"]) == "2026/07/24"


def test_h34_is_written_even_when_value_equals_template_default(tmp_path):
    # Act
    t1, _ = run_export(tmp_path, make_prescription(don_to_gram=4.0), name="a.xlsx")
    t2, _ = run_export(tmp_path, make_prescription(don_to_gram=3.75), name="b.xlsx")

    # Assert
    assert num(cells(t1)["H34"]) == "4"
    assert num(cells(t2)["H34"]) == "3.75"


def test_h31_is_zero_when_second_liquid_total_is_none(tmp_path):
    # Act
    target, _ = run_export(tmp_path, make_prescription(total_liquid2_cc=None))
    h31 = cells(target)["H31"]

    # Assert
    assert num(h31) == "0"
    assert h31.find(M + "f") is not None


@pytest.mark.parametrize("liquid2", [None, 0.0, 2000])
def test_second_liquid_line_is_blank_when_second_formula_is_disabled(tmp_path, liquid2):
    # 둘째 식을 끄면 화면처럼 종이에도 둘째 줄이 없어야 한다 — `0 cc`가 찍히면 안 된다.
    # 수식은 빈 글자를 내는 식으로 바꾼다 — 엑셀이 다시 계산해도 서식의 300이 살아나지 않고,
    # 계산 순서 파트(calcChain)가 가리키는 수식 칸도 그대로 남는다.
    # Act
    target, _ = run_export(
        tmp_path, make_prescription(total_liquid2_cc=liquid2), liquid2_enabled=False
    )
    out = cells(target)

    # Assert
    h31, i31 = out["H31"], out["I31"]
    assert h31.find(M + "f").text == '""'
    assert h31.get("t") == "str"
    assert h31.find(M + "v") is not None and not num(h31)
    assert i31.find(M + "v") is None and i31.find(M + "is") is None
    assert i31.get("s") == cells(TEMPLATE)["I31"].get("s")
    assert shared_text(out["I30"]) == "cc"


def test_f35_is_text_when_payment_text_exists_otherwise_number(tmp_path):
    # Act
    t1, _ = run_export(tmp_path, make_prescription(payment_text="자보"), name="a.xlsx")
    t2, _ = run_export(tmp_path, make_prescription(payment_text=None, payment_amount=50000), name="b.xlsx")

    # Assert
    assert inline_text(cells(t1)["F35"]) == "자보"
    f35 = cells(t2)["F35"]
    assert f35.get("t") is None and num(f35) == "50000"


def test_style_attribute_is_preserved_on_every_cell(tmp_path):
    # Arrange
    before = cells(TEMPLATE)

    # Act
    target, _ = run_export(
        tmp_path,
        make_prescription(payment_text="자보", payment_date="2026-09-02", payment_method="card"),
        make_items(3), payment_print=True,
    )
    after = cells(target)

    # Assert
    assert set(before) <= set(after)
    for coord, cell in before.items():
        assert after[coord].get("s") == cell.get("s"), coord


# --------------------------------------------------------------------------- D. 결제


def test_payment_date_is_written_with_exact_spacing(tmp_path):
    # Act
    target, _ = run_export(tmp_path, make_prescription(payment_date="2026-09-02"), payment_print=True)

    # Assert
    assert inline_text(cells(target)["B35"]) == "9 월   2 일"


def test_payment_date_with_two_digit_month_and_day(tmp_path):
    # Act
    target, _ = run_export(tmp_path, make_prescription(payment_date="2026-12-31"), payment_print=True)

    # Assert
    assert inline_text(cells(target)["B35"]) == "12 월   31 일"


def test_missing_payment_date_leaves_template_label_untouched(tmp_path):
    # Act
    target, _ = run_export(tmp_path, make_prescription(payment_date=None), payment_print=True)
    b35 = cells(target)["B35"]

    # Assert
    assert b35.get("t") == "s"
    assert num(b35) == num(cells(TEMPLATE)["B35"])
    assert shared_text(b35) == sheetmap.PAYMENT_DATE_BLANK_TEXT


@pytest.mark.parametrize(
    "method, expected",
    [("cash", "현금"), ("card", "카드"), (None, sheetmap.PAYMENT_METHOD_UNSET_TEXT)],
)
def test_payment_method_text_by_method(tmp_path, method, expected):
    # Act
    target, _ = run_export(tmp_path, make_prescription(payment_method=method), payment_print=True)
    h35 = cells(target)["H35"]

    # Assert
    text = inline_text(h35) if h35.get("t") == "inlineStr" else shared_text(h35)
    assert text == expected


def test_payment_print_off_keeps_labels_but_still_writes_amount(tmp_path):
    # Act
    target, _ = run_export(
        tmp_path,
        make_prescription(payment_date="2026-09-02", payment_method="cash", payment_amount=77000),
        payment_print=False,
    )
    c = cells(target)

    # Assert
    assert shared_text(c["B35"]) == sheetmap.PAYMENT_DATE_BLANK_TEXT
    assert shared_text(c["H35"]) == sheetmap.PAYMENT_METHOD_UNSET_TEXT
    assert num(c["F35"]) == "77000"


# --------------------------------------------------------------------------- E. 강조


def test_color_mode_paints_only_chosen_tags_red_and_bold(tmp_path):
    # Arrange
    template_shapes = shape_map(TEMPLATE)
    chosen = {"술", "응급"}

    # Act
    target, result = run_export(
        tmp_path, make_prescription(caution_tags="alcohol", reference_tags="emergency"), mono_print=False
    )
    out = shape_map(target)

    # Assert
    assert result.missing_highlights == 0 and result.warnings == []
    for text, runs in out.items():
        if text in chosen:
            for run in runs:
                rpr = run.find(A + "rPr")
                assert rpr.find(f"{A}solidFill/{A}srgbClr").get("val") == "FF0000"
                assert rpr.get("b") == "1"
                assert rpr.get("u") == "none"
        else:
            assert rpr_bytes(runs) == rpr_bytes(template_shapes[text]), text


def test_mono_mode_uses_black_bold_underline(tmp_path):
    # Act
    target, _ = run_export(tmp_path, make_prescription(caution_tags="coffee"), mono_print=True)
    runs = shape_map(target)["커피"]

    # Assert
    for run in runs:
        rpr = run.find(A + "rPr")
        assert rpr.find(f"{A}solidFill/{A}srgbClr").get("val") == "000000"
        assert rpr.get("b") == "1"
        assert rpr.get("u") == "sng"


@pytest.mark.parametrize("mono", [False, True])
def test_shape_texts_never_change_in_either_mode(tmp_path, mono):
    # Arrange
    all_caution = ",".join(k for k, _ in sheetmap.CAUTION_ITEMS)
    all_ref = ",".join(k for k, _ in sheetmap.REFERENCE_ITEMS)
    before = {t: [r.findtext(A + "t") for r in runs] for t, runs in shape_map(TEMPLATE).items()}

    # Act
    target, _ = run_export(
        tmp_path, make_prescription(caution_tags=all_caution, reference_tags=all_ref), mono_print=mono
    )
    after = {t: [r.findtext(A + "t") for r in runs] for t, runs in shape_map(target).items()}

    # Assert
    assert after == before


def test_multi_run_shape_is_painted_in_every_run(tmp_path):
    # Arrange
    label = sheetmap.TAG_LABEL_BY_KEY["spicy_salty"]
    assert len(shape_map(TEMPLATE)[label]) == 6

    # Act
    target, _ = run_export(tmp_path, make_prescription(caution_tags="spicy_salty"))
    runs = shape_map(target)[label]

    # Assert
    assert len(runs) == 6
    for run in runs:
        rpr = run.find(A + "rPr")
        assert rpr.find(f"{A}solidFill/{A}srgbClr").get("val") == "FF0000"
        assert rpr.get("b") == "1"


def test_unknown_tag_keys_are_ignored(tmp_path):
    # Arrange
    before = shape_map(TEMPLATE)

    # Act
    target, result = run_export(tmp_path, make_prescription(caution_tags="no_such_tag, ,alcohol"))
    out = shape_map(target)

    # Assert
    assert result.missing_highlights == 0 and result.warnings == []
    assert out["술"][0].find(A + "rPr").get("b") == "1"
    assert rpr_bytes(out["커피"]) == rpr_bytes(before["커피"])


def test_changed_shape_text_reports_one_missing_highlight_with_warning(tmp_path):
    # Arrange
    tpl = rewrite_template(
        tmp_path, {drawing.DRAWING_PART: ("<a:t>술</a:t>".encode(), "<a:t>줄</a:t>".encode())}
    )

    # Act
    _, result = run_export(tmp_path, make_prescription(caution_tags="alcohol"), template=tpl)

    # Assert
    assert result.missing_highlights == 1
    assert len(result.warnings) == 1


# --------------------------------------------------------------------------- F. 서식 밖 파트 보존


def test_all_parts_except_sheet_and_drawing_are_byte_identical(tmp_path):
    # Act
    target, _ = run_export(
        tmp_path, make_prescription(caution_tags="alcohol"), make_items(4)
    )

    # Assert
    with zipfile.ZipFile(TEMPLATE) as zt, zipfile.ZipFile(target) as zo:
        assert zo.namelist() == zt.namelist()
        for name in zt.namelist():
            if name in (export.SHEET_PART, export.DRAWING_PART):
                continue
            assert zo.read(name) == zt.read(name), name


# --------------------------------------------------------------------------- G. 실패 모드


def test_existing_target_is_rejected_and_left_untouched(tmp_path):
    # Arrange
    target = tmp_path / "out.xlsx"
    target.write_bytes(b"ORIGINAL")

    # Act / Assert
    with pytest.raises(export.ExportRejected):
        export.export_prescription(
            make_prescription(), make_items(), template=TEMPLATE, target=target,
            payment_print=False, mono_print=False, liquid2_enabled=True,
        )
    assert target.read_bytes() == b"ORIGINAL"
    assert [p.name for p in tmp_path.iterdir()] == ["out.xlsx"]


def test_missing_output_folder_is_rejected_without_creating_files(tmp_path):
    # Arrange
    target = tmp_path / "nope" / "out.xlsx"

    # Act / Assert
    with pytest.raises(export.ExportRejected):
        export.export_prescription(
            make_prescription(), make_items(), template=TEMPLATE, target=target,
            payment_print=False, mono_print=False, liquid2_enabled=True,
        )
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("kind", ["missing", "not_zip"])
def test_bad_template_is_rejected_and_leaves_no_target_or_temp(tmp_path, kind):
    # Arrange
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    tpl = tmp_path / "tpl.xlsx"
    if kind == "not_zip":
        tpl.write_bytes(b"this is not a zip")
    target = out_dir / "result.xlsx"

    # Act / Assert
    with pytest.raises(export.ExportRejected):
        export.export_prescription(
            make_prescription(), make_items(), template=tpl, target=target,
            payment_print=False, mono_print=False, liquid2_enabled=True,
        )
    assert list(out_dir.iterdir()) == []


def test_more_than_30_items_keeps_30_and_warns_once(tmp_path):
    # Act
    target, result = run_export(tmp_path, items=make_items(31))
    c = cells(target)

    # Assert
    assert len(result.warnings) == 1
    assert inline_text(c["C34"]) == make_items(31)[29]["herb_name"]
    assert num(c["F34"]) == "35"


# --------------------------------------------------------------------------- H. 보안


def test_sheet_xml_with_doctype_is_rejected_and_leaves_no_file(tmp_path):
    # Arrange
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET-VALUE", encoding="utf-8")
    doctype = f'<!DOCTYPE worksheet [<!ENTITY xxe SYSTEM "{secret.as_uri()}">]>'.encode()
    # DOCTYPE은 XML 선언 바로 뒤에, 개체 참조는 시트 데이터 안에 넣는다.
    with zipfile.ZipFile(TEMPLATE) as zin, zipfile.ZipFile(tmp_path / "evil.xlsx", "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == export.SHEET_PART:
                head, rest = data.split(b"?>", 1)
                data = head + b"?>" + doctype + rest.replace(b"<sheetData>", b"<sheetData>&xxe;", 1)
            zout.writestr(info, data)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    target = out_dir / "result.xlsx"

    # Act / Assert — 정상 xlsx 파트에는 DOCTYPE이 없다. 해석하지 않은 개체 참조가 발행물에
    # 남으면 엑셀이 손상 파일로 볼 수 있으므로 거절한다.
    with pytest.raises(export.ExportRejected):
        export.export_prescription(
            make_prescription(), make_items(), template=tmp_path / "evil.xlsx", target=target,
            payment_print=False, mono_print=False, liquid2_enabled=True,
        )
    assert list(out_dir.iterdir()) == []


def test_bundled_template_carries_no_local_save_path():
    # Arrange — 엑셀은 통합문서에 마지막 저장 폴더(`x15ac:absPath`)를 기록한다. 원본 서식에는
    # 병원 고유 폴더 이름이 든 경로가 남아 있었고, 이 파트는 발행물로 바이트 그대로 복사된다.
    with zipfile.ZipFile(TEMPLATE) as z:
        parts = {name: z.read(name) for name in z.namelist()}

    # Act / Assert
    assert b"absPath" not in parts["xl/workbook.xml"]
    for name, data in parts.items():
        assert b"/Users/" not in data, name
        assert b"C:\\Users\\" not in data, name


# --------------------------------------------------------------------------- I. 제어문자·정규화


def test_vertical_tab_in_memo_is_stripped_and_export_succeeds(tmp_path):
    # Act
    target, _ = run_export(tmp_path, make_prescription(memo="앞\x0b뒤"))

    # Assert
    assert inline_text(cells(target)["G17"]) == "앞뒤"


def test_decomposed_hangul_name_is_written_as_nfc(tmp_path):
    # Arrange
    nfd = unicodedata.normalize("NFD", "임꺽정")
    assert nfd != "임꺽정"

    # Act
    target, _ = run_export(tmp_path, make_prescription(patient_name=nfd))
    text = inline_text(cells(target)["B2"])

    # Assert
    assert text == "임꺽정"
    assert unicodedata.is_normalized("NFC", text)


# --------------------------------------------------------------------------- J. 보강 헬퍼


def build_template(tmp_path, transform, name="tpl.xlsx") -> Path:
    """서식 사본을 새로 만든다. transform(dict[파트 -> 바이트])이 바뀐 dict를 돌려준다."""
    with zipfile.ZipFile(TEMPLATE) as zin:
        infos = {i.filename: i for i in zin.infolist()}
        parts = transform({n: zin.read(n) for n in infos})
    out = tmp_path / name
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for part_name, data in parts.items():
            zout.writestr(part_name, data)
    return out


def out_dir_and_target(tmp_path):
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    return out_dir, out_dir / "result.xlsx"


def expect_rejected(template, target, prescription=None, **kwargs):
    with pytest.raises(export.ExportRejected):
        export.export_prescription(
            prescription if prescription is not None else make_prescription(), make_items(),
            template=template, target=target,
            payment_print=kwargs.get("payment_print", False), mono_print=False, liquid2_enabled=True,
        )


def drawing_with_shape_edit(tmp_path, label, edit, name="tpl.xlsx") -> Path:
    """label 도형의 XML을 edit(shape, runs)로 고친 서식."""
    def transform(parts):
        root = etree.fromstring(parts[drawing.DRAWING_PART], parser=drawing.PARSER)
        for shape, runs, text in drawing.iter_shapes(root):
            if text == label:
                edit(shape, runs)
        parts[drawing.DRAWING_PART] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        return parts
    return build_template(tmp_path, transform, name)


# --------------------------------------------------------------------------- K. 강조 보강


def test_mono_mode_leaves_other_shapes_byte_identical_and_has_no_red(tmp_path):
    # Arrange
    template_shapes = shape_map(TEMPLATE)
    chosen = {"술", "응급"}

    # Act
    target, result = run_export(
        tmp_path, make_prescription(caution_tags="alcohol", reference_tags="emergency"), mono_print=True
    )
    out = shape_map(target)

    # Assert
    assert result.missing_highlights == 0
    for text, runs in out.items():
        if text not in chosen:
            assert rpr_bytes(runs) == rpr_bytes(template_shapes[text]), text
    assert b"FF0000" not in read_part(target, drawing.DRAWING_PART)


def test_color_mode_has_no_underline_anywhere(tmp_path):
    # Act
    target, _ = run_export(tmp_path, make_prescription(caution_tags="alcohol,coffee"), mono_print=False)

    # Assert
    assert b'"sng"' not in read_part(target, drawing.DRAWING_PART)


def test_one_changed_letter_still_paints_other_shapes_and_keeps_rest_unchanged(tmp_path):
    # Arrange
    tpl = rewrite_template(
        tmp_path, {drawing.DRAWING_PART: ("<a:t>술</a:t>".encode(), "<a:t>줄</a:t>".encode())}
    )
    base = shape_map(tpl)

    # Act
    target, result = run_export(
        tmp_path, make_prescription(caution_tags="alcohol,coffee"), template=tpl, name="o.xlsx"
    )
    out = shape_map(target)

    # Assert
    assert result.missing_highlights == 1 and len(result.warnings) == 1
    for run in out["커피"]:
        rpr = run.find(A + "rPr")
        assert rpr.find(f"{A}solidFill/{A}srgbClr").get("val") == "FF0000"
        assert rpr.get("b") == "1"
    for text, runs in out.items():
        if text != "커피":
            assert rpr_bytes(runs) == rpr_bytes(base[text]), text


def test_template_without_drawing_part_publishes_with_one_warning_per_export(tmp_path):
    # Arrange
    tpl = build_template(tmp_path, lambda parts: {k: v for k, v in parts.items() if k != drawing.DRAWING_PART})

    # Act
    target, result = run_export(
        tmp_path, make_prescription(caution_tags="alcohol,coffee", reference_tags="emergency"),
        template=tpl, name="a.xlsx",
    )
    target2, result2 = run_export(tmp_path, make_prescription(), template=tpl, name="b.xlsx")

    # Assert
    assert target.is_file() and target2.is_file()
    assert result.missing_highlights == 3
    assert len(result.warnings) == 1
    assert result2.missing_highlights == 0 and result2.warnings == []


def test_shape_without_solid_fill_is_left_unchanged_and_reported(tmp_path):
    # Arrange
    def strip_fill(_shape, runs):
        rpr = runs[0].find(A + "rPr")
        rpr.remove(rpr.find(A + "solidFill"))
    tpl = drawing_with_shape_edit(tmp_path, "술", strip_fill)
    base = shape_map(tpl)

    # Act
    target, result = run_export(
        tmp_path, make_prescription(caution_tags="alcohol,coffee"), template=tpl, name="o.xlsx"
    )
    out = shape_map(target)

    # Assert
    assert result.missing_highlights == 1 and len(result.warnings) == 1
    assert rpr_bytes(out["술"]) == rpr_bytes(base["술"])
    assert out["커피"][0].find(f"{A}rPr/{A}solidFill/{A}srgbClr").get("val") == "FF0000"
    for text, runs in out.items():
        if text not in ("커피",):
            assert rpr_bytes(runs) == rpr_bytes(base[text]), text


def test_decomposed_label_in_tag_table_still_matches_shape(tmp_path, monkeypatch):
    # Arrange
    patched = dict(sheetmap.TAG_LABEL_BY_KEY)
    patched["alcohol"] = unicodedata.normalize("NFD", patched["alcohol"])
    assert patched["alcohol"] != sheetmap.TAG_LABEL_BY_KEY["alcohol"]
    monkeypatch.setattr(sheetmap, "TAG_LABEL_BY_KEY", patched)

    # Act
    target, result = run_export(tmp_path, make_prescription(caution_tags="alcohol"))

    # Assert
    assert result.missing_highlights == 0 and result.warnings == []
    assert shape_map(target)["술"][0].find(A + "rPr").get("b") == "1"


# --------------------------------------------------------------------------- L. 손상 서식


def test_drawing_part_with_doctype_is_rejected_when_a_tag_is_chosen(tmp_path):
    # Arrange
    def add_doctype(parts):
        head, rest = parts[drawing.DRAWING_PART].split(b"?>", 1)
        parts[drawing.DRAWING_PART] = head + b"?>" + b'<!DOCTYPE x [<!ENTITY e "v">]>' + rest
        return parts
    tpl = build_template(tmp_path, add_doctype)
    out_dir, target = out_dir_and_target(tmp_path)

    # Act / Assert
    expect_rejected(tpl, target, make_prescription(caution_tags="alcohol"))
    assert list(out_dir.iterdir()) == []


def test_sheet_without_sheet_data_is_rejected(tmp_path):
    # Arrange
    def drop_sheet_data(parts):
        root = etree.fromstring(parts[export.SHEET_PART], parser=drawing.PARSER)
        root.remove(root.find(M + "sheetData"))
        parts[export.SHEET_PART] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        return parts
    tpl = build_template(tmp_path, drop_sheet_data)
    out_dir, target = out_dir_and_target(tmp_path)

    # Act / Assert
    expect_rejected(tpl, target)
    assert list(out_dir.iterdir()) == []


def test_sheet_with_non_numeric_row_number_is_rejected(tmp_path):
    # Arrange
    def break_row(parts):
        data = parts[export.SHEET_PART]
        assert b'<row r="1"' in data
        parts[export.SHEET_PART] = data.replace(b'<row r="1"', b'<row r="x"', 1)
        return parts
    tpl = build_template(tmp_path, break_row)
    out_dir, target = out_dir_and_target(tmp_path)

    # Act / Assert
    expect_rejected(tpl, target)
    assert list(out_dir.iterdir()) == []


def test_corrupted_compressed_data_is_rejected_and_leaves_folder_empty(tmp_path):
    # Arrange — 중앙 디렉터리는 정상, styles.xml 압축 데이터 한 바이트만 뒤집는다.
    raw = bytearray(TEMPLATE.read_bytes())
    with zipfile.ZipFile(TEMPLATE) as z:
        info = z.getinfo("xl/styles.xml")
    assert info.compress_type == zipfile.ZIP_DEFLATED and info.compress_size > 8
    name_len = int.from_bytes(raw[info.header_offset + 26:info.header_offset + 28], "little")
    extra_len = int.from_bytes(raw[info.header_offset + 28:info.header_offset + 30], "little")
    data_start = info.header_offset + 30 + name_len + extra_len
    raw[data_start + info.compress_size // 2] ^= 0xFF
    tpl = tmp_path / "bad.xlsx"
    tpl.write_bytes(bytes(raw))
    out_dir, target = out_dir_and_target(tmp_path)

    # Act / Assert
    expect_rejected(tpl, target)
    assert list(out_dir.iterdir()) == []


def test_template_over_size_limit_is_rejected(tmp_path, monkeypatch):
    # Arrange
    monkeypatch.setattr(export.xlsxsafe, "MAX_UNCOMPRESSED_BYTES", 1000)
    out_dir, target = out_dir_and_target(tmp_path)

    # Act / Assert
    expect_rejected(TEMPLATE, target)
    assert list(out_dir.iterdir()) == []


# --------------------------------------------------------------------------- M. 임시 파일·놓기


def test_no_temp_file_left_after_success_and_unrelated_leftover_is_untouched(tmp_path):
    # Arrange
    leftover = tmp_path / "남은파일.tmp"
    leftover.write_bytes(b"KEEP")

    # Act
    target, _ = run_export(tmp_path)

    # Assert
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".발행중-")]
    assert leftover.read_bytes() == b"KEEP"
    assert target.is_file()


def test_no_temp_file_left_after_failed_place(tmp_path, monkeypatch):
    # Arrange
    def racing_link(src, dst, *a, **k):
        raise FileExistsError(dst)
    monkeypatch.setattr(export.os, "link", racing_link)
    leftover = tmp_path / ".발행중-다른것.tmp"
    leftover.write_bytes(b"KEEP")
    target = tmp_path / "out.xlsx"

    # Act / Assert
    expect_rejected(TEMPLATE, target)
    assert not target.exists()
    assert [p.name for p in tmp_path.iterdir()] == [".발행중-다른것.tmp"]
    assert leftover.read_bytes() == b"KEEP"


def test_link_reporting_existing_target_rejects_and_keeps_existing_content(tmp_path, monkeypatch):
    # Arrange — 확인 뒤 놓기 직전에 다른 쪽이 대상을 만든 경쟁 상황
    target = tmp_path / "out.xlsx"
    real_link = export.os.link

    def racing_link(src, dst, *a, **k):
        Path(dst).write_bytes(b"ORIGINAL")
        return real_link(src, dst, *a, **k)  # 대상이 있으므로 FileExistsError
    monkeypatch.setattr(export.os, "link", racing_link)

    # Act / Assert
    expect_rejected(TEMPLATE, target)
    assert target.read_bytes() == b"ORIGINAL"
    assert [p.name for p in tmp_path.iterdir()] == ["out.xlsx"]


def test_link_unsupported_volume_falls_back_to_rename(tmp_path, monkeypatch):
    # Arrange
    import errno
    calls = []

    def no_link(src, dst, *a, **k):
        calls.append(dst)
        raise OSError(errno.EXDEV, "cross-device")
    monkeypatch.setattr(export.os, "link", no_link)

    # Act
    target, _ = run_export(tmp_path)

    # Assert
    assert calls
    assert zipfile.is_zipfile(target)
    assert num(cells(target)["F5"]) == "6"
    assert [p.name for p in tmp_path.iterdir()] == ["out.xlsx"]


# --------------------------------------------------------------------------- N. 계산 셀·결제·차트·메모


def test_all_30_gram_cells_carry_gram_values_and_f5_keeps_formula(tmp_path):
    # Arrange
    items = [{"herb_name": f"약{i}", "processing": "", "don": 1.0, "gram": float(i + 1)} for i in range(30)]

    # Act
    target, result = run_export(tmp_path, items=items)
    c = cells(target)

    # Assert
    assert result.warnings == []
    for i in range(30):
        row = 5 + i
        assert num(c[f"F{row}"]) == str(i + 1), row
        assert c[f"F{row}"].get("t") is None
    assert c["F5"].find(M + "f").get("ref") == "F5:F34"
    assert inline_text(c["C34"]) == "약29"


@pytest.mark.parametrize("coord, key", [
    ("H28", "total_herb_g"), ("H30", "total_liquid_cc"), ("H31", "total_liquid2_cc"),
])
def test_none_totals_keep_formula_and_cache_zero(tmp_path, coord, key):
    # Act
    target, _ = run_export(tmp_path, make_prescription(**{key: None}))
    cell = cells(target)[coord]

    # Assert
    assert cell.find(M + "f") is not None
    assert cell.find(M + "f").text == cells(TEMPLATE)[coord].find(M + "f").text
    assert num(cell) == "0"


def test_unreadable_payment_date_keeps_label_and_warns_once(tmp_path):
    # Act
    target, result = run_export(
        tmp_path, make_prescription(payment_date="2026/13/45"), payment_print=True
    )
    b35 = cells(target)["B35"]

    # Assert
    assert shared_text(b35) == sheetmap.PAYMENT_DATE_BLANK_TEXT
    assert len(result.warnings) == 1 and "결제일" in result.warnings[0]


def test_unknown_payment_method_keeps_label_and_warns_once(tmp_path):
    # Act
    target, result = run_export(
        tmp_path, make_prescription(payment_method="bank"), payment_print=True
    )

    # Assert
    assert shared_text(cells(target)["H35"]) == sheetmap.PAYMENT_METHOD_UNSET_TEXT
    assert len(result.warnings) == 1


def test_payment_warnings_are_silent_when_payment_print_is_off(tmp_path):
    # Act
    _, result = run_export(
        tmp_path, make_prescription(payment_date="2026/13/45", payment_method="bank"), payment_print=False
    )

    # Assert
    assert result.warnings == []


def test_chart_number_over_15_digits_is_string_and_15_digits_is_number(tmp_path):
    # Act
    t16, _ = run_export(tmp_path, make_prescription(patient_no="1234567890123456"), name="a.xlsx")
    t15, _ = run_export(tmp_path, make_prescription(patient_no="123456789012345"), name="b.xlsx")

    # Assert
    assert inline_text(cells(t16)["C1"]) == "1234567890123456"
    c15 = cells(t15)["C1"]
    assert c15.get("t") is None and num(c15) == "123456789012345"


def test_lone_surrogate_in_memo_is_dropped_and_export_succeeds(tmp_path):
    # Act
    target, _ = run_export(tmp_path, make_prescription(memo="메\ud800모"))

    # Assert
    assert inline_text(cells(target)["G17"]) == "메모"
