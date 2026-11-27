"""엑셀 처방전 가져오기 — 가져오기 목록(세션)·파일 판정·미리보기·저장(ADR-003 §3·§4·§6·§7).

규칙 넷이 이 모듈의 존재 이유다.

1. **고른·놓은 경로는 화면으로 돌아가지 않는다.** 서버가 :data:`SESSION`에 쥐고 화면은 번호와 표시
   이름만 본다. 디스크에 쓰지 않는다 — 앱이 끝나면 사라진다.
2. **미리보기와 가져오기가 같은 판정(:func:`classify`)을 지난다.** 앞에서 걸리면 뒤를 보지 않는다.
3. **가져오기는 계산하지 않는다.** 파일 값을 ``prescriptions.insert_imported``로 그대로 넣는다.
4. **로그에 파일 이름·환자 정보·예외 메시지를 남기지 않는다.** 종류와 개수만 남긴다.

서식 갈래(ADR-007): 파일마다 넣을 때 정한 갈래(:attr:`Source.kind`)가 있고, 서식 파일은
``importformula.classify_formula``가 판정해 ``userformula.save``로 넣는다. 앞 판정(1~7)은
:func:`open_sheet` 하나를 두 갈래가 함께 지난다.
"""
from __future__ import annotations

import logging
import os
import sqlite3
import stat
import threading
import warnings
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from typing import Literal

from yakdong_rx import import_template as tpl
from yakdong_rx import patients, prescriptions, rules, sheetmap, textnorm, xlsxsafe

logger = logging.getLogger(__name__)

#: 가져오기 목록 상한. 넘으면 그 넣기 전체를 거절한다. 목록은 경로만 쥐므로 크게 둔다 — 실제 읽기는
#: 한 차례(:data:`ROUND_SIZE`)씩이다.
MAX_SOURCES = 100_000
#: 한 차례에 미리보기·가져오기로 넘기는 파일 수 상한(:meth:`Session.next_round`).
ROUND_SIZE = 1000
#: 세션 응답에 이름을 싣는 파일 수 상한 — 「넣은 파일 보기」용.
LISTED_SOURCES = 200
#: 누적 건너뜀 응답에 싣는 파일 수 상한. 사유별 개수는 전부 센다.
LISTED_SKIPPED = 1000
#: 올린 바이트로 넣는 파일 수 상한 — 본문을 메모리에 쥐므로 경로 목록보다 작게 둔다.
MAX_UPLOADED_SOURCES = 5000
#: 파일 하나의 크기 상한(바이트) — 올리기 본문 상한도 같다.
MAX_SOURCE_BYTES = 20 * 1024 * 1024
#: 한 번의 미리보기·가져오기 요청이 받는 파일 번호 수 상한.
MAX_IDS_PER_REQUEST = 50

#: 목록에 넣는 확장자. xlsx 아닌 엑셀 꼴도 넣어 「xlsx 아님」으로 알려 준다.
_LISTED_SUFFIXES = (".xlsx", ".xls", ".xlsm", ".xlsb")
#: 목록에 넣지 않는 이름 머리 — 엑셀 잠금 임시 파일·맥 부속 파일.
_SKIPPED_PREFIXES = ("~$", "._")
#: 구형·암호 걸린 엑셀(OLE2 복합 문서)의 머리 8바이트.
_OLE2_MAGIC = bytes.fromhex("D0CF11E0A1B11AE1")

TOO_MANY_SOURCES_MESSAGE = "파일이 너무 많습니다 — 폴더를 나눠 넣어 주세요."
#: 확인하지 않은 서식 파일이 남아 서식 저장을 미룰 때 화면에 보이는 문장(ADR-007 3-4).
FORMULA_HOLD_MESSAGE = "서식은 미리보기를 끝까지 마친 뒤 들어갑니다."
#: 이 이름의 하위 폴더(깊이 무관) 아래 파일은 서식 갈래다(ADR-007 1-2). 앱이 정한 사용법이다.
FORMULA_FOLDER = "서식"
#: 표시 달린 서식 결과 응답에 싣는 파일 수 상한.
LISTED_FORMULA_FLAGS = 200

SourceKind = Literal["patient", "formula"]

#: 건너뜀 사유 코드 → 화면 문구(서버가 준다). 몇몇은 판정 때 문장을 더 붙인다.
MESSAGES: dict[str, str] = {
    "not_xlsx": "xlsx 파일이 아닙니다 — 엑셀에서 .xlsx 형식으로 다시 저장해 주세요",
    "too_large": "파일이 너무 큽니다",
    "locked_or_old": "암호가 걸렸거나 구형 형식입니다",
    "unreadable": "열 수 없는 파일입니다",
    "multi_sheet": "값이 있는 시트가 둘 이상입니다 — 시트를 파일 하나씩 나눠 저장해 주세요",
    "form_mismatch": "서식이 샘플과 다릅니다",
    "missing_required": "필수 항목 없음",
    "invalid": "",
    "name_mismatch": "이 차트번호에 등록된 이름이 다릅니다",
    "chart_conflict": patients.PENDING_CONFLICT_MESSAGE,
    "duplicate": "이미 있는 처방입니다(차트번호·날짜·처방명이 같음)",
    "import_failed": "가져오는 중 오류가 나 이 파일을 빼 두었습니다",
    # 서식 갈래(ADR-007 3-2). 저장 검증 다섯은 판정 때 ``userformula``의 문장으로 바뀐다.
    "no_formula_name": "처방명 칸이 비어 있습니다 — 서식 이름이 됩니다.",
    "no_herbs": "약재가 한 줄도 없습니다.",
    "too_many_herbs": "약재 줄이 너무 많습니다.",
    "too_long": "칸 글자가 너무 깁니다.",
    "not_number": "숫자로 읽을 수 없는 칸이 있습니다.",
    "name_repeated": "넣을 파일 가운데 같은 이름의 서식이 둘 이상입니다 — 하나만 남겨 주세요",
    "name_taken": "같은 이름의 내 서식이 이미 있습니다 — 덮어쓰려면 체크해 주세요",
    "formula_changed": "미리보기 뒤 같은 이름의 내 서식이 바뀌어 덮어쓰지 않았습니다",
}

