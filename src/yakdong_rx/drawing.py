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

from typing import Iterator

from lxml import etree

from . import textnorm

# 서식은 시트가 하나뿐이라 `drawing1.xml` 고정이다.
DRAWING_PART = "xl/drawings/drawing1.xml"

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"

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
