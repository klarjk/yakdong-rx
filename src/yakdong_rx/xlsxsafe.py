"""xlsx(zip) 안전 검사의 공용 입구 — 발행의 서식 읽기와 가져오기가 함께 지난다(ADR-003 §4-1).

한쪽만 고쳐지는 날이 없게 상한과 DOCTYPE 거절을 여기 한 곳에 둔다.

- **압축 해제 총량 상한.** 항목의 선언 크기 합계로 먼저 본다 — 압축 폭탄이어도 메모리를 다
  먹으며 멈추지 않는다.
- **DOCTYPE·ENTITY 거절.** 엑셀이 만든 파트에는 DOCTYPE이 없다. 있으면 손댄 파일로 보고 읽지
  않는다 — 외부 개체·개체 폭탄의 입구를 파서에 닿기 전에 닫는다. 파트 이름이 아니라 내용으로
  본다(openpyxl은 rels가 가리키는 대로 열어 이름을 믿을 수 없다). 바이트 비교가 닿지 않는
  인코딩(UTF-16·UTF-32·EBCDIC, UTF-8 아닌 선언)의 XML은 그 자체로 거절한다 — 엑셀은 UTF-8로만 쓴다.
- **병합 범위 넓이 상한.** openpyxl은 병합 범위의 칸마다 객체를 만들어, 작은 파일 하나가 앱의 메모리를
  다 먹을 수 있다. 열기 전에 범위를 훑어 막는다.
- **칸 수 상한.** 병합이 없어도 칸(``<c>``) 하나하나가 객체가 된다 — 압축 해제 상한 안에서도 시트 하나가
  수백만 칸으로 풀린다. 같은 자리에서 칸 머리를 세어 막는다.

예외 메시지에 경로·파일 이름을 싣지 않는다(로그·화면으로 새지 않게).
"""
from __future__ import annotations

import io
import re
import zipfile
import zlib
from pathlib import Path

#: 압축 해제 총량 상한. 함께 배포하는 서식은 100KB 남짓, 처방 한 장 xlsx도 그 언저리다.
MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024

#: zip을 열고 읽을 때 손상·암호화·미지원 압축에서 나는 예외들.
ZIP_READ_ERRORS = (OSError, zipfile.BadZipFile, zlib.error, NotImplementedError, RuntimeError)

#: 병합 범위 넓이 합계 상한(칸 수). openpyxl은 열 때 병합 범위의 칸마다 객체를 만든다 — 처방전 한 장의
#: 병합은 수백 칸이다.
MAX_MERGED_CELLS = 100_000
#: 칸 수 합계 상한. 처방전 한 장은 수백 칸이다.
MAX_CELLS = 200_000
#: 접두사는 XML 이름 규칙대로 ``-``·``.``도 받는다 — 좁히면 ``<x-y:c>``로 세기를 피한다.
_CELL_TAG = re.compile(rb"<(?:[^\s/>:<]+:)?c[\s/>]")
_MERGE_REF = re.compile(rb"""<(?:\w+:)?mergeCell\b[^>]*?\bref\s*=\s*["']\$?([A-Za-z]{1,3})\$?(\d{1,7})(?::\$?([A-Za-z]{1,3})\$?(\d{1,7}))?""")

_UTF8_BOM = b"\xef\xbb\xbf"
#: XML 파서가 머리 바이트로 알아보는, ASCII와 호환되지 않는 인코딩의 표지 — BOM·NUL 섞인 "<"·EBCDIC "<?xm".
_FOREIGN_XML_HEADS = (
    b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff", b"\x00<", b"<\x00", b"\x00\x00\x00<", b"\x4c\x6f\xa7\x94",
)
_ENCODING_DECL = re.compile(rb"""<\?xml[^>]*?\bencoding\s*=\s*["']([^"']*)["']""")
_UTF8_NAMES = (b"utf-8", b"utf8")


class TooLarge(Exception):
    """압축을 풀면 상한을 넘는다. 메시지에 경로·이름이 없다."""


class Unsafe(Exception):
    """XML 파트에 DOCTYPE·ENTITY·낯선 인코딩이 있거나 병합 범위가 너무 넓거나 칸이 너무 많다. 메시지에 경로·이름이 없다."""


def _unsafe_part(data: bytes) -> bool:
    """이 파트를 XML 파서에 넘기면 안 되는가. ``<``로 시작하지 않는 파트는 이진(그림 등)으로 본다."""
    if data.startswith(_FOREIGN_XML_HEADS):
        return True
    text = (data[len(_UTF8_BOM):] if data.startswith(_UTF8_BOM) else data).lstrip()
    if not text.startswith(b"<"):
        return False
    declared = _ENCODING_DECL.match(text)
    if declared and declared.group(1).lower() not in _UTF8_NAMES:
        return True
    return b"<!DOCTYPE" in text or b"<!ENTITY" in text


def _column(letters: bytes) -> int:
    value = 0
    for letter in letters.upper():
        value = value * 26 + letter - 64
    return value


def _merged_cells(data: bytes) -> int:
    """파트 안 병합 범위들의 넓이 합계(칸 수)."""
    total = 0
    for first_col, first_row, last_col, last_row in _MERGE_REF.findall(data):
        if not last_col:
            total += 1
            continue
        cols = abs(_column(last_col) - _column(first_col)) + 1
        rows = abs(int(last_row) - int(first_row)) + 1
        total += cols * rows
    return total


def _too_many_cells(parts) -> bool:
    """칸 머리 수가 :data:`MAX_CELLS`를 넘는가. 세면서 넘는 순간 멈춘다(일치 목록을 만들지 않는다)."""
    count = 0
    for data in parts:
        for _match in _CELL_TAG.finditer(data):
            count += 1
            if count > MAX_CELLS:
                return True
    return False


def read_entries(source: Path | bytes) -> list[tuple[zipfile.ZipInfo, bytes]]:
    """선언 크기 합계 검사 → 전 항목 읽기 → 모든 파트의 DOCTYPE·ENTITY·인코딩·병합 넓이·칸 수 검사.

    항목 정보(``ZipInfo``)를 버리지 않는다 — 발행의 zip 다시 쓰기가 압축 방식·시각을 그대로
    옮긴다. 손상·암호화는 :data:`ZIP_READ_ERRORS`의 예외가 그대로 올라간다(부르는 쪽이 문장을 정한다).
    항목을 디스크에 풀지 않으므로 항목 이름의 경로 탈출은 닿지 않는다.
    """
    handle = io.BytesIO(source) if isinstance(source, (bytes, bytearray)) else source
    with zipfile.ZipFile(handle, "r") as archive:
        infos = archive.infolist()
        if sum(info.file_size for info in infos) > MAX_UNCOMPRESSED_BYTES:
            raise TooLarge("too large")
        entries = [(info, archive.read(info.filename)) for info in infos]
    if any(_unsafe_part(data) for _info, data in entries):
        raise Unsafe("doctype")
    if sum(_merged_cells(data) for _info, data in entries) > MAX_MERGED_CELLS:
        raise Unsafe("merge")
    if _too_many_cells(data for _info, data in entries):
        raise Unsafe("cells")
    return entries