#: 「가져올 수 있음」 파일의 ``notes``에 쓰는 선택 칸 이름.
_ITEM_NOTE_LABELS = {"don": "약재 돈수", "gram": "약재 그램", "processing": "약재 포제"}


# --------------------------------------------------------------------------- 가져오기 목록(세션)


@dataclass(frozen=True)
class Source:
    """가져오기 목록의 파일 하나. ``path``·``data`` 중 하나만 있다(고른 경로 / 올린 바이트)."""

    id: int
    display: str
    path: Path | None = None
    data: bytes | None = None
    #: 넣을 때 정한 갈래 — 판정 때 다시 정하지 않는다(ADR-007 1-1).
    kind: SourceKind = "patient"


@dataclass
class PreviewState:
    """미리보기 묶음 사이에 이어지는 상태 — 본 중복 키 → 그 파일 번호, 이번 미리보기에서 새로 등록될 번호 → 이름,
    아직 가져오지 않은 서식의 정리한 이름 → 처음 그 이름을 가진 파일 번호(ADR-007 3-4)."""

    seen: dict[tuple, int] = field(default_factory=dict)
    new_patients: dict[str, str] = field(default_factory=dict)
    formula_names: dict[str, int] = field(default_factory=dict)


class BatchFailed(Exception):
    """가져오기 묶음을 되돌렸다 — 원인 파일의 표시 이름(``display``)을 화면에 알린다. 메시지에는 이름이 없다."""

    def __init__(self, display: str) -> None:
        super().__init__("batch failed")
        self.display = display


class SourceLimit(Exception):
    """가져오기 목록 상한을 넘는다 — 그 넣기 전체를 거절했다."""


