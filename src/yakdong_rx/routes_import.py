"""엑셀 처방전 가져오기 API(ADR-003 §7). 모두 토큰이 필요하고 응답에 경로가 없다.

화면은 서버가 내준 다음 차례(``/next``)의 파일 번호를 5개씩 나눠 미리보기·가져오기를 부른다 — 서버에
백그라운드 작업이 없다. 세션이 파일별 마지막 결과를 기억하므로 취소(화면이 다음 묶음을 보내지 않음) 뒤에도
남은 파일부터 이어간다.

``HTTPException``·응답 문장에 파일 이름·환자 정보를 싣지 않는다. 올리기 머리글·본문을 로그에 남기지 않는다.
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Annotated, Literal
from urllib.parse import unquote

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from yakdong_rx import backup, config, db
from yakdong_rx import import_template as tpl
from yakdong_rx import importing

logger = logging.getLogger(__name__)

# 접두·태그 줄은 이 노드(002-N4)가 쓰고 이후 고치지 않는다.
router = APIRouter(prefix="/api/import", tags=["import"])

#: 올리기의 파일 이름 머리글(UTF-8 퍼센트 인코딩).
FILENAME_HEADER = "x-yakdong-filename"

Cell = Annotated[str, Field(pattern=r"^[A-Z]{1,3}[1-9][0-9]{0,6}$")]
Column = Annotated[str, Field(pattern=r"^[A-Z]{1,3}$")]
RowNo = Annotated[int, Field(ge=1, le=9_999_999)]
FieldKey = Literal[
    "date",
    "chart_no",
    "name",
    "formula_name",
    "formula_source",
    "chub_count",
    "dose_cc",
    "po_count",
    "total_herb_g",
    "total_liquid_cc",
    "total_liquid2_cc",
    "don_to_gram",
    "payment_amount",
]
Reason = Literal[
    "not_xlsx",
    "too_large",
    "locked_or_old",
    "unreadable",
    "multi_sheet",
    "form_mismatch",
    "missing_required",
    "invalid",
    "name_mismatch",
    "chart_conflict",
    "duplicate",
    "import_failed",
    # 서식 갈래(ADR-007 3-2)
    "no_formula_name",
    "no_herbs",
    "too_many_herbs",
    "too_long",
    "not_number",
    "name_repeated",
    "name_taken",
    "formula_changed",
]
Kind = Literal["patient", "formula"]


class ImportError_(BaseModel):
    message: str
    problems: list[str] = []


class ItemsIn(BaseModel):
    start_row: RowNo
    end_row: RowNo
    herb_name: Column
    processing: Column | None = None
    don: Column | None = None
    gram: Column | None = None


class MappingIn(BaseModel):
    """항목 → 칸 좌표. 이름표는 싣지 않는다 — 서버가 샘플에서 다시 계산한다."""

    fields: dict[FieldKey, Cell]
    items: ItemsIn | None = None


class LabelOut(BaseModel):
    for_: str = Field(serialization_alias="for")
    cell: str
    text: str


class TemplateOut(BaseModel):
    mapping: MappingIn
    labels: list[LabelOut]
    saved_at: str


class SourceOut(BaseModel):
    id: int
    display: str
    kind: Kind = "patient"


_ZERO = {"total": 0, "unchecked": 0, "ok": 0, "skipped": 0, "imported": 0}


class KindCounts(BaseModel):
    total: int
    unchecked: int
    ok: int
    skipped: int
    imported: int


class ByKindCounts(BaseModel):
    patient: KindCounts
    formula: KindCounts


class CountsOut(BaseModel):
    """두 갈래 합계 다섯 칸 + 갈래별 개수(ADR-007 5-1). 화면은 갈래별 수를 빼서 셈하지 않는다."""

    total: int
    unchecked: int
    ok: int
    skipped: int
    imported: int
    # 기본값은 생성 타입을 선택 칸으로 두려는 것이다 — 서버는 언제나 채워 보낸다(007-N4 선택지 결정).
    by_kind: ByKindCounts = Field(
        default_factory=lambda: ByKindCounts(patient=KindCounts(**_ZERO), formula=KindCounts(**_ZERO))
    )
    #: 세션 전체에서 덮어쓰기로 고른 서식 수.
    overwrite_selected: int = Field(default_factory=int)


class SessionOut(BaseModel):
    sample: SourceOut | None
    counts: CountsOut
    #: 넣은 순서로 앞의 몇 개만(「넣은 파일 보기」). 전체 수는 ``counts.total``.
    first_sources: list[SourceOut]
    round_size: int
    template: TemplateOut | None
    template_broken: bool
    #: 확인하지 않은 서식이 남아 서식 저장을 미루는 중이면 그 문장(ADR-007 3-4), 아니면 ``None``.
    formula_hold_note: str | None = None


class GridMerge(BaseModel):
    r1: int
    c1: int
    r2: int
    c2: int


class GridCell(BaseModel):
    r: int
    c: int
    text: str


class GridOut(BaseModel):
    rows: int
    cols: int
    col_widths_px: list[int]
    row_heights_px: list[int]
    merges: list[GridMerge]
    cells: list[GridCell]
    truncated: bool


class SampleOut(BaseModel):
    display: str
    grid: GridOut
    guess: MappingIn
    guess_source: Literal["app", "labels", "none"]
    problem: str | None


class ResolveIn(BaseModel):
    mapping: MappingIn
    revision: int


class ResolvedField(BaseModel):
    key: FieldKey
    cell: str
    text: str
    value: str
    problem: str | None


class ResolveOut(BaseModel):
    revision: int
    fields: list[ResolvedField]
    labels: list[LabelOut]


class TemplateIn(BaseModel):
    mapping: MappingIn


class CheckIn(BaseModel):
    ids: list[int] = Field(max_length=importing.MAX_IDS_PER_REQUEST)
    #: 앞의 미리보기 결과를 비우고 처음부터. 화면의 차례 진행은 끄고 이어 쓴다.
    restart: bool = False


class FileResultOut(BaseModel):
    id: int
    display: str
    status: Literal["ok", "imported", "skipped"]
    reason: Reason | None
    message: str | None
    new_patient: bool
    notes: list[str]
    # 서식 갈래(ADR-007 5-1) — 환자 결과는 모두 기본값이다.
    kind: Kind = "patient"
    patient_info: bool = False
    formula_name: str | None = None
    overwrite: bool = False
    replaced: bool = False
    caution: Literal["read", "none", "unknown"] | None = None
    caution_note: str | None = None


class ResultsOut(BaseModel):
    results: list[FileResultOut]


class SkippedOut(BaseModel):
    #: 넣은 순서로 앞 ``LISTED_SKIPPED``개.
    results: list[FileResultOut]
    #: 사유별 전체 개수.
    by_reason: dict[Reason, int]
    #: 갈래별 사유 개수. 기본값은 생성 타입용 — 서버는 언제나 채워 보낸다.
    by_kind_reason: dict[Kind, dict[Reason, int]] = Field(default_factory=dict)


class OverwriteIn(BaseModel):
    ids: list[int] = Field(default_factory=list, max_length=importing.MAX_IDS_PER_REQUEST)
    on: bool
    #: 참이면 ``ids``를 보지 않고 세션의 「같은 이름 있음」 서식 전부에 적용한다.
    all: bool = False


class OverwriteOut(BaseModel):
    #: 바뀐 결과 앞 50개.
    results: list[FileResultOut]
    #: 바뀐 개수.
    changed: int


class FlagsOut(BaseModel):
    #: 표시(환자 정보 있음·복용주의 못 읽음)가 달린 서식 결과, 넣은 순서로 앞 ``LISTED_FORMULA_FLAGS``개.
    results: list[FileResultOut]
    truncated: bool


class BeginOut(BaseModel):
    batch: str


class CommitIn(BaseModel):
    batch: str = Field(max_length=64)
    ids: list[int] = Field(max_length=importing.MAX_IDS_PER_REQUEST)


# --------------------------------------------------------------------------- 도우미


def _error(status: int, message: str, problems: list[str] | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, content={"message": message, "problems": problems or []})


def _no_sample() -> JSONResponse:
    return _error(409, "샘플 처방전을 먼저 넣어 주세요.")


def _no_template() -> JSONResponse:
    return _error(409, "샘플 템플릿을 먼저 저장해 주세요.")


def _to_mapping(body: MappingIn) -> tpl.Mapping:
    items = None
    if body.items is not None:
        items = tpl.Items(**body.items.model_dump())
    return tpl.Mapping(fields=dict(body.fields), items=items)


def _mapping_out(mapping: tpl.Mapping) -> MappingIn:
    return MappingIn.model_validate(mapping.to_json())


def _labels_out(labels) -> list[LabelOut]:
    return [LabelOut(for_=lb.for_, cell=lb.cell, text=lb.text) for lb in labels]


def _template_out(template: tpl.Template) -> TemplateOut:
    return TemplateOut(
        mapping=_mapping_out(template.mapping), labels=_labels_out(template.labels), saved_at=template.saved_at
    )


def _session_out() -> SessionOut:
    sample, sources = importing.SESSION.snapshot()
    with db.connect() as conn:
        loaded = tpl.load(conn)
    return SessionOut(
        sample=None if sample is None else SourceOut(id=sample.id, display=sample.display),
        counts=CountsOut(
            **importing.SESSION.counts(),
            by_kind=ByKindCounts(**importing.SESSION.counts_by_kind()),
            overwrite_selected=importing.SESSION.overwrite_selected(),
        ),
        first_sources=[
            SourceOut(id=s.id, display=s.display, kind=s.kind) for s in sources[: importing.LISTED_SOURCES]
        ],
        round_size=importing.ROUND_SIZE,
        template=None if loaded.template is None else _template_out(loaded.template),
        template_broken=loaded.broken,
        formula_hold_note=importing.SESSION.formula_hold_note(),
    )


def _results_out(results: list[importing.FileResult]) -> ResultsOut:
    return ResultsOut(
        results=[
            FileResultOut(
                id=r.id,
                display=r.display,
                status=r.status,  # type: ignore[arg-type]
                reason=r.reason,  # type: ignore[arg-type]
                message=r.message,
                new_patient=r.new_patient,
                notes=list(r.notes),
                kind=r.kind,
                patient_info=r.patient_info,
                formula_name=r.formula_name,
                overwrite=r.overwrite,
                replaced=r.replaced,
                caution=r.caution,
                caution_note=r.caution_note,
            )
            for r in results
        ]
    )


def _open_sample() -> tuple[tpl.Sheet | None, str | None, str]:
    """세션의 샘플을 연다 → ``(시트, 문제 문장, 표시 이름)``. 샘플이 없으면 ``LookupError``."""
    sample, _ = importing.SESSION.snapshot()
    if sample is None:
        raise LookupError("no sample")
    try:
        wb = importing.open_workbook(sample)
    except importing.Skip as skip:
        return None, importing.MESSAGES[skip.reason], sample.display
    except Exception as exc:  # noqa: BLE001 - 남이 만든 파일: 어떤 예외든 「열 수 없음」
        logger.warning("가져오기 파일 읽기 실패 (reason=%s)", type(exc).__name__)
        return None, importing.MESSAGES["unreadable"], sample.display
    if not wb.worksheets:  # 차트 시트만 있는 통합문서
        return None, importing.MESSAGES["unreadable"], sample.display
    problem = None
    if any(tpl.sheet_has_values(ws) for ws in wb.worksheets[1:]):
        problem = importing.MESSAGES["multi_sheet"]
    return tpl.Sheet(wb.worksheets[0]), problem, sample.display


def _empty_grid() -> GridOut:
    return GridOut(rows=0, cols=0, col_widths_px=[], row_heights_px=[], merges=[], cells=[], truncated=False)


async def _read_body(request: Request) -> bytes | None:
    """본문을 상한까지 읽는다. 넘으면 ``None``."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > importing.MAX_SOURCE_BYTES:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def _filename(request: Request) -> str:
    return importing.display_name(unquote(request.headers.get(FILENAME_HEADER, ""), errors="replace"))


