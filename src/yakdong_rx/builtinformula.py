"""기본 서식(``formula_template``) 적재 — 자료 파일 묶음을 기동 때 한 트랜잭션으로 갈아끼운다(ADR-008).

**이 모듈의 :func:`sync`가 ``formula_template``·``formula_template_item``의 유일한 쓰기 경로다.** 기동 게이트
바로 뒤 lifespan에서만 불리므로 실행 중에는 두 표가 바뀌지 않는다 — 화면이 쥔 기본 서식 번호가 다른 처방을
가리키지 않는 근거다(결정 5). lifespan 밖에서 부르는 경로를 만들면 그 근거가 무너진다.

- 지문(자료 파일 이름·바이트의 sha256)이 DB의 ``builtin_formula_state``와 같으면 아무것도 쓰지 않는다.
- 다르면 지우기·넣기·지문 기록을 한 트랜잭션으로 한다. 실패하면 되돌리고 종류만 로그에 남긴 뒤 기동을 계속한다.
- 정규화는 찾기·내 서식과 같은 함수(``textnorm.clean``·``rules.parse_number``)를 지난다. 자체 변환을 두지 않는다.
- 첩수·용량·포수·환산·복용주의·그램은 싣지 않는다(NULL) — 얹어도 처방전의 현재 값을 건드리지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Sequence

from yakdong_rx import config, db, rules, textnorm

logger = logging.getLogger(__name__)


def fingerprint(files: Sequence[Path]) -> str:
    """자료 파일 묶음의 지문. 목록이 비면 ``""``(새 DB의 기록과 같다 — 아무것도 쓰지 않는다)."""
    if not files:
        return ""
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.name.encode("utf-8") + b"\0")
        digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()


def _rows(files: Sequence[Path]) -> list[tuple[str, str, list[tuple[int, str, str | None, float | None]]]]:
    """자료 파일 → (처방명, 출전, 약재 행) 목록. 트랜잭션 밖에서 다 만든다."""
    formulas = []
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        book = textnorm.clean(data["book"])
        for formula in data["formulas"]:
            items = [
                (
                    number,
                    textnorm.clean(item["herb"]),
                    textnorm.clean(item["processing"]) or None,
                    rules.parse_number(item["don"]),
                )
                for number, item in enumerate(formula["items"], start=1)
            ]
            formulas.append((textnorm.clean(formula["name"]), book, items))
    return formulas


def sync(path: Path | str | None = None) -> bool:
    """자료 지문이 DB 기록과 다르면 기본 서식을 통째로 갈아끼운다. 갈아끼웠으면 참.

    어떤 실패도 기동을 막지 않는다 — 기본 서식은 진료에 없어도 되는 편의다. 실패하면 직전 판이 남고
    지문이 그대로라 다음 기동이 다시 시도한다.
    """
    files = tuple(config.BUILTIN_FORMULA_FILES)
    try:
        wanted = fingerprint(files)
        with db.connect(path) as conn:
            stored = conn.execute("SELECT fingerprint FROM builtin_formula_state WHERE id = 1").fetchone()
            if stored is not None and stored[0] == wanted:
                return False
            formulas = _rows(files)
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute("DELETE FROM formula_template")
                for name, source, items in formulas:
                    cursor = conn.execute(
                        "INSERT INTO formula_template (formula_name, formula_source) VALUES (?, ?)",
                        (name, source),
                    )
                    template_id = cursor.lastrowid
                    conn.executemany(
                        "INSERT INTO formula_template_item (template_id, item_no, herb_name, processing, don) "
                        "VALUES (?, ?, ?, ?, ?)",
                        [(template_id, *item) for item in items],
                    )
                conn.execute(
                    "UPDATE builtin_formula_state SET fingerprint = ? WHERE id = 1", (wanted,)
                )
            except BaseException:
                conn.rollback()
                raise
            conn.commit()
    except Exception as exc:
        logger.warning("기본 서식 적재 실패 (reason=%s)", type(exc).__name__)
        return False
    logger.info("기본 서식 적재 (formulas=%d)", len(formulas))
    return True
