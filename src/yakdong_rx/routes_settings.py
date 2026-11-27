"""설정 API 라우터 — 읽기·저장·파일 이름 예시(001-N9).

검증은 서버 하나다(ADR-002 3-8). 화면은 사람이 친 문자열을 보내고, 걸린 칸은 ``422``
``{errors: [{field, reason, message}]}``로 **전부** 돌려받아 그 칸 아래에 보인다.
숫자는 입력칸으로 돌아가므로 전부 ``format_exact`` 문자열이다(ADR-002 3-4).

이 모듈은 ``settings``의 함수만 부르고 스키마를 고치지 않는다(ADR-001 §1 구속 대상).
받기 알림 창구 하나만 ``update``의 읽기 함수를 부른다(ADR-006 16-1).
DB 위치·포트는 보여 주기만 한다(원장님 결정 2026-10-04) — 저장 본문에 그 칸이 없다.
"""
from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from yakdong_rx import __version__, config, db, numfmt, publish, settings, update

# 접두·태그 줄은 001-N18이 쓰고 이후 아무도 고치지 않는다(ADR-002 2-2).
router = APIRouter(prefix="/api/settings", tags=["settings"])

# 터무니없이 큰 요청을 받지 않는 문턱일 뿐이다. 칸별 상한은 `settings`가 사유와 함께 막는다.
Text = Annotated[str, Field(max_length=1000)]

#: 파일 이름 예시에 쓰는 가짜 값. 실제 환자가 아니다.
_EXAMPLE_CHART_NO = "0001"
_EXAMPLE_NAME = "홍길동"


class KindOut(BaseModel):
    slot: int
    name: str
    chub_count: str
    dose_cc: str
    po_count: str


class BootOut(BaseModel):
    """부트 설정. ``db_path``·``port``는 읽기 전용이다. ``port``가 ``None``이면 기동마다 빈 포트를 고른다."""

    app_dir: str
    db_path: str
    port: int | None
    backup_dir: str
    backup_dir_is_default: bool
    backup_keep: str
    #: 자동 업데이트 켬/끔. ``update_supported``가 거짓(맥·개발 실행)이면 화면이 칸을 감춘다(ADR-006 14-3).
    auto_update: bool
    #: 손으로 고친 값이 참·거짓이 아니어서 끔으로 보고 있다(ADR-006 7-1).
    auto_update_invalid: bool
    update_supported: bool
    #: 같은 판을 두 번 설치하지 못해 멈췄다 — 설정 화면에 한 줄 알린다(ADR-006 5-4).
    update_failed: bool
    #: 지금 실행 중인 판 번호(`yakdong_rx.__version__`). 설정 목차 아래에 보인다.
    version: str


class SettingsOut(BaseModel):
    don_to_gram: str
    liquid1_coef: str
    liquid1_const: str
    liquid2_coef: str
    liquid2_const: str
    liquid2_enabled: bool
    auto_calc_default: bool
    payment_print: bool
    mono_print: bool
    #: ``None``이면 앱 기본 자리(``default_export_dir``)다.
    export_dir: str | None
    default_export_dir: str
    #: ``None``이면 함께 배포한 서식이다.
    template_path: str | None
    name_format: str
    name_example: str
    kinds: list[KindOut]
    boot: BootOut


class KindIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slot: int
    name: Text
    chub_count: Text
    dose_cc: Text
    po_count: Text


class SettingsIn(BaseModel):
    """설정 화면 전체. 경로 칸의 ``null``은 「앱 기본값으로」다 — 빈 문자열과 다르다."""

    model_config = ConfigDict(extra="forbid")
    don_to_gram: Text
    liquid1_coef: Text
    liquid1_const: Text
    liquid2_coef: Text
    liquid2_const: Text
    liquid2_enabled: bool
    auto_calc_default: bool
    payment_print: bool
    mono_print: bool
    export_dir: Text | None
    template_path: Text | None
    name_format: Text
    kinds: list[KindIn] = Field(max_length=5)
    backup_dir: Text | None
    backup_keep: Text
    auto_update: bool


class UpdateStatusOut(BaseModel):
    """받기 알림 창구(ADR-006 16-2). 칸을 더하지 않는다. 맥·개발 실행·끔이면 거짓·0·0이다."""

    active: bool
    #: 이 프로세스에서 설치기 받기를 시작한 횟수.
    started: int
    #: 이 프로세스에서 받기를 마쳐 대기로 적은 횟수.
    ready: int


class FieldErrorOut(BaseModel):
    field: str
    reason: str
    message: str


class SettingsRejectedOut(BaseModel):
    errors: list[FieldErrorOut]


class NamePreviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name_format: Text


class NamePreviewOut(BaseModel):
    """둘 중 하나만 찬다 — 예시 파일 이름 또는 그 칸의 사유."""

    example: str | None
    error: FieldErrorOut | None


def _example(name_format: str) -> str:
    stem = publish.file_stem(
        name_format, pres_date=date.today(), chart_no=_EXAMPLE_CHART_NO, name=_EXAMPLE_NAME
    )
    return f"{stem}.xlsx"


