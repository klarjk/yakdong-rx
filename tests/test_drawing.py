"""도형 파트 공용 접근(drawing) 테스트 — 판독 키 일치와 XML 파서 안전."""
import _textnorm_stand_in  # noqa: F401 — 001-N4 합류 때 삭제

import unicodedata
import zipfile
from pathlib import Path

from lxml import etree

from yakdong_rx import drawing, sheetmap

TEMPLATE = Path(drawing.__file__).parent / "resources" / "처방전.xlsx"

_WRAP = (
    '<xdr:wsDr xmlns:xdr="{xdr}" xmlns:a="{a}">{body}</xdr:wsDr>'
)


def _wrap(body: str) -> bytes:
    return _WRAP.format(xdr=drawing.NS_XDR, a=drawing.NS_A, body=body).encode("utf-8")


def _sp(*run_texts: str) -> str:
    runs = "".join(f"<a:r><a:rPr/><a:t>{t}</a:t></a:r>" for t in run_texts)
    return f"<xdr:sp><xdr:txBody><a:p>{runs}</a:p></xdr:txBody></xdr:sp>"


def _template_shapes():
    with zipfile.ZipFile(TEMPLATE) as z:
        xml = z.read(drawing.DRAWING_PART)
    root = etree.fromstring(xml, parser=drawing.PARSER)
    return list(drawing.iter_shapes(root))


def test_template_shape_texts_match_tag_labels_exactly():
    # Arrange
    expected = list(sheetmap.TAG_LABEL_BY_KEY.values())

    # Act
    texts = [text for _shape, _runs, text in _template_shapes()]

    # Assert — 집합과 개수가 모두 같아야 판독 키가 어긋나지 않는다
    assert len(texts) == 12
    assert len(set(texts)) == 12
    assert set(texts) == set(expected)


def test_iter_shapes_joins_split_runs_into_one_text():
    # Arrange
    root = etree.fromstring(_wrap(_sp("자극성 음식(", "매운음식", ",", "짠음식", ")")), parser=drawing.PARSER)

    # Act
    result = list(drawing.iter_shapes(root))

    # Assert
    assert len(result) == 1
    _shape, runs, text = result[0]
    assert len(runs) == 5
    assert text == "자극성 음식(매운음식,짠음식)"


def test_iter_shapes_returns_nfc_text_for_decomposed_hangul():
    # Arrange
    nfd = unicodedata.normalize("NFD", "닭고기")
    assert nfd != "닭고기"
    root = etree.fromstring(_wrap(_sp(nfd)), parser=drawing.PARSER)

    # Act
    (_shape, _runs, text), = drawing.iter_shapes(root)

    # Assert
    assert text == "닭고기"


def test_iter_shapes_skips_shapes_without_runs():
    # Arrange
    body = "<xdr:sp><xdr:txBody><a:p/></xdr:txBody></xdr:sp>" + _sp("술")
    root = etree.fromstring(_wrap(body), parser=drawing.PARSER)

    # Act
    texts = [t for _s, _r, t in drawing.iter_shapes(root)]

    # Assert
    assert texts == ["술"]


def test_parser_does_not_resolve_external_entities(tmp_path):
    # Arrange
    secret_file = tmp_path / "secret.txt"
    secret_file.write_text("TOP-SECRET-VALUE", encoding="utf-8")
    xml = (
        f'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY xxe SYSTEM "{secret_file.as_uri()}">]>'
        "<r>&xxe;</r>"
    ).encode("utf-8")

    # Act
    root = etree.fromstring(xml, parser=drawing.PARSER)

    # Assert
    assert "TOP-SECRET-VALUE" not in "".join(root.itertext())
    assert b"TOP-SECRET-VALUE" not in etree.tostring(root)