_UPLOAD_DOC = {
    "requestBody": {
        "required": True,
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
    }
}


# --------------------------------------------------------------------------- 세션


@router.post("/session")
def reset_session() -> SessionOut:
    """가져오기 페이지가 열릴 때 목록을 비운다. 현재 템플릿을 싣는다."""
    importing.SESSION.reset()
    return _session_out()


@router.get("/session")
def get_session() -> SessionOut:
    return _session_out()


@router.post(
    "/sample/upload",
    openapi_extra=_UPLOAD_DOC,
    responses={413: {"model": ImportError_}},
)
async def upload_sample(request: Request) -> SourceOut:
    """다리 없는 개발 실행의 샘플 올리기. 원본 바이트 하나."""
    data = await _read_body(request)
    if data is None:
        return _error(413, importing.MESSAGES["too_large"])  # type: ignore[return-value]
    source = await run_in_threadpool(importing.SESSION.set_sample_bytes, _filename(request), data)
    return SourceOut(id=source.id, display=source.display)


@router.post(
    "/sources/upload",
    openapi_extra=_UPLOAD_DOC,
    responses={409: {"model": ImportError_}, 413: {"model": ImportError_}},
)
async def upload_source(request: Request, kind: Kind = "patient") -> SourceOut:
    """다리 없는 개발 실행(또는 폴더 드롭이 안 될 때)의 파일 올리기. 원본 바이트 하나.

    올린 파일은 이름뿐이라 자동 분류가 없다 — ``kind=formula``가 서식 갈래로 넣는다(ADR-007 2-2).
    """
    data = await _read_body(request)
    if data is None:
        return _error(413, importing.MESSAGES["too_large"])  # type: ignore[return-value]
    try:
        source = await run_in_threadpool(
            lambda: importing.SESSION.add_bytes(_filename(request), data, formula=kind == "formula")
        )
    except importing.SourceLimit as exc:
        return _error(409, str(exc))  # type: ignore[return-value]
    return SourceOut(id=source.id, display=source.display, kind=source.kind)


