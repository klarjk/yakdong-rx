"""약재명 자동완성 검색.

- 후보의 출처는 **과거 처방 이력**(``prescription_item.herb_name``) 하나다. 자주 쓰인 약재가
  위에 오도록 사용 횟수로 정렬한다. 하드코딩한 약재 사전은 두지 않는다 — 사용자가 실제로
  쓰는 약재 목록이 곧 이력이다.
- **이력이 비어 있는 새 사용자에게는 후보가 하나도 없다. 그것이 정상이다**(계획서 결정 8).
  출처가 불분명한 이명 대조 자료를 싣지 않기로 했다.
- **금지: 이명(異名)에 의한 자동 치환.** 널리 쓰이는 대조표에도 서로 다른 약재를 잇는 짝이
  섞여 있고(원본에서 실제로 한 건이 나왔다), 자동으로 바꾸면 사용자가 입력하지 않은 다른
  약재가 처방에 조용히 들어간다. 입력칸에 들어가는 값은 **사용자가 후보에서 명시적으로 고른
  것**뿐이다. 이명 보조를 되살리더라도 바꿔치기 경로는 만들지 않는다.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from yakdong_rx import textnorm

# 질의어 길이 상한. 화면 입력칸 하나가 이보다 길 일이 없다.
_MAX_QUERY_LEN = 40
_DEFAULT_LIMIT = 8


@dataclass(frozen=True)
class HerbSuggestion:
    name: str       # 입력칸에 들어갈 약재명(이력에 저장된 그대로)
    use_count: int  # 과거 처방에서 쓰인 횟수 (정렬 근거)


def _escape_like(value: str) -> str:
    """SQLite ``LIKE`` 패턴에 넣기 전 이스케이프한다 (``ESCAPE '\\'`` 절과 짝을 이룬다).

    이스케이프 문자 자체부터 먼저 처리해야 순서가 꼬이지 않는다.
    """
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_herbs(
    conn: sqlite3.Connection, query: str | None, limit: int = _DEFAULT_LIMIT
) -> list[HerbSuggestion]:
    """``query``가 들어 있는 약재명 후보를 접두 일치 우선·사용 횟수 내림차순으로 최대
    ``limit``개 돌려준다.

    - 빈 질의어·공백만 있는 질의어는 빈 목록이다(전체 목록을 쏟아내지 않는다).
    - 질의어는 저장 경로와 같은 :func:`textnorm.clean`을 지난다 — 저장이 NFC로 넣은 값을
      맥 입력기 유래 NFD 질의어로 찾지 못하는 비대칭을 막는다.
    - 삭제 표시된 처방의 약재도 후보에 든다. 약재명은 환자 정보가 아니고, 지운 처방이라도
      그 약재를 쓴 사실은 남는다(원본과 같다).
    """
    if not query:
        return []
    # 정규화 전에 한 번 잘라 큰 입력을 정규화하지 않는다. NFD 한글 한 글자가 코드포인트 셋까지
    # 늘어나므로 넉넉히 네 배를 남기고, 정규화 뒤 상한으로 다시 자른다.
    stripped = textnorm.clean(str(query)[: _MAX_QUERY_LEN * 4])[:_MAX_QUERY_LEN].strip()
    if not stripped:
        return []

    pattern = f"%{_escape_like(stripped)}%"
    rows = conn.execute(
        "SELECT herb_name, COUNT(*) AS use_count FROM prescription_item "
        "WHERE herb_name LIKE ? ESCAPE '\\' GROUP BY herb_name",
        (pattern,),
    ).fetchall()

    candidates = [
        (HerbSuggestion(name=row["herb_name"], use_count=row["use_count"]),
         row["herb_name"].startswith(stripped))
        for row in rows
        if row["herb_name"]
    ]
    candidates.sort(key=lambda pair: (not pair[1], -pair[0].use_count, pair[0].name))
    return [suggestion for suggestion, _ in candidates][:limit]


def unfamiliar(conn: sqlite3.Connection, names: Sequence[str]) -> list[str]:
    """``names`` 가운데 처방 이력에 같은 이름이 없는 것을 받은 순서대로, 겹침 없이 돌려준다.

    출처·정규화는 자동완성과 같다 — ``prescription_item.herb_name``(지운 처방 포함)이고 이름은
    :func:`textnorm.clean`을 지나 대조한다. **이름을 바꾸지 않는다** — 낯선 이름을 표시만 하려는
    읽기 함수다(ADR-004 결정 17-4).
    """
    wanted = list(dict.fromkeys(name for name in map(textnorm.clean, names) if name))
    if not wanted:
        return []
    placeholders = ", ".join("?" for _ in wanted)
    known = {
        row["herb_name"]
        for row in conn.execute(
            f"SELECT DISTINCT herb_name FROM prescription_item WHERE herb_name IN ({placeholders})",
            wanted,
        )
    }
    return [name for name in wanted if name not in known]
