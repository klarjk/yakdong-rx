"""엑셀 가져오기의 서식 갈래 — 서식 파일 판정·복용주의 도형 읽기·내 서식으로 넣기(ADR-007 3·4·6절).

규칙 넷.

1. **앞 판정(1~7)은 환자 갈래와 같은 코드(``importing.open_sheet``)를 지난다.** 서식 갈래에 열기·서식 일치
   규칙을 따로 두지 않는다.
2. **저장 검증은 ``userformula.check``·``save`` 하나다.** 길이·줄 수·숫자 규칙을 여기 두지 않는다. 그램은 파일에서
   받지 않고 서버가 돈수·환산으로 다시 계산한다. 약재 이름은 바꾸지 않는다.
3. **환자 칸은 있음 여부만 보고 버린다.** 날짜·차트번호·이름 값을 결과·세션·로그 어디에도 싣지 않는다.
4. **로그에 서식 이름·파일 이름·약재 이름·도형 글자를 남기지 않는다.** 묶음 개수와 예외 종류만 남긴다.

``importing``이 이 모듈을 함수 안에서 불러온다 — 이 모듈은 ``importing``을 머리에서 불러온다(순환 방지).
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from typing import Literal

from lxml import etree

from yakdong_rx import drawing, sheetmap, textnorm, userformula
from yakdong_rx import import_template as tpl
from yakdong_rx.importing import MESSAGES, SESSION, FileResult, Skip, Source, open_sheet
from yakdong_rx.prescriptions import DraftItem
from yakdong_rx.settings import Settings

logger = logging.getLogger(__name__)

#: 도형 글자(NFC) → 복용주의 키. 정본은 ``sheetmap.CAUTION_ITEMS`` 하나다. 참고 3개는 내 서식에 칸이 없어 짚지 않는다.
_LABEL_TO_KEY = {textnorm.nfc(label): key for key, label in sheetmap.CAUTION_ITEMS}
_CAUTION_KEYS = tuple(key for key, _ in sheetmap.CAUTION_ITEMS)

#: 복용주의를 못 읽은 사유 → 화면 문장에 넣는 말(ADR-007 6-4).
CAUTION_PROBLEMS = {
    "no_drawing": "복용주의 도형 없음",
    "label_missing": "복용주의 도형 글자가 서식과 다름",
    "duplicate_label": "같은 복용주의 도형이 둘 이상",
    "all_emphasized": "복용주의 9개가 모두 강조됨",
}
CAUTION_NOTE = "복용주의를 읽지 못했습니다({}) — 이 서식은 얹을 때 복용주의를 건드리지 않습니다."

#: 환자 칸 — 서식 갈래는 있음 여부만 본다(ADR-007 4-3).
_PATIENT_FIELDS = ("date", "chart_no", "name")


@dataclass(frozen=True)
class CautionRead:
    """복용주의 도형 읽기 결과. ``unknown``이면 ``problem``에 사유가 있고 ``keys``는 비었다."""

    state: Literal["read", "none", "unknown"]
    keys: tuple[str, ...] = ()
    problem: str | None = None


@dataclass(frozen=True)
class FormulaRecord:
    """서식 파일 하나에서 읽은 것. 환자 칸 값은 없다(있음 여부만 결과에 실린다)."""

    draft: userformula.Draft
    #: 같은 이름 내 서식의 ``(번호, 지문)`` — 순서 11에 걸렸을 때만.
    target: tuple[int, str] | None = None
    #: 미리보기에서 먼저 같은 이름을 가진 파일 번호 — 순서 10에 걸렸을 때만.
    repeat_of: int | None = None


# --------------------------------------------------------------------------- 복용주의(6절)


def _unknown(problem: str) -> CautionRead:
    return CautionRead("unknown", (), problem)


def read_cautions(parts: dict[str, bytes]) -> CautionRead:
    """복용주의 9개 도형의 강조를 읽는다. 하나라도 못 짚으면 파일 전체가 ``unknown``이다 — 일부만 읽어 넣지 않는다."""
    name = drawing.drawing_part_for_first_sheet(parts)
    if name is None:
        return _unknown("no_drawing")
    try:
        root = etree.fromstring(parts[name], drawing.PARSER)
    except Exception:  # noqa: BLE001 - 남이 만든 파일: 도형 파트를 못 읽으면 「도형 없음」
        return _unknown("no_drawing")
    found: dict[str, list[bool]] = {}
    for _shape, runs, text in drawing.iter_shapes(root):
        key = _LABEL_TO_KEY.get(text)
        if key is not None:
            found.setdefault(key, []).append(any(drawing.run_emphasized(run) for run in runs))
    if any(key not in found for key in _CAUTION_KEYS):
        return _unknown("label_missing")
    if any(len(found[key]) > 1 for key in _CAUTION_KEYS):
        return _unknown("duplicate_label")
    emphasized = tuple(key for key in _CAUTION_KEYS if found[key][0])
    if len(emphasized) == len(_CAUTION_KEYS):
        return _unknown("all_emphasized")
    return CautionRead("read", emphasized) if emphasized else CautionRead("none")


# --------------------------------------------------------------------------- 칸 읽기(4절)


def _text(value) -> str:
    return textnorm.clean(tpl.cell_text(value))


def _read_draft(sheet: tpl.Sheet, template: tpl.Template, caution: CautionRead) -> tuple[userformula.Draft, bool]:
    """템플릿 칸 → 내 서식 초안과 환자 칸 있음 여부. 그램·합계·결제 칸은 읽지 않는다."""
    fields = template.mapping.fields

    def raw(key: str):
        coord = fields.get(key)
        return None if coord is None else sheet.raw_at(coord)

    patient_info = any(_text(raw(key)) for key in _PATIENT_FIELDS)

    items: list[DraftItem] = []
    spec = template.mapping.items
    if spec is not None:
        cols = spec.columns()
        for row in range(spec.start_row, spec.end_row + 1):
            def at(key: str, row: int = row) -> str:
                col = cols.get(key)
                return "" if col is None else _text(sheet.raw_at(f"{col}{row}"))

            herb, processing, don = at("herb_name"), at("processing"), at("don")
            if not (herb or processing or don):
                continue  # 세 칸이 모두 빈 줄만 뺀다 — 약재명 없이 돈만 있는 줄은 저장 규칙이 다룬다
            items.append(DraftItem(herb_name=herb, processing=processing, don=don))

    draft = userformula.Draft(
        formula_name=_text(raw("formula_name")),
        formula_source=_text(raw("formula_source")),
        chub_count=_text(raw("chub_count")),
        dose_cc=_text(raw("dose_cc")),
        po_count=_text(raw("po_count")),
        don_to_gram=_text(raw("don_to_gram")),
        items=tuple(items),
        caution_tags=caution.keys,
        caution_kept=caution.state == "unknown",
    )
    return draft, patient_info


# --------------------------------------------------------------------------- 판정(3절)


def _result(source: Source, status: str, reason: str | None = None, message: str | None = None, **extra) -> FileResult:
    return FileResult(source.id, source.display, status, reason, message, kind="formula", **extra)


def _target(conn: sqlite3.Connection, name: str) -> tuple[int, str] | None:
    """같은 이름(정리한 이름 정확 일치 — 저장의 ``UNIQUE``와 같은 기준) 내 서식의 ``(번호, 지문)``."""
    row = conn.execute("SELECT id FROM user_formula WHERE formula_name = ?", (name,)).fetchone()
    if row is None:
        return None
    print_ = userformula.fingerprint(conn, row["id"])
    return None if print_ is None else (int(row["id"]), print_)


def classify_formula(
    conn: sqlite3.Connection,
    source: Source,
    template: tpl.Template,
    *,
    settings: Settings,
    preview,
) -> tuple[FileResult, FormulaRecord | None]:
    """서식 파일 하나의 판정(ADR-007 3-2). 미리보기(``preview`` = ``importing.PreviewState``)와 가져오기(``None``)가 함께 지난다.

    쓰지 않는다. 읽은 기록은 저장할 수 있는 파일(``ok``)과 순서 10·11에 걸린 파일에만 돌려준다.
    """
    try:
        opened = open_sheet(source, template)
        caution = read_cautions(opened.parts)
        draft, patient_info = _read_draft(opened.sheet, template, caution)
    except Skip as skip:
        return _result(source, "skipped", skip.reason, MESSAGES[skip.reason]), None
    except Exception as exc:  # noqa: BLE001 - 파일 읽기 단계: 어떤 예외든 그 파일의 사유다
        logger.warning("가져오기 파일 읽기 실패 (reason=%s)", type(exc).__name__)
        return _result(source, "skipped", "unreadable", MESSAGES["unreadable"]), None

    name = textnorm.clean(draft.formula_name)
    shown = {
        "patient_info": patient_info,
        "formula_name": name or None,
        "caution": caution.state,
        "caution_note": None if caution.problem is None else CAUTION_NOTE.format(CAUTION_PROBLEMS[caution.problem]),
    }
    problems = userformula.check(draft, settings=settings)
    if problems:
        return _result(source, "skipped", problems[0].code, " ".join(p.message for p in problems), **shown), None

    if preview is not None:
        first = preview.formula_names.get(name)
        if first is not None and first != source.id:
            return (
                _result(source, "skipped", "name_repeated", MESSAGES["name_repeated"], **shown),
                FormulaRecord(draft, repeat_of=first),
            )
        preview.formula_names[name] = source.id

    target = _target(conn, name)
    if target is not None:
        return _result(source, "skipped", "name_taken", MESSAGES["name_taken"], **shown), FormulaRecord(draft, target)
    return _result(source, "ok", **shown), FormulaRecord(draft)


# --------------------------------------------------------------------------- 가져오기(5-3)


def commit_formulas(conn: sqlite3.Connection, sources: list[Source], template: tpl.Template) -> list[FileResult]:
    """서식 몫 — 파일마다 ``userformula.save`` 하나(자체 트랜잭션). 결과를 세션에 적는다.

    파일을 다시 읽어 판정한다(미리보기 결과를 재사용하지 않는다). 덮어쓰기를 고른 파일만 미리보기 때 본 번호·지문으로
    덮는다(``expect`` — 맹목 덮어쓰기를 쓰지 않는다). DB 자체의 오류는 그때까지의 결과를 적고 올리고, 그 밖의 예외는
    그 파일만 ``import_failed``로 빼고 잇는다 — 앞서 저장한 서식은 되돌릴 것이 없다.
    """
    from yakdong_rx import settings as settings_mod

    snapshot = settings_mod.load_snapshot(conn)
    results: list[FileResult] = []
    saved = replaced = 0
    try:
        for source in sources:
            with SESSION.lock:
                prior = SESSION.results.get(source.id)
            if prior is not None and prior.reason == "name_repeated":
                # 묶음 안 같은 이름은 어느 것도 넣지 않는다 — 번호를 직접 보내도 다시 판정하지 않는다(ADR-007 3-4).
                results.append(prior)
                continue
            result, record = classify_formula(conn, source, template, settings=snapshot, preview=None)
            if record is None:
                results.append(result)
                continue
            with SESSION.lock:
                before = SESSION.results.get(source.id)
                chosen = before is not None and before.overwrite
                expect = SESSION.formula_targets.get(source.id) if chosen else None
            if result.reason == "name_taken" and expect is None:
                with SESSION.lock:
                    SESSION.formula_targets[source.id] = record.target  # type: ignore[assignment]
                results.append(result)
                continue
            try:
                done = userformula.save(conn, record.draft, settings=snapshot, overwrite=False, expect=expect)
            except userformula.NameTaken:
                if expect is None:
                    # 미리보기 뒤 같은 이름이 생겼다 — 새 대상을 적어 체크할 수 있게 한다.
                    fresh = _target(conn, textnorm.clean(record.draft.formula_name))
                    with SESSION.lock:
                        if fresh is not None:
                            SESSION.formula_targets[source.id] = fresh
                    results.append(_with(result, "skipped", "name_taken"))
                else:
                    with SESSION.lock:
                        SESSION.formula_targets.pop(source.id, None)
                    results.append(_with(result, "skipped", "formula_changed"))
                continue
            except userformula.Blocked as blocked:
                code = blocked.codes[0] if blocked.codes else "import_failed"
                results.append(_with(result, "skipped", code, " ".join(blocked.reasons) or MESSAGES[code]))
                continue
            except sqlite3.OperationalError:
                raise
            except Exception as exc:  # noqa: BLE001 - 파일 하나의 실패가 나머지 서식을 막지 않는다
                logger.error("서식 가져오기 실패 (reason=%s)", type(exc).__name__)
                results.append(_with(result, "skipped", "import_failed"))
                continue
            saved += 1
            replaced += int(done.replaced)
            results.append(
                FileResult(
                    source.id,
                    source.display,
                    "imported",
                    kind="formula",
                    patient_info=result.patient_info,
                    formula_name=done.formula_name,
                    overwrite=chosen,
                    replaced=done.replaced,
                    caution=result.caution,
                    caution_note=result.caution_note,
                )
            )
    finally:
        SESSION.record(results)
        if results:
            logger.info(
                "서식 가져오기 (saved=%d replaced=%d skipped=%d)", saved, replaced, len(results) - saved
            )
    return results


def _with(result: FileResult, status: str, reason: str, message: str | None = None) -> FileResult:
    """같은 파일의 결과를 사유만 바꿔 다시 쓴다. 덮어쓰기 체크는 사유가 바뀌면 풀린다."""
    return FileResult(
        result.id,
        result.display,
        status,
        reason,
        message if message is not None else MESSAGES[reason],
        kind="formula",
        patient_info=result.patient_info,
        formula_name=result.formula_name,
        overwrite=False,
        caution=result.caution,
        caution_note=result.caution_note,
    )