class Session:
    """가져오기 목록. 앱에 하나(:data:`SESSION`)이고 자물쇠로 감싼다.

    다리·드롭 처리기는 pywebview 스레드에서, 라우트는 스레드풀에서 부른다. 이벤트 루프 위에서 이
    자물쇠를 잡지 않는다(잡으면 서버 전체가 멈춘다) — 비동기 라우트는 스레드풀로 넘겨 부른다.

    미리보기는 ``check_lock``으로 한 번에 하나만 돈다 — 본 키·새 환자 상태를 함께 고치므로 동시에 돌면
    서로 덮는다. ``generation``은 미리보기 결과를 비울 때마다 오른다 — 비우기 전에 시작한 미리보기의
    결과는 적지 않는다(옛 템플릿 판정이 남지 않게).
    """

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.check_lock = threading.Lock()
        self.generation = 0
        self._next_id = 1
        self.sample: Source | None = None
        self.sources: list[Source] = []
        self.preview = PreviewState()
        self.batch: str | None = None
        #: 파일 번호 → 마지막 판정 결과. 없으면 아직 확인하지 않았다. 이어가기의 근거다.
        self.results: dict[int, FileResult] = {}
        #: 서식 파일 번호 → 미리보기 때 본 같은 이름 내 서식의 ``(번호, 지문)`` — 덮어쓰기 대상(ADR-007 4-4).
        self.formula_targets: dict[int, tuple[int, str]] = {}

    def reset(self) -> None:
        with self.lock:
            self.sample = None
            self.sources = []
            self.preview = PreviewState()
            self.batch = None
            self.results = {}
            self.formula_targets = {}
            self.generation += 1

    def forget_checks(self) -> None:
        """미리보기 결과와 상태를 비운다(가져온 파일의 결과는 남긴다). 템플릿이 바뀌면 앞 판정이 맞지 않는다.

        서식의 덮어쓰기 선택·대상·묶음 안 이름도 함께 비운다 — 가져온 서식은 DB에 있어 다시 판정하면 같은 이름으로 걸린다.
        """
        with self.lock:
            self.preview = PreviewState()
            self.results = {k: r for k, r in self.results.items() if r.status == "imported"}
            self.formula_targets = {}
            self.generation += 1

    def record(self, results: list[FileResult], generation: int | None = None) -> bool:
        """결과를 적는다. 이미 「가져옴」인 파일은 덮지 않는다 — 뒤늦은 판정이 개수를 틀리게 하지 않게.

        ``generation``이 지금과 다르면(그 사이 미리보기 결과를 비웠으면) 적지 않고 거짓을 돌려준다.
        「가져올 수 있음」이던 파일이 건너뜀이 되면 그 파일의 본 키를 놓는다 — 들어가지 않은 처방이
        뒤 파일을 중복으로 막지 않게.
        """
        with self.lock:
            if generation is not None and generation != self.generation:
                return False
            for result in results:
                before = self.results.get(result.id)
                if before is None or before.status != "imported":
                    self.results[result.id] = result
                if before is not None and before.status == "ok" and result.status == "skipped":
                    seen = self.preview.seen
                    # 미리보기(check_lock)가 이 자물쇠 없이 키를 더한다 — 복사본으로 훑는다.
                    for key in [k for k, owner in list(seen.items()) if owner == result.id]:
                        seen.pop(key, None)
                if result.kind == "formula" and result.status == "imported":
                    # 가져온 서식은 묶음 안 이름 다툼에서 빠진다 — 뒤 파일은 내 서식의 같은 이름으로 본다.
                    names = self.preview.formula_names
                    for name in [n for n, owner in list(names.items()) if owner == result.id]:
                        names.pop(name, None)
                    self.formula_targets.pop(result.id, None)
            return True

    def unrecorded(self, sources: list[Source]) -> list[Source]:
        """아직 결과가 없는 파일만. 판정한 파일을 다시 판정하면 자기 중복 키에 걸린다."""
        with self.lock:
            return [s for s in sources if s.id not in self.results]

    def counts(self) -> dict[str, int]:
        """전체·미확인·가져올 수 있음·건너뜀·가져옴 개수."""
        with self.lock:
            out = {"total": len(self.sources), "unchecked": 0, "ok": 0, "skipped": 0, "imported": 0}
            for source in self.sources:
                result = self.results.get(source.id)
                out["unchecked" if result is None else result.status] += 1
            return out

    def counts_by_kind(self) -> dict[str, dict[str, int]]:
        """갈래별 :meth:`counts`와 같은 다섯 칸 — 화면이 합계에서 빼서 셈하지 않게(ADR-007 5-1)."""
        with self.lock:
            out = {
                kind: {"total": 0, "unchecked": 0, "ok": 0, "skipped": 0, "imported": 0}
                for kind in ("patient", "formula")
            }
            for source in self.sources:
                result = self.results.get(source.id)
                box = out[source.kind]
                box["total"] += 1
                box["unchecked" if result is None else result.status] += 1
            return out

    def overwrite_selected(self) -> int:
        """덮어쓰기로 고른 서식 수(가져오기 전)."""
        with self.lock:
            return sum(1 for r in self.results.values() if r.overwrite and r.status == "ok")

    def _formula_unchecked(self) -> bool:
        return any(s.kind == "formula" and s.id not in self.results for s in self.sources)

    def formula_hold_note(self) -> str | None:
        """확인하지 않은 서식이 남아 가져올 수 있는 서식을 미루는 중이면 그 문장, 아니면 ``None``."""
        with self.lock:
            if not self._formula_unchecked():
                return None
            held = any(
                s.kind == "formula" and (r := self.results.get(s.id)) is not None and r.status == "ok"
                for s in self.sources
            )
            return FORMULA_HOLD_MESSAGE if held else None

    def next_round(self, stage: str) -> list[Source]:
        """다음 차례의 파일(최대 :data:`ROUND_SIZE`). ``check``는 미확인, ``commit``은 가져올 수 있음.

        ``check``는 미확인 서식 파일을 먼저(넣은 순서), 그다음 환자 파일을 고른다. ``commit``은 확인하지 않은
        서식 파일이 남아 있으면 서식을 고르지 않는다(보류) — 묶음 안 같은 이름 짝이 확인되기 전에 하나만
        들어가지 않게(ADR-007 3-4). 서식 파일이 없으면 넣은 순서 그대로다.
        """
        with self.lock:
            if stage == "check":
                order = [s for s in self.sources if s.kind == "formula"] + [
                    s for s in self.sources if s.kind != "formula"
                ]
            else:
                hold = self._formula_unchecked()
                order = [s for s in self.sources if not (hold and s.kind == "formula")]
            out: list[Source] = []
            for source in order:
                result = self.results.get(source.id)
                waiting = result is None if stage == "check" else result is not None and result.status == "ok"
                if waiting:
                    out.append(source)
                    if len(out) >= ROUND_SIZE:
                        break
            return out

    def set_overwrite(self, ids: list[int], on: bool, *, every: bool = False) -> tuple[list[FileResult], int]:
        """「같은 이름 있음」 서식의 덮어쓰기 체크를 켜고 끈다(ADR-007 4-4). ``(바뀐 결과 앞 50개, 바뀐 개수)``.

        대상이 적힌 ``name_taken`` 서식만 바꾼다 — 가져옴·다른 사유·비워진 결과는 조용히 뺀다. ``every``면
        ``ids``를 보지 않고 세션 전체에 적용한다.
        """
        with self.lock:
            wanted = None if every else set(ids)
            changed: list[FileResult] = []
            for source in self.sources:
                if wanted is not None and source.id not in wanted:
                    continue
                result = self.results.get(source.id)
                if (
                    result is None
                    or result.kind != "formula"
                    or result.reason != "name_taken"
                    or result.status == "imported"
                    or source.id not in self.formula_targets
                ):
                    continue
                updated = replace(result, status="ok" if on else "skipped", overwrite=on)
                if updated != result:
                    self.results[source.id] = updated
                    changed.append(updated)
            return changed[:MAX_IDS_PER_REQUEST], len(changed)

    def formula_flags(self) -> tuple[list[FileResult], bool]:
        """「환자 정보 있음」·「복용주의 못 읽음」 표시가 달린 서식 결과(넣은 순서, 앞 :data:`LISTED_FORMULA_FLAGS`개)와 잘림 여부."""
        with self.lock:
            flagged = [
                r
                for s in self.sources
                if (r := self.results.get(s.id)) is not None
                and r.kind == "formula"
                and (r.patient_info or r.caution == "unknown")
            ]
            return flagged[:LISTED_FORMULA_FLAGS], len(flagged) > LISTED_FORMULA_FLAGS

    @staticmethod
    def _listed_as_skipped(result: FileResult | None) -> bool:
        """건너뜀 목록에 싣는가. 「같은 이름 있음」 서식은 덮어쓰기 체크 여부와 무관하게 싣는다(ADR-007 4-4)."""
        if result is None or result.reason is None:
            return False
        return result.status == "skipped" or (result.status == "ok" and result.reason == "name_taken")

    def skipped(self) -> tuple[list[FileResult], dict[str, int]]:
        """건너뛴 파일 — 차례를 넘어 쌓인다. ``(넣은 순서로 앞 LISTED_SKIPPED개 결과, 사유별 전체 개수)``."""
        with self.lock:
            listed: list[FileResult] = []
            by_reason: dict[str, int] = {}
            for source in self.sources:
                result = self.results.get(source.id)
                if not self._listed_as_skipped(result):
                    continue
                by_reason[result.reason] = by_reason.get(result.reason, 0) + 1
                if len(listed) < LISTED_SKIPPED:
                    listed.append(result)
            return listed, by_reason

    def skipped_by_kind(self) -> dict[str, dict[str, int]]:
        """갈래별 사유 개수 — :meth:`skipped`의 사유별 개수를 갈래로 나눈 것."""
        with self.lock:
            out: dict[str, dict[str, int]] = {"patient": {}, "formula": {}}
            for source in self.sources:
                result = self.results.get(source.id)
                if not self._listed_as_skipped(result):
                    continue
                box = out[source.kind]
                box[result.reason] = box.get(result.reason, 0) + 1
            return out

    def _new_id(self) -> int:
        value = self._next_id
        self._next_id += 1
        return value

    def set_sample_path(self, path: Path) -> None:
        with self.lock:
            self.sample = Source(self._new_id(), path.name, path=path)

    def set_sample_bytes(self, display: str, data: bytes) -> Source:
        with self.lock:
            self.sample = Source(self._new_id(), display, data=data)
            return self.sample

    def add_paths(self, entries: list[tuple[str, Path]], *, formula: bool = False) -> int:
        """``(표시 이름, 경로)`` 목록을 넣는다. 상한을 넘으면 하나도 넣지 않고 :class:`SourceLimit`.

        ``formula``면 전부 서식 갈래, 아니면 표시 이름의 폴더 성분에 ``서식``이 있는 것만 서식 갈래다(ADR-007 1-3).
        """
        with self.lock:
            if len(self.sources) + len(entries) > MAX_SOURCES:
                raise SourceLimit(TOO_MANY_SOURCES_MESSAGE)
            for display, path in entries:
                kind: SourceKind = "formula" if formula or in_formula_folder(display) else "patient"
                self.sources.append(Source(self._new_id(), display, path=path, kind=kind))
            return len(entries)

    def add_bytes(self, display: str, data: bytes, *, formula: bool = False) -> Source:
        """올린 바이트 하나. 표시 이름은 파일 이름뿐이라 자동 분류가 없다 — ``formula``가 갈래를 정한다."""
        with self.lock:
            uploaded = sum(1 for s in self.sources if s.data is not None)
            if len(self.sources) + 1 > MAX_SOURCES or uploaded + 1 > MAX_UPLOADED_SOURCES:
                raise SourceLimit(TOO_MANY_SOURCES_MESSAGE)
            source = Source(self._new_id(), display, data=data, kind="formula" if formula else "patient")
            self.sources.append(source)
            return source

    def find(self, ids: list[int]) -> list[Source]:
        with self.lock:
            by_id = {source.id: source for source in self.sources}
        return [by_id[i] for i in ids if i in by_id]

    def snapshot(self) -> tuple[Source | None, list[Source]]:
        with self.lock:
            return self.sample, list(self.sources)


