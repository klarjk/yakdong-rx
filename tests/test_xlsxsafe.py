"""남이 만든 xlsx의 zip 안전 검사 — 크기 상한·DOCTYPE 거절. 가짜 값만 쓴다."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from yakdong_rx import xlsxsafe


def make_zip(parts: dict[str, bytes], compression=zipfile.ZIP_DEFLATED) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    return buffer.getvalue()


SAFE_XML = b'<?xml version="1.0"?><worksheet><sheetData/></worksheet>'


def test_returns_every_entry_with_its_zipinfo_and_bytes():
    data = make_zip({"xl/workbook.xml": SAFE_XML, "docProps/app.xml": SAFE_XML})

    entries = xlsxsafe.read_entries(data)

    assert [(info.filename, body) for info, body in entries] == [
        ("xl/workbook.xml", SAFE_XML),
        ("docProps/app.xml", SAFE_XML),
    ]
    assert all(isinstance(info, zipfile.ZipInfo) for info, _ in entries)


def test_reads_from_a_path_as_well_as_from_bytes(tmp_path: Path):
    path = tmp_path / "sample.xlsx"
    path.write_bytes(make_zip({"xl/workbook.xml": SAFE_XML}))

    entries = xlsxsafe.read_entries(path)

    assert len(entries) == 1


@pytest.mark.parametrize("marker", [b"<!DOCTYPE", b"<!ENTITY"])
def test_rejects_xml_part_containing_doctype_or_entity(marker: bytes):
    hostile = b'<?xml version="1.0"?>' + marker + b' lol "x"><worksheet/>'
    data = make_zip({"xl/workbook.xml": SAFE_XML, "xl/worksheets/sheet1.xml": hostile})

    with pytest.raises(xlsxsafe.Unsafe):
        xlsxsafe.read_entries(data)


def test_rejects_doctype_in_rels_part():
    data = make_zip({"xl/_rels/workbook.xml.rels": b"<!DOCTYPE x><Relationships/>"})

    with pytest.raises(xlsxsafe.Unsafe):
        xlsxsafe.read_entries(data)


def test_does_not_scan_non_xml_parts_for_doctype():
    # 그림 같은 이진 파트에 우연히 같은 바이트열이 있어도 거절하지 않는다.
    data = make_zip({"xl/workbook.xml": SAFE_XML, "xl/media/image1.png": b"\x89PNG<!DOCTYPE"})

    entries = xlsxsafe.read_entries(data)

    assert len(entries) == 2


def test_rejects_doctype_in_xml_part_with_non_xml_name():
    # openpyxl은 파트를 이름이 아니라 rels·Content_Types가 가리키는 대로 연다.
    data = make_zip({"xl/book.dat": b'<?xml version="1.0"?><!DOCTYPE x><workbook/>'})

    with pytest.raises(xlsxsafe.Unsafe):
        xlsxsafe.read_entries(data)


@pytest.mark.parametrize("codec", ["utf-16", "utf-16-le", "utf-16-be", "utf-32"])
def test_rejects_xml_part_not_in_ascii_compatible_encoding(codec: str):
    # 바이트 비교로 DOCTYPE을 찾을 수 없는 인코딩은 그 자체로 거절한다. 엑셀은 UTF-8로만 쓴다.
    hostile = '<?xml version="1.0"?><!DOCTYPE x><worksheet/>'.encode(codec)
    data = make_zip({"xl/worksheets/sheet1.xml": hostile})

    with pytest.raises(xlsxsafe.Unsafe):
        xlsxsafe.read_entries(data)


def test_rejects_xml_part_declaring_non_utf8_encoding():
    # UTF-7에서는 "<"가 "+ADw-"로 숨는다 — 바이트 비교가 닿지 않는다.
    hostile = b'<?xml version="1.0" encoding="UTF-7"?>+ADwAIQ-DOCTYPE x+AD4-<worksheet/>'
    data = make_zip({"xl/worksheets/sheet1.xml": hostile})

    with pytest.raises(xlsxsafe.Unsafe):
        xlsxsafe.read_entries(data)


@pytest.mark.parametrize("declaration", [b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', b"<?xml version='1.0' encoding='utf-8'?>", b"\xef\xbb\xbf<?xml version=\"1.0\"?>"])
def test_accepts_utf8_xml_parts_as_excel_writes_them(declaration: bytes):
    data = make_zip({"xl/workbook.xml": declaration + b"<workbook/>"})

    assert len(xlsxsafe.read_entries(data)) == 1


@pytest.mark.parametrize("prefix", [b"", b"x:"])
def test_rejects_merge_range_too_wide_to_expand(prefix: bytes):
    # openpyxl은 병합 범위의 칸마다 객체를 만든다 — 1KB 파일 하나가 앱 전체의 메모리를 먹는다.
    sheet = b"<worksheet><" + prefix + b'mergeCells><' + prefix + b'mergeCell ref="A1:XFD1048576"/></' + prefix + b"mergeCells></worksheet>"
    data = make_zip({"xl/worksheets/sheet1.xml": sheet})

    with pytest.raises(xlsxsafe.Unsafe):
        xlsxsafe.read_entries(data)


def test_rejects_many_merge_ranges_adding_up_past_limit(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(xlsxsafe, "MAX_MERGED_CELLS", 10)
    sheet = b"<worksheet><mergeCells>" + b'<mergeCell ref="A1:B3"/>' * 2 + b"</mergeCells></worksheet>"  # 6 + 6

    with pytest.raises(xlsxsafe.Unsafe):
        xlsxsafe.read_entries(make_zip({"xl/worksheets/sheet1.xml": sheet}))


def test_accepts_ordinary_merges_like_the_prescription_form():
    sheet = b'<worksheet><mergeCells><mergeCell ref="A1:B1"/><mergeCell ref="C4:D4"/><mergeCell ref="F5"/></mergeCells></worksheet>'

    assert xlsxsafe.read_entries(make_zip({"xl/worksheets/sheet1.xml": sheet}))


def test_bundled_prescription_form_passes():
    from yakdong_rx import config

    assert xlsxsafe.read_entries(config.BUNDLED_TEMPLATE_PATH)


def test_rejects_when_declared_size_total_exceeds_limit(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(xlsxsafe, "MAX_UNCOMPRESSED_BYTES", 100)
    data = make_zip({"a.xml": b"x" * 60, "b.xml": b"y" * 41})

    with pytest.raises(xlsxsafe.TooLarge):
        xlsxsafe.read_entries(data)


def test_accepts_when_declared_size_total_equals_limit(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(xlsxsafe, "MAX_UNCOMPRESSED_BYTES", 100)
    data = make_zip({"a.xml": b"x" * 60, "b.xml": b"y" * 40})

    entries = xlsxsafe.read_entries(data)

    assert len(entries) == 2


def test_compression_bomb_is_rejected_by_declared_size_without_reading_it(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(xlsxsafe, "MAX_UNCOMPRESSED_BYTES", 1024)
    data = make_zip({"xl/big.xml": b"0" * 1_000_000})  # 압축하면 1KB 안팎

    assert len(data) < 5000
    with pytest.raises(xlsxsafe.TooLarge):
        xlsxsafe.read_entries(data)


@pytest.mark.parametrize("junk", [b"not a zip", b"", b"PK\x03\x04garbage-garbage-garbage"])
def test_broken_zip_raises_an_error_listed_in_zip_read_errors(junk: bytes):
    with pytest.raises(xlsxsafe.ZIP_READ_ERRORS):
        xlsxsafe.read_entries(junk)


def test_error_messages_do_not_carry_content_or_names():
    hostile = "<!DOCTYPE 홍길동_0001>".encode()
    data = make_zip({"xl/홍길동_0001.xml": hostile})

    with pytest.raises(xlsxsafe.Unsafe) as excinfo:
        xlsxsafe.read_entries(data)

    assert "홍길동" not in str(excinfo.value)
    assert "0001" not in str(excinfo.value)


def test_rejects_sheet_with_too_many_cells_to_build(monkeypatch: pytest.MonkeyPatch):
    # 병합이 없어도 칸 하나하나가 openpyxl 객체가 된다 — 50MB 안에서 수백만 칸으로 풀린다.
    monkeypatch.setattr(xlsxsafe, "MAX_CELLS", 10)
    cells = b"".join(b'<c r="A%d"/>' % i for i in range(1, 12))
    sheet = b"<worksheet><sheetData><row>" + cells + b"</row></sheetData></worksheet>"

    with pytest.raises(xlsxsafe.Unsafe):
        xlsxsafe.read_entries(make_zip({"xl/worksheets/sheet1.xml": sheet}))


def test_cell_count_ignores_look_alike_tags(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(xlsxsafe, "MAX_CELLS", 1)
    sheet = b'<worksheet><cols><col min="1"/></cols><sheetData><row><x:c r="A1"/></row></sheetData><c:chart/></worksheet>'

    assert xlsxsafe.read_entries(make_zip({"xl/worksheets/sheet1.xml": sheet}))


def test_cell_count_sees_prefixes_with_hyphen_or_dot(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(xlsxsafe, "MAX_CELLS", 2)
    sheet = b'<worksheet><sheetData><row><x-y:c r="A1"/><a.b:c r="B1"/><c r="C1"/></row></sheetData></worksheet>'

    with pytest.raises(xlsxsafe.Unsafe):
        xlsxsafe.read_entries(make_zip({"xl/worksheets/sheet1.xml": sheet}))