# --------------------------------------------------------------------------- 샘플·템플릿


@router.get("/sample", responses={409: {"model": ImportError_}})
def get_sample() -> SampleOut:
    """샘플을 칸 모양으로 — 격자·자동 인식 대응·인식 출처."""
    try:
        sheet, problem, display = _open_sample()
    except LookupError:
        return _no_sample()  # type: ignore[return-value]
    if sheet is None:
        return SampleOut(
            display=display, grid=_empty_grid(), guess=MappingIn(fields={}), guess_source="none", problem=problem
        )
    mapping, source = tpl.guess(sheet)
    g = tpl.grid(sheet)
    return SampleOut(
        display=display,
        grid=GridOut(
            rows=g.rows,
            cols=g.cols,
            col_widths_px=g.col_widths_px,
            row_heights_px=g.row_heights_px,
            merges=[GridMerge(**m) for m in g.merges],
            cells=[GridCell(**c) for c in g.cells],
            truncated=g.truncated,
        ),
        guess=_mapping_out(mapping),
        guess_source=source,  # type: ignore[arg-type]
        problem=problem,
    )


@router.post("/sample/resolve", responses={409: {"model": ImportError_}})
def resolve_sample(body: ResolveIn) -> ResolveOut:
    """칸을 옮길 때마다 — 그 위치에서 읽은 해석 값과 잡힌 이름표. ``revision``은 그대로 돌려준다."""
    try:
        sheet, problem, _ = _open_sample()
    except LookupError:
        return _no_sample()  # type: ignore[return-value]
    if sheet is None:
        return _error(409, problem or importing.MESSAGES["unreadable"])  # type: ignore[return-value]
    mapping = tpl.normalize_mapping(sheet, _to_mapping(body.mapping))
    return ResolveOut(
        revision=body.revision,
        fields=[
            ResolvedField(key=r.key, cell=r.cell, text=r.text, value=r.value, problem=r.problem)  # type: ignore[arg-type]
            for r in tpl.resolve(sheet, mapping)
        ],
        labels=_labels_out(tpl.labels_for(sheet, mapping)),
    )