SESSION = Session()


def in_formula_folder(display: str) -> bool:
    """표시 이름의 폴더 성분(마지막 성분 = 파일 이름 제외) 중 NFC로 ``서식``과 정확히 같은 것이 있는가(ADR-007 1-2).

    표시 이름은 고른 폴더 이름부터의 상대 경로라, 고른 폴더 자신이 ``서식``이면 그 아래 전부가 서식이다.
    뿌리 바깥(고른 폴더의 부모 쪽)은 보지 않는다. 공백 자르기·부분 일치를 하지 않는다.
    """
    return any(textnorm.nfc(part) == FORMULA_FOLDER for part in display.split("/")[:-1])


def _listed(name: str) -> bool:
    return not name.startswith(_SKIPPED_PREFIXES) and name.lower().endswith(_LISTED_SUFFIXES)


def expand_paths(paths: list[Path]) -> list[tuple[str, Path]]:
    """고른·놓은 경로들 → 목록에 넣을 ``(표시 이름, 파일 경로)``.

    폴더는 하위까지 걷는다 — 심볼릭 링크 폴더는 따라가지 않고, 걸을 수 없는 하위 폴더는 조용히
    건너뛴다. 표시 이름은 고른 폴더 이름부터의 상대 경로이고, 넣는 순서는 그 상대 경로 정렬이다.
    """
    out: list[tuple[str, Path]] = []
    for path in paths:
        try:
            is_dir = path.is_dir()
        except OSError:
            continue
        if not is_dir:
            if _listed(path.name):
                out.append((path.name, path))
            continue
        found: list[tuple[str, Path]] = []
        for dirpath, _dirnames, filenames in os.walk(path, followlinks=False, onerror=lambda _e: None):
            for filename in filenames:
                if not _listed(filename):
                    continue
                full = Path(dirpath) / filename
                rel = full.relative_to(path.parent).as_posix()
                found.append((rel, full))
        out.extend(sorted(found, key=lambda pair: pair[0]))
    return out