def _kind_number(value: float) -> str:
    # 0은 스키마 시드가 심은 "아직 채운 적 없음" 표시다. 이름 있는 약종은 0을 저장할 수 없으므로
    # (범위가 0을 막는다) 0을 빈 칸으로 보여도 저장값과 어긋나는 경우가 없다.
    return "" if value == 0 else numfmt.format_exact(value)


def _error_out(error: settings.SettingsError) -> FieldErrorOut:
    return FieldErrorOut(field=error.field, reason=error.reason, message=str(error))


def _settings_out() -> SettingsOut:
    with db.connect() as conn:
        snap = settings.load_snapshot(conn)
        kinds = settings.medicine_kinds(conn)
    boot = settings.boot_view()
    return SettingsOut(
        don_to_gram=numfmt.format_exact(snap.don_to_gram),
        liquid1_coef=numfmt.format_exact(snap.liquid1_coef),
        liquid1_const=numfmt.format_exact(snap.liquid1_const),
        liquid2_coef=numfmt.format_exact(snap.liquid2_coef),
        liquid2_const=numfmt.format_exact(snap.liquid2_const),
        liquid2_enabled=snap.liquid2_enabled,
        auto_calc_default=snap.auto_calc_default,
        payment_print=snap.payment_print,
        mono_print=snap.mono_print,
        export_dir=None if snap.export_dir is None else str(snap.export_dir),
        default_export_dir=str(config.DEFAULT_EXPORT_DIR),
        template_path=None if snap.template_path is None else str(snap.template_path),
        name_format=snap.name_format,
        name_example=_example(snap.name_format),
        kinds=[
            KindOut(
                slot=kind.slot,
                name=kind.name,
                chub_count=_kind_number(kind.chub_count),
                dose_cc=_kind_number(kind.dose_cc),
                po_count=_kind_number(kind.po_count),
            )
            for kind in kinds
        ],
        boot=BootOut(
            app_dir=str(boot.app_dir),
            db_path=str(boot.db_path),
            port=boot.port,
            backup_dir=str(boot.backup_dir),
            backup_dir_is_default=boot.backup_dir_is_default,
            backup_keep=numfmt.format_exact(boot.backup_keep),
            auto_update=boot.auto_update,
            auto_update_invalid=boot.auto_update_invalid,
            update_supported=boot.update_supported,
            update_failed=boot.update_failed,
            version=__version__,
        ),
    )


def _flag(value: bool) -> str:
    return "1" if value else "0"


@router.get("")
def read_settings() -> SettingsOut:
    return _settings_out()


@router.put("", responses={422: {"model": SettingsRejectedOut}})
def save_settings(body: SettingsIn) -> SettingsOut:
    """설정 화면 전체를 저장한다. 하나라도 걸리면 아무것도 저장하지 않고 걸린 칸을 전부 돌려준다."""
    with db.connect() as conn:
        try:
            settings.save_all(
                conn,
                values={
                    "don_to_gram": body.don_to_gram,
                    "liquid1_coef": body.liquid1_coef,
                    "liquid1_const": body.liquid1_const,
                    "liquid2_coef": body.liquid2_coef,
                    "liquid2_const": body.liquid2_const,
                    "liquid2_enabled": _flag(body.liquid2_enabled),
                    "auto_calc_default": _flag(body.auto_calc_default),
                    "payment_print": _flag(body.payment_print),
                    "mono_print": _flag(body.mono_print),
                    "export_dir": body.export_dir,
                    # 서식 파일 변경은 막혀 있다(발행은 기본 서식 고정) — 화면에 없는 칸이라 받지도
                    # 검증하지도 않는다. 예전 경로의 파일이 사라져도 설정 저장이 막히지 않는다.
                    "name_format": body.name_format,
                },
                kinds=[
                    settings.KindInput(
                        slot=kind.slot,
                        name=kind.name,
                        chub_count=kind.chub_count,
                        dose_cc=kind.dose_cc,
                        po_count=kind.po_count,
                    )
                    for kind in body.kinds
                ],
                boot={
                    settings.BOOT_BACKUP_DIR: body.backup_dir,
                    settings.BOOT_BACKUP_KEEP: body.backup_keep,
                    settings.BOOT_AUTO_UPDATE: _flag(body.auto_update),
                },
            )
        except settings.SettingsRejected as exc:
            return JSONResponse(  # type: ignore[return-value]
                status_code=422,
                content=SettingsRejectedOut(
                    errors=[_error_out(error) for error in exc.errors]
                ).model_dump(),
            )
    return _settings_out()


@router.get("/update-status")
def update_status() -> UpdateStatusOut:
    """받기 알림용 읽기 창구. 입력을 받지 않고 업데이트 동작에 아무것도 쓰거나 부르지 않는다(ADR-006 16-1)."""
    return UpdateStatusOut(**update.notice_status())


@router.post("/name-preview")
def name_preview(body: NamePreviewIn) -> NamePreviewOut:
    """파일 이름 형식의 예시. 상태를 바꾸지 않는다. 저장과 같은 검증을 지난다."""
    try:
        name_format = settings.check_name_format(body.name_format)
    except settings.SettingsError as exc:
        return NamePreviewOut(example=None, error=_error_out(exc))
    return NamePreviewOut(example=_example(name_format), error=None)