@router.put("/template", responses={409: {"model": ImportError_}, 422: {"model": ImportError_}})
def save_template(body: TemplateIn) -> TemplateOut:
    """샘플 템플릿을 갈아 끼워 저장한다. 이름표는 서버가 샘플에서 다시 계산한다."""
    try:
        sheet, problem, _ = _open_sample()
    except LookupError:
        return _no_sample()  # type: ignore[return-value]
    if sheet is None:
        return _error(409, problem or importing.MESSAGES["unreadable"])  # type: ignore[return-value]
    mapping = tpl.normalize_mapping(sheet, _to_mapping(body.mapping))
    labels = tpl.labels_for(sheet, mapping)
    problems = tpl.validate(mapping, labels)
    if problems:
        return _error(422, "샘플 템플릿을 저장할 수 없습니다.", problems)  # type: ignore[return-value]
    with db.connect() as conn:
        saved = tpl.save(conn, mapping, labels)
    importing.SESSION.forget_checks()  # 앞 미리보기는 옛 템플릿으로 판정했다
    return _template_out(saved)


# --------------------------------------------------------------------------- 미리보기·가져오기


def _current_template() -> tpl.Template | None:
    with db.connect() as conn:
        return tpl.load(conn).template


@router.get("/next")
def next_round(stage: Literal["check", "commit"]) -> list[SourceOut]:
    """다음 차례의 파일 — ``check``는 아직 확인하지 않은 것, ``commit``은 확인해서 가져올 수 있는 것."""
    return [SourceOut(id=s.id, display=s.display, kind=s.kind) for s in importing.SESSION.next_round(stage)]