def display_name(raw: str) -> str:
    """올린 파일 이름 → 표시 이름. 마지막 경로 성분만 남긴다."""
    last = raw.replace("\\", "/").rsplit("/", 1)[-1]
    return textnorm.clean(last) or "이름 없음.xlsx"


# --------------------------------------------------------------------------- 파일 열기(판정 1~5)


class Skip(Exception):
    """이 파일을 건너뛴다. ``reason``은 사유 코드, ``detail``은 문구에 붙일 말."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


def _read_bytes(source: Source) -> bytes:
    if source.data is not None:
        if len(source.data) > MAX_SOURCE_BYTES:
            raise Skip("too_large")
        return source.data
    assert source.path is not None
    info = source.path.stat()
    # 링크가 FIFO·장치를 가리키면 열기·읽기가 멎거나 끝없이 읽는다 — 일반 파일만 연다.
    if not stat.S_ISREG(info.st_mode):
        raise Skip("unreadable")
    if info.st_size > MAX_SOURCE_BYTES:
        raise Skip("too_large")
    with source.path.open("rb") as handle:
        data = handle.read(MAX_SOURCE_BYTES + 1)  # 검사 뒤에 커진 파일도 상한까지만
    if len(data) > MAX_SOURCE_BYTES:
        raise Skip("too_large")
    return data


def _open(source: Source):
    """판정 1~5 — 확장자·크기·OLE2 머리·zip 안전 검사·openpyxl 열기. ``(통합문서, 검사한 항목 이름 → 바이트)``.

    검사한 바이트를 그대로 ``BytesIO``로 넘긴다(파일을 두 번 열지 않는다, 예외에 이름이 실리지 않는다).
    항목은 서식 갈래의 복용주의 도형 읽기가 다시 쓴다(압축을 다시 풀지 않는다, ADR-007 6-1).
    """
    if not source.display.lower().endswith(".xlsx"):
        raise Skip("not_xlsx")
    data = _read_bytes(source)
    if data[:8] == _OLE2_MAGIC:
        raise Skip("locked_or_old")
    try:
        entries = xlsxsafe.read_entries(data)
    except xlsxsafe.TooLarge:
        raise Skip("too_large") from None
    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(BytesIO(data), data_only=True, keep_links=False)
    return wb, {info.filename: body for info, body in entries}


def open_workbook(source: Source):
    """판정 1~5를 지나 열린 통합문서. 검사한 항목은 버린다(샘플 열기용)."""
    return _open(source)[0]


@dataclass(frozen=True)
class Opened:
    """판정 1~7을 지난 파일 — 검사한 zip 항목(이름 → 바이트)과 첫 시트."""

    parts: dict[str, bytes]
    sheet: tpl.Sheet


def open_sheet(source: Source, template: tpl.Template) -> Opened:
    """판정 1~7 — 열기·시트 하나·서식 일치. 두 갈래(환자·서식)가 함께 지난다. 걸리면 :class:`Skip`.

    그 밖의 예외는 그대로 올린다 — 부르는 쪽이 ``unreadable``로 모은다.
    """
    wb, parts = _open(source)
    if any(tpl.sheet_has_values(ws) for ws in wb.worksheets[1:]):
        raise Skip("multi_sheet")
    sheet = tpl.Sheet(wb.worksheets[0])
    if not tpl.form_matches(sheet, template.labels):
        raise Skip("form_mismatch")
    return Opened(parts, sheet)


# --------------------------------------------------------------------------- 파일 → 처방(판정 6~9)


@dataclass(frozen=True)
class FileRecord:
    """파일 하나에서 읽은 처방. 환자는 아직 확정하지 않았다(판정 10은 DB 단계)."""

    chart_no: str
    name: str
    imported: prescriptions.ImportedRecord
    notes: tuple[str, ...]


def _number_value(raw, label: str, notes: list[str]) -> float | None:
    """그램·총량 칸 — 숫자 셀은 그 값, 글자면 ``parse_number``. 읽지 못하면 비우고 ``notes``에 남긴다."""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        value = float(raw)
        if value == value and value not in (float("inf"), float("-inf")):
            return value
    text = textnorm.clean(tpl.cell_text(raw))
    if not text:
        return None
    number = rules.parse_number(text)
    if number is None:
        notes.append(label)
    return number


def _number_text(raw, label: str, notes: list[str]) -> str:
    """첩수·돈수 등 — 글자로 두면 저장의 ``parse_number``가 읽는다. 못 읽으면 비우고 남긴다."""
    text = textnorm.clean(tpl.cell_text(raw))
    if text and rules.parse_number(text) is None:
        notes.append(label)
        return ""
    return text


def read_record(sheet: tpl.Sheet, template: tpl.Template, today: date) -> FileRecord:
    """판정 8·9 — 필수 항목과 값 검증을 지나 처방 하나로. 걸리면 :class:`Skip`."""
    fields = template.mapping.fields
    missing: list[str] = []

    def raw(key: str):
        coord = fields.get(key)
        return None if coord is None else sheet.raw_at(coord)

    chart = tpl.chart_text(raw("chart_no"))
    chart_no = textnorm.chart_no(chart) if chart is not None else ""
    name = textnorm.clean(tpl.cell_text(raw("name")))
    date_text = textnorm.clean(tpl.cell_text(raw("date")))
    parsed_date = rules.parse_pres_date_input(date_text) if date_text else None
    formula_name = textnorm.clean(tpl.cell_text(raw("formula_name")))
    for key, ok in (
        ("date", parsed_date is not None),
        ("chart_no", bool(chart_no)),
        ("name", bool(name)),
        ("formula_name", bool(formula_name)),
    ):
        if not ok:
            missing.append(tpl.FIELD_LABELS[key])
    if missing:
        raise Skip("missing_required", "·".join(missing))

    notes: list[str] = []
    items: list[prescriptions.DraftItem] = []
    grams: list[float | None] = []
    spec = template.mapping.items
    if spec is not None:
        cols = spec.columns()
        for row in range(spec.start_row, spec.end_row + 1):
            def at(key: str, row: int = row):
                col = cols.get(key)
                return None if col is None else sheet.raw_at(f"{col}{row}")

            herb = textnorm.clean(tpl.cell_text(at("herb_name")))
            if not herb:
                continue  # 첫 빈 줄에서 멈추지 않는다 — 가운데 빈 줄이 있는 서식이 있다
            items.append(
                prescriptions.DraftItem(
                    herb_name=herb,
                    processing=textnorm.clean(tpl.cell_text(at("processing"))),
                    don=_number_text(at("don"), _ITEM_NOTE_LABELS["don"], notes),
                )
            )
            grams.append(_number_value(at("gram"), _ITEM_NOTE_LABELS["gram"], notes))

    def number_text(key: str) -> str:
        return _number_text(raw(key), tpl.FIELD_LABELS[key], notes)

    draft = prescriptions.Draft(
        pres_date=parsed_date.isoformat(),
        formula_name=formula_name,
        formula_source=textnorm.clean(tpl.cell_text(raw("formula_source"))),
        medicine_kind_slot=None,
        chub_count=number_text("chub_count"),
        dose_cc=number_text("dose_cc"),
        po_count=number_text("po_count"),
        don_to_gram=number_text("don_to_gram"),
        items=tuple(items),
        liquid_source=prescriptions.LIQUID_MANUAL,
        liquid_manual=None,
        caution_tags=(),
        reference_tags=(),
        reference="",
        etc_caution="",
        memo="",
        payment_amount=textnorm.clean(tpl.cell_text(raw("payment_amount"))),
        payment_date="",
        payment_method=None,
    )

    blocking = rules.validate_imported(prescriptions._form_data(draft), today)
    if len(items) > sheetmap.ITEM_ROW_COUNT:
        blocking.append(prescriptions.too_many_items_message())
    if blocking:
        raise Skip("invalid", " ".join(blocking))

    imported = prescriptions.ImportedRecord(
        draft=draft,
        grams=tuple(grams),
        total_herb_g=_number_value(raw("total_herb_g"), tpl.FIELD_LABELS["total_herb_g"], notes),
        total_liquid_cc=_number_value(raw("total_liquid_cc"), tpl.FIELD_LABELS["total_liquid_cc"], notes),
        total_liquid2_cc=_number_value(raw("total_liquid2_cc"), tpl.FIELD_LABELS["total_liquid2_cc"], notes),
    )
    return FileRecord(chart_no=chart_no, name=name, imported=imported, notes=tuple(dict.fromkeys(notes)))


def read_file(source: Source, template: tpl.Template, today: date) -> FileRecord:
    """판정 1~9 — DB를 만지지 않는 파일 읽기 단계. 걸리면 :class:`Skip`.

    이 구간의 예외는 종류를 가리지 않고 그 파일의 사유(``unreadable``)로 모은다 — 깨진 zip이 어떤
    예외를 내도 파일 하나의 실패가 묶음을 멈추지 않는다. 예외 메시지는 버린다.
    """
    try:
        return read_record(open_sheet(source, template).sheet, template, today)
    except Skip:
        raise
    except Exception as exc:  # noqa: BLE001 - 파일 읽기 단계: 어떤 예외든 그 파일의 사유다
        logger.warning("가져오기 파일 읽기 실패 (reason=%s)", type(exc).__name__)
        raise Skip("unreadable") from None


# --------------------------------------------------------------------------- 판정 결과


@dataclass(frozen=True)
class FileResult:
    """화면에 나가는 파일 하나의 결과. **환자 이름·차트번호를 싣지 않는다.** 처방명은 서식 결과에만 싣는다(ADR-007 3-5).

    서식 칸(``kind`` 아래)은 환자 결과에서 언제나 기본값이다.
    """

    id: int
    display: str
    status: str  # ok | imported | skipped
    reason: str | None = None
    message: str | None = None
    new_patient: bool = False
    notes: tuple[str, ...] = ()
    kind: SourceKind = "patient"
    #: 서식 파일의 환자 칸(날짜·차트번호·이름)이 채워져 있었다 — 값은 버렸다. 건너뜀 사유가 아니라 표시다.
    patient_info: bool = False
    formula_name: str | None = None
    #: 「같은 이름 있음」을 덮어쓰기로 골랐다.
    overwrite: bool = False
    #: 가져오면서 같은 이름의 내 서식을 덮었다.
    replaced: bool = False
    caution: Literal["read", "none", "unknown"] | None = None
    caution_note: str | None = None


def _skipped(source: Source, skip: Skip) -> FileResult:
    message = MESSAGES[skip.reason]
    if skip.reason == "missing_required" and skip.detail:
        message = f"{message}({skip.detail})"
    elif skip.reason == "invalid":
        message = skip.detail
    return FileResult(source.id, source.display, "skipped", skip.reason, message)


def _duplicate_in_db(conn: sqlite3.Connection, patient_id: int, record: FileRecord) -> bool:
    row = conn.execute(
        "SELECT 1 FROM prescription WHERE patient_id = ? AND date = ? AND formula_name = ? "
        "AND deleted_at IS NULL LIMIT 1",
        (patient_id, record.imported.draft.pres_date, record.imported.draft.formula_name),
    ).fetchone()
    return row is not None


def classify(
    conn: sqlite3.Connection,
    source: Source,
    template: tpl.Template,
    *,
    today: date,
    preview: PreviewState | None,
) -> tuple[FileResult, FileRecord | None, patients.Patient | None]:
    """파일 하나의 판정(ADR-003 §4-5). 미리보기와 가져오기가 함께 지난다.

    ``preview``가 있으면 미리보기다 — 쓰지 않고, 새 환자·중복 키를 그 상태에 적는다. 없으면 가져오기다 —
    DB 트랜잭션 안의 앞 파일이 같은 일을 한다. 반환은 ``(결과, 읽은 처방, 확정된 환자)``이고 새 환자면
    환자가 ``None``이다(가져오기가 등록한다).
    """
    try:
        record = read_file(source, template, today)
    except Skip as skip:
        return _skipped(source, skip), None, None

    found = patients.lookup_by_chart_no(conn, record.chart_no, record.name)
    if found.status == patients.NAME_MISMATCH:
        return _skipped(source, Skip("name_mismatch")), None, None

    patient = found.patient if found.status == patients.FOUND else None
    if patient is None:
        if patients.has_pending_conflict(conn, record.chart_no):
            return _skipped(source, Skip("chart_conflict")), None, None
        try:
            patients.check_new(record.chart_no, record.name)
        except patients.PatientRejected as exc:
            return _skipped(source, Skip("invalid", str(exc))), None, None
        if preview is not None:
            known = preview.new_patients.get(record.chart_no)
            if known is not None and known != record.name:
                return _skipped(source, Skip("name_mismatch")), None, None
    elif _duplicate_in_db(conn, patient.id, record):
        return _skipped(source, Skip("duplicate")), None, None

    if preview is not None:
        who = ("id", patient.id) if patient is not None else ("new", record.chart_no)
        key = (who, record.imported.draft.pres_date, record.imported.draft.formula_name)
        if key in preview.seen:
            return _skipped(source, Skip("duplicate")), None, None
        preview.seen[key] = source.id
        if patient is None:
            preview.new_patients[record.chart_no] = record.name

    result = FileResult(
        source.id, source.display, "ok", new_patient=patient is None, notes=record.notes
    )
    return result, record, patient


# --------------------------------------------------------------------------- 미리보기·가져오기


def check(
    conn: sqlite3.Connection,
    sources: list[Source],
    template: tpl.Template,
    *,
    restart: bool,
    today: date | None = None,
    generation: int | None = None,
) -> list[FileResult]:
    """미리보기 한 묶음. DB에 쓰지 않고 결과를 세션에 적는다. ``restart``가 앞의 미리보기 결과·상태를 비운다
    (가져온 파일의 결과는 남는다). 아니면 앞 차례의 상태를 이어 쓴다.

    이미 결과가 있는 파일은 다시 판정하지 않는다(결과에서 빠진다). 판정할 때마다 바로 적는다 — 묶음 중간에
    예외가 나도 본 키에 들어간 파일은 결과도 남아, 이어서 확인할 때 자기 키에 중복으로 걸리지 않는다.

    ``generation``은 부르는 쪽이 템플릿을 읽기 **전에** 잡은 세대다. 그 사이 결과를 비웠으면(템플릿 저장)
    아무것도 판정하지 않는다. 판정 도중 비워지면 거기서 멈춘다 — 남은 파일은 미확인으로 남아 다음 차례에 온다.
    """
    from yakdong_rx import importformula
    from yakdong_rx import settings as settings_mod

    day = today or date.today()
    results: list[FileResult] = []
    with SESSION.check_lock:
        with SESSION.lock:
            stale = generation is not None and generation != SESSION.generation
        if stale:
            return results
        if restart:
            SESSION.forget_checks()
        with SESSION.lock:
            state, generation = SESSION.preview, SESSION.generation
        snapshot = None
        for source in SESSION.unrecorded(sources):
            if source.kind != "formula":
                result = classify(conn, source, template, today=day, preview=state)[0]
                if not SESSION.record([result], generation):
                    break  # 그 사이 템플릿이 바뀌었다 — 옛 판정을 더 내지 않는다
                results.append(result)
                continue
            if snapshot is None:
                snapshot = settings_mod.load_snapshot(conn)
            result, record = importformula.classify_formula(
                conn, source, template, settings=snapshot, preview=state
            )
            batch = [result]
            if record is not None and record.repeat_of is not None:
                with SESSION.lock:
                    first = SESSION.results.get(record.repeat_of)
                    SESSION.formula_targets.pop(record.repeat_of, None)
                if first is not None and first.status != "imported" and first.reason != "name_repeated":
                    batch.append(
                        replace(
                            first,
                            status="skipped",
                            reason="name_repeated",
                            message=MESSAGES["name_repeated"],
                            overwrite=False,
                        )
                    )
            if not SESSION.record(batch, generation):
                break
            if record is not None and record.target is not None:
                with SESSION.lock:
                    if generation == SESSION.generation:
                        SESSION.formula_targets[source.id] = record.target
            results.extend(batch)
    return results


def commit(
    conn: sqlite3.Connection,
    sources: list[Source],
    template: tpl.Template,
    *,
    batch: str,
    today: date | None = None,
    now: str | None = None,
) -> list[FileResult]:
    """가져오기 한 묶음 — 요청 하나 = 트랜잭션 하나(ADR-003 §7-4).

    파일 하나의 건너뜀은 결과 값이라 트랜잭션을 깨지 않는다. 예상하지 못한 예외는 묶음 전체를 되돌린다 —
    반쪽 처방이 생기지 않는다. 그 파일은 ``import_failed``로 빼 두고 :class:`BatchFailed`로 이름을 알린다
    (다시 눌러도 같은 파일에서 또 실패하지 않게). DB 자체의 오류(``sqlite3.OperationalError`` — 잠김·디스크)는
    파일 탓이 아니므로 빼 두지 않고 그대로 올린다. 이 세션에서 이미 가져온 파일은 다시 보지 않고(결과에서 빠진다),
    커밋한 결과를 세션에 적는다.
    """
    day = today or date.today()
    stamp = now or datetime.now().isoformat(timespec="seconds")
    with SESSION.lock:
        sources = [
            s for s in sources if (done := SESSION.results.get(s.id)) is None or done.status != "imported"
        ]
    patient_sources = [s for s in sources if s.kind != "formula"]
    formula_sources = [s for s in sources if s.kind == "formula"]
    results = _commit_patients(conn, patient_sources, template, batch=batch, today=day, stamp=stamp) if (
        patient_sources or not formula_sources
    ) else []
    if formula_sources:
        from yakdong_rx import importformula

        # 환자 묶음이 커밋된 뒤에 — ``userformula.save``가 자기 트랜잭션을 잡으므로 바깥 묶음 안에서 부르지 않는다(ADR-007 5-3).
        results = results + importformula.commit_formulas(conn, formula_sources, template)
    return results


def _commit_patients(
    conn: sqlite3.Connection,
    sources: list[Source],
    template: tpl.Template,
    *,
    batch: str,
    today: date,
    stamp: str,
) -> list[FileResult]:
    """환자 몫 — 요청 하나의 환자 파일 전부가 트랜잭션 하나(ADR-003 §7-4). 실패하면 그대로 올린다."""
    day = today
    results: list[FileResult] = []
    current: Source | None = None
    conn.execute("BEGIN IMMEDIATE")
    try:
        for source in sources:
            current = source
            result, record, patient = classify(conn, source, template, today=day, preview=None)
            if record is None:
                results.append(result)
                continue
            if patient is None:
                try:
                    patient = patients.add(conn, record.chart_no, record.name, now=stamp)
                except patients.PatientRejected as exc:
                    reason = "chart_conflict" if str(exc) == patients.PENDING_CONFLICT_MESSAGE else "invalid"
                    results.append(_skipped(source, Skip(reason, str(exc))))
                    continue
            prescriptions.insert_imported(conn, record.imported, patient, batch=batch, stamp=stamp)
            results.append(
                FileResult(
                    source.id,
                    source.display,
                    "imported",
                    new_patient=result.new_patient,
                    notes=result.notes,
                )
            )
        current = None  # 확정 단계의 실패는 어느 파일 탓도 아니다
        conn.commit()
    except BaseException as exc:
        conn.rollback()
        logger.error("가져오기 묶음 실패 (reason=%s)", type(exc).__name__)
        if current is None or not isinstance(exc, Exception) or isinstance(exc, sqlite3.OperationalError):
            raise
        SESSION.record([_skipped(current, Skip("import_failed"))])
        raise BatchFailed(current.display) from exc
    SESSION.record(results)
    imported = sum(1 for r in results if r.status == "imported")
    logger.info("가져오기 묶음 (imported=%d skipped=%d)", imported, len(results) - imported)
    return results


def new_batch() -> str:
    """묶음 번호 — 단일 실행 앱에서 겹치지 않고 사람이 읽을 수 있다."""
    return datetime.now().isoformat(timespec="microseconds")
