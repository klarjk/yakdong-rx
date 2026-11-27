"""처방전 xlsx의 **도형 파트**(`xl/drawings/drawing1.xml`) 공용 접근.

복용주의 9 + 참고 3 = 항목 12개는 시트 셀이 아니라 도형(글상자)이다. 발행
(`export._patch_drawing_xml`)이 강조를 쓰는 자리이고, 나중에 발행물을 다시 읽는 쪽
(DEV_PLAN-002 마이그레이션)도 같은 XML을 같은 방식으로 짚어야 한다.

**이 모듈이 있는 이유는 원본에서 그 "같은 방식"이 두 벌이었기 때문이다.** 읽기만 NFC
정규화하고 쓰기는 하지 않아, 같은 글자가 코드포인트 표현만 다르면 한쪽은 도형을 짚고 다른
쪽은 못 짚었다(한글은 자모 분해형이 macOS 경로·붙여넣기로 실제로 들어온다). 정규화를
:func:`iter_shapes` 안에 두어 **한쪽만 빠뜨릴 수 없게** 만든다.

도형은 이름(`Rectangle 4` 등)이 뜻을 담지 않아 **글자가 유일한 단서다** — 라벨 정본은
`sheetmap.TAG_LABEL_BY_KEY`이고 이 모듈은 그것을 알지 못한다(짚는 일은 호출자 몫). 여기서
하는 일은 "도형 하나 = 런 목록 + 이어붙인 글자"까지다.
"""

from __future__ import annotations

import posixpath
from typing import Iterator

from lxml import etree

from . import textnorm

# 서식은 시트가 하나뿐이라 `drawing1.xml` 고정이다.
DRAWING_PART = "xl/drawings/drawing1.xml"

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"

# XML 파서를 **명시 생성한다.** lxml 기본값도 외부 엔티티를 해석하지 않고 네트워크도 타지
# 않지만, 그 안전이 의존성 기본값에 얹혀 있으면 업그레이드 한 번에 조용히 뒤집힌다. 공개판은
# **남이 만든 xlsx**(사용자가 설정에서 꽂은 서식)를 열므로 보장을 코드 안에 둔다.
# 발행이 시트·도형 XML을 읽는 모든 자리가 이 파서 하나를 지난다 — 자리마다 새로 만들면
# 한쪽만 끄는 비대칭이 생긴다.
PARSER = etree.XMLParser(
    resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False
)


def iter_shapes(root) -> Iterator[tuple[object, list, str]]:
    """도형마다 ``(도형, 런 목록, 이어붙인 글자)``를 돌려준다. 글자는 NFC 정규화된다.

    한 항목이 런 여러 개로 쪼개진 경우(``자극성 음식(매운음식,짠음식)``는 6개)를 하나로
    이어 붙이는 것이 핵심이다 — 런 단위로 보면 어떤 도형도 라벨과 같지 않다.

    런이 없는 도형(장식용 도형·이미지)은 건너뛴다. 글자가 없으면 짚을 수도, 칠할 수도 없다.
    """
    for shape in root.iter(f"{{{NS_XDR}}}sp"):
        runs = list(shape.iter(f"{{{NS_A}}}r"))
        if not runs:
            continue
        yield shape, runs, textnorm.nfc("".join((run.findtext(f"{{{NS_A}}}t") or "") for run in runs))


# --------------------------------------------------------------------------- 남이 만든 xlsx 읽기(ADR-007 6절)


def _relations(parts: dict[str, bytes], rels_name: str) -> dict[str, tuple[str, str]]:
    """관계 파트 → ``{관계 번호: (종류, 대상)}``. 바깥 대상(``TargetMode="External"``)은 뺀다."""
    root = etree.fromstring(parts[rels_name], PARSER)
    out: dict[str, tuple[str, str]] = {}
    for rel in root.iter(f"{{{NS_PKG_REL}}}Relationship"):
        if rel.get("TargetMode") == "External":
            continue
        rid, target = rel.get("Id"), rel.get("Target")
        if rid and target:
            out[rid] = (rel.get("Type") or "", target)
    return out


def _resolve(base_dir: str, target: str, parts: dict[str, bytes]) -> str | None:
    """관계 대상 → 꾸러미 안 파트 이름. 꾸러미에 없거나 꾸러미 밖으로 나가면 ``None``."""
    path = target.lstrip("/") if target.startswith("/") else posixpath.join(base_dir, target)
    path = posixpath.normpath(path)
    if path == ".." or path.startswith("../") or path.startswith("/"):
        return None
    return path if path in parts else None


def drawing_part_for_first_sheet(parts: dict[str, bytes]) -> str | None:
    """첫 워크시트의 도형 파트 이름을 시트 관계로 찾는다. 어느 단계든 없거나 깨졌으면 ``None``.

    ``parts``는 ``xlsxsafe.read_entries``를 지난 항목(이름 → 바이트)이다 — 압축을 다시 풀지 않는다.
    발행의 고정 경로 :data:`DRAWING_PART`와 달리 남이 만든 파일은 파트 이름을 믿을 수 없다.
    첫 시트는 가져오기가 값을 읽는 ``wb.worksheets[0]``과 같다(차트 시트는 건너뛴다).
    """
    try:
        book = etree.fromstring(parts["xl/workbook.xml"], PARSER)
        book_rels = _relations(parts, "xl/_rels/workbook.xml.rels")
        sheet_part: str | None = None
        for sheet in book.iter(f"{{{NS_MAIN}}}sheet"):
            rel = book_rels.get(sheet.get(f"{{{NS_R}}}id") or "")
            if rel is None or not rel[0].endswith("/worksheet"):
                continue
            sheet_part = _resolve("xl", rel[1], parts)
            break
        if sheet_part is None:
            return None
        found = etree.fromstring(parts[sheet_part], PARSER).find(f"{{{NS_MAIN}}}drawing")
        if found is None:
            return None
        folder, name = posixpath.split(sheet_part)
        rel = _relations(parts, f"{folder}/_rels/{name}.rels").get(found.get(f"{{{NS_R}}}id") or "")
        if rel is None:
            return None
        return _resolve(folder, rel[1], parts)
    except Exception:  # noqa: BLE001 - 남이 만든 파일: 어떤 실패든 「도형 없음」이다
        return None


def run_emphasized(run) -> bool:
    """글자 조각(``a:r``)이 강조인가 — 굵게·밑줄·검정 아닌 글자색 중 하나라도(합집합, 007-N1).

    발행(``export._patch_drawing_xml``)이 쓰는 강조는 굵게 + 색(흑백은 + 밑줄)이고, 손으로 고친
    파일은 그중 일부만 남길 수 있어 셋을 따로 본다.
    """
    rpr = run.find(f"{{{NS_A}}}rPr")
    if rpr is None:
        return False
    if rpr.get("b") in ("1", "true"):
        return True
    underline = rpr.get("u")
    if underline is not None and underline != "none":
        return True
    fill = rpr.find(f"{{{NS_A}}}solidFill")
    color = None if fill is None else next((c for c in fill if isinstance(c.tag, str)), None)
    if color is None:
        return False
    kind = etree.QName(color).localname
    if kind == "srgbClr":
        return (color.get("val") or "").upper() != "000000"
    if kind == "sysClr":
        return not (color.get("val") == "windowText" or (color.get("lastClr") or "").upper() == "000000")
    return True