@router.get("/skipped")
def skipped() -> SkippedOut:
    """이 세션에서 건너뛴 파일 — 차례를 넘어 쌓인다. 이름은 앞 일부만, 사유별 개수는 전부."""
    listed, by_reason = importing.SESSION.skipped()
    return SkippedOut(
        results=_results_out(listed).results,
        by_reason=by_reason,  # type: ignore[arg-type]
        by_kind_reason=importing.SESSION.skipped_by_kind(),  # type: ignore[arg-type]
    )


@router.get("/formula-flags")
def formula_flags() -> FlagsOut:
    """표시(환자 정보 있음·복용주의 못 읽음)가 달린 서식 결과 — 상태와 무관하게(ADR-007 5-1)."""
    listed, truncated = importing.SESSION.formula_flags()
    return FlagsOut(results=_results_out(listed).results, truncated=truncated)


@router.post("/overwrite", responses={409: {"model": ImportError_}})
def overwrite(body: OverwriteIn) -> OverwriteOut:
    """「같은 이름 있음」 서식의 덮어쓰기 체크(ADR-007 4-4). 조건에 맞지 않는 번호는 바꾸지 않고 응답에서 뺀다."""
    if _current_template() is None:
        return _no_template()  # type: ignore[return-value]
    changed, count = importing.SESSION.set_overwrite(body.ids, body.on, every=body.all)
    return OverwriteOut(results=_results_out(changed).results, changed=count)


@router.post("/check", responses={409: {"model": ImportError_}})
def check(body: CheckIn) -> ResultsOut:
    """미리보기 한 묶음. 쓰지 않는다. 첫 묶음(``restart``)이 미리보기 상태를 비운다."""
    with importing.SESSION.lock:
        generation = importing.SESSION.generation  # 템플릿을 읽기 전 — 그 사이 저장되면 판정하지 않는다
    template = _current_template()
    if template is None:
        return _no_template()  # type: ignore[return-value]
    sources = importing.SESSION.find(body.ids)
    with db.connect() as conn:
        results = importing.check(
            conn, sources, template, restart=body.restart, today=date.today(), generation=generation
        )
    return _results_out(results)


@router.post("/begin", responses={409: {"model": ImportError_}, 503: {"model": ImportError_}})
def begin() -> BeginOut:
    """가져오기 직전 백업을 뜨고 묶음 번호를 낸다. 백업이 실패하면 가져오지 않는다(ADR-003 §8)."""
    if _current_template() is None:
        return _no_template()  # type: ignore[return-value]
    try:
        backup_root = config.backup_dir()
        backup.ensure_default_backup_dir(backup_root)
        backup.dated_backup(config.db_path(), backup_root, backup.IMPORT_LABEL)
    except Exception as exc:  # noqa: BLE001 - 백업 실패는 사유 종류만 남기고 가져오지 않는다
        logger.error("가져오기 직전 백업 실패 (reason=%s)", type(exc).__name__)
        return _error(503, "백업에 실패해 가져오지 않았습니다.")  # type: ignore[return-value]
    try:
        backup.prune_backups(backup_root, backup.IMPORT_LABEL, config.backup_keep())
    except Exception as exc:  # noqa: BLE001 - 회전 실패는 진행을 막지 않는다(백업은 떴다)
        logger.warning("백업 회전 실패 (label=%s, reason=%s)", backup.IMPORT_LABEL, type(exc).__name__)
    batch = importing.new_batch()
    with importing.SESSION.lock:
        importing.SESSION.batch = batch
    return BeginOut(batch=batch)


@router.post("/commit", responses={409: {"model": ImportError_}, 500: {"model": ImportError_}})
def commit(body: CommitIn) -> ResultsOut:
    """가져오기 한 묶음 — 요청 하나가 트랜잭션 하나. 세션의 묶음 번호만 받는다."""
    with importing.SESSION.lock:
        current = importing.SESSION.batch
    if current is None or body.batch != current:
        return _error(409, "가져오기를 처음부터 다시 시작해 주세요.")  # type: ignore[return-value]
    template = _current_template()
    if template is None:
        return _no_template()  # type: ignore[return-value]
    sources = importing.SESSION.find(body.ids)
    try:
        with db.connect() as conn:
            results = importing.commit(conn, sources, template, batch=current, today=date.today())
    except importing.BatchFailed as exc:
        return _error(  # type: ignore[return-value]
            500, f"「{exc.display}」에서 오류가 나 이번 묶음을 되돌렸습니다. 그 파일은 빼 두었으니 가져오기를 다시 눌러 주세요."
        )
    return _results_out(results)
