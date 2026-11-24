"""확장 서술 어휘 보강 시험 — 005-N9 묶음 1. ADR-004 결정 14·15.

흉내 확장만 쓴다. 이름·번호·아이디는 명백한 가짜 값이다.
"""
from __future__ import annotations

import datetime
from pathlib import Path

import pytest
from pydantic import ValidationError
from starlette.testclient import TestClient

from yakdong_rx import app as app_module
from yakdong_rx import extension as ext
from yakdong_rx import routes_ext

TOKEN = "test-token-0123456789"
HEADERS = {"x-yakdong-token": TOKEN, "sec-fetch-site": "same-origin"}

COLUMNS = (ext.TableColumn(name="col_a", label="가"), ext.TableColumn(name="col_b", label="나", readonly=True))
ROWS = (
    ext.TableRow(key="k1", cells=("a1", "b1")),
    ext.TableRow(key="k2", cells=("a2", "b2"), removed=True),
)


class Script:
    def __init__(self) -> None:
        self.steps: list[ext.Step] = []
        self.on: dict[str, object] = {}
        self.rows = ext.Rows(state="ok")

    def step(self, step: ext.Step):
        self.steps.append(step)
        handler = self.on.get(step.intent)
        if handler is not None:
            return handler(step) if callable(handler) else handler
        return ext.Form(title="입력")


class FixedDate(datetime.date):
    @classmethod
    def today(cls):
        return cls(2026, 11, 24)  # 화요일


@pytest.fixture
def script() -> Script:
    return Script()


@pytest.fixture
def client(tmp_path: Path, boot_settings, script: Script):
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    boot_settings({"db_path": str(tmp_path / "rx.db"), "backup_dir": str(backup_dir)})
    sample = ext.Extension(
        id="ext_a",
        title="예시 확장",
        api_version=ext.API_VERSION,
        list_slot=ext.ListSlot(poll_seconds=2, rows=lambda: script.rows, resolve=lambda ref: ext.Gone()),
        actions=(
            ext.Action(id="free", label="예시 단추", needs="none", step=script.step),
            ext.Action(id="pat", label="환자 단추", needs="patient", step=script.step),
        ),
        run=None,
    )
    application = app_module.create_app(web_dir=None, extensions=[sample])
    application.state.api_token = TOKEN
    with TestClient(application, base_url="http://127.0.0.1") as c:
        yield c


def post(client: TestClient, intent: str, action: str = "free", **body) -> dict:
    res = client.post(f"/api/ext/ext_a/actions/{action}/step", json={"intent": intent, **body}, headers=HEADERS)
    assert res.status_code == 200, res.text
    return res.json()


def table_field() -> ext.Field:
    return ext.Field(name="tbl", kind="table", label="표", columns=COLUMNS, rows=ROWS)


# ── 1. 오늘 ─────────────────────────────────────────────────────────────────────


def test_every_step_response_carries_server_today_with_weekday_label(client, monkeypatch):
    monkeypatch.setattr(routes_ext, "date", FixedDate)

    out = post(client, "start")

    assert out["today"] == {"value": "2026-11-24", "label": "오늘 11/24(화)"}


def test_today_label_has_no_zero_padding_and_covers_sunday(client, monkeypatch):
    class Sunday(datetime.date):
        @classmethod
        def today(cls):
            return cls(2026, 1, 4)

    monkeypatch.setattr(routes_ext, "date", Sunday)

    assert post(client, "start")["today"] == {"value": "2026-01-04", "label": "오늘 1/4(일)"}


def test_today_is_also_on_the_prior_warning_response_without_screen(client, script, monkeypatch):
    monkeypatch.setattr(routes_ext, "date", FixedDate)
    pid = client.post("/api/patients", json={"chart_no": "0001", "name": "홍길동"}, headers=HEADERS).json()["id"]
    script.on["confirm"] = ext.Result(tone="unknown")
    script.on["next"] = ext.Confirm(title="확인", confirm_label="실행")
    sid = post(client, "start", "pat", patient_id=pid)["session"]
    sid = post(client, "next", "pat", session=sid)["session"]
    post(client, "confirm", "pat", session=sid)

    warn = post(client, "start", "pat", patient_id=pid)

    assert warn["prior"] == "unknown"
    assert warn["screen"] is None
    assert warn["today"] == {"value": "2026-11-24", "label": "오늘 11/24(화)"}


def test_date_field_today_flag_defaults_off_and_passes_through(client, script):
    script.on["start"] = ext.Form(
        title="입력",
        fields=(
            ext.Field(name="d_on", kind="date", label="날짜", today=True),
            ext.Field(name="d_off", kind="date", label="날짜2"),
        ),
    )

    fields = post(client, "start")["screen"]["fields"]

    assert [f["today"] for f in fields] == [True, False]


# ── 2. 단추 ─────────────────────────────────────────────────────────────────────


def test_button_field_is_described_and_its_change_reaches_the_extension_with_field_and_inputs(client, script):
    script.on["start"] = ext.Form(
        title="입력",
        fields=(
            ext.Field(name="memo", kind="text", label="메모"),
            ext.Field(name="fill", kind="button", label="채우기", confirm_text="덮어씁니다"),
        ),
    )
    started = post(client, "start")
    button = started["screen"]["fields"][1]
    assert (button["kind"], button["confirm_text"]) == ("button", "덮어씁니다")

    post(client, "change", session=started["session"], field="fill", inputs={"memo": "홍길동"}, revision=2)

    step = script.steps[-1]
    assert step.intent == "change"
    assert step.field == "fill"
    assert step.inputs == {"memo": "홍길동"}


# ── 3. 표 ───────────────────────────────────────────────────────────────────────


def test_table_field_is_described_as_given(client, script):
    script.on["start"] = ext.Form(title="입력", fields=(table_field(),))

    field = post(client, "start")["screen"]["fields"][0]

    assert field["kind"] == "table"
    assert [(c["name"], c["label"], c["readonly"]) for c in field["columns"]] == [("col_a", "가", False), ("col_b", "나", True)]
    assert [(r["key"], r["cells"], r["removed"]) for r in field["rows"]] == [
        ("k1", ["a1", "b1"], False),
        ("k2", ["a2", "b2"], True),
    ]


def test_request_tables_reach_the_extension_as_table_value_tuples(client, script):
    sid = post(client, "start")["session"]
    tables = {
        "tbl": [
            {"key": "k1", "cells": {"col_a": "x", "col_b": "y"}, "removed": False},
            {"key": "k2", "cells": {"col_a": "z"}, "removed": True},
        ]
    }

    post(client, "change", session=sid, field="tbl", tables=tables)

    got = script.steps[-1].tables
    assert got == {
        "tbl": (
            ext.TableValue(key="k1", cells={"col_a": "x", "col_b": "y"}, removed=False),
            ext.TableValue(key="k2", cells={"col_a": "z"}, removed=True),
        )
    }
    assert isinstance(got["tbl"], tuple)


def test_step_tables_is_an_empty_mapping_when_the_request_has_no_tables(client, script):
    post(client, "start")

    assert dict(script.steps[-1].tables) == {}


def test_request_table_row_without_key_is_rejected(client):
    res = client.post(
        "/api/ext/ext_a/actions/free/step",
        json={"intent": "change", "tables": {"tbl": [{"key": "", "cells": {}}]}},
        headers=HEADERS,
    )

    assert res.status_code == 422


# ── 4. 표 검증 ──────────────────────────────────────────────────────────────────


def test_table_field_without_columns_fails_validation():
    with pytest.raises(ValidationError):
        ext.Field(name="tbl", kind="table", label="표", columns=())


def test_table_row_with_wrong_cell_count_fails_validation():
    with pytest.raises(ValidationError):
        ext.Field(name="tbl", kind="table", label="표", columns=COLUMNS, rows=(ext.TableRow(key="k", cells=("only",)),))


def test_extension_form_with_mismatched_cells_built_around_validation_is_not_drawn(client, script):
    bad_field = ext.Field.model_construct(
        name="tbl",
        kind="table",
        label="표",
        columns=COLUMNS,
        rows=(ext.TableRow(key="k1", cells=("a1",)),),
    )
    script.on["start"] = ext.Form.model_construct(title="입력", fields=(bad_field,))

    out = post(client, "start")

    assert out["screen"]["kind"] == "result"
    assert out["screen"]["tone"] == "error"
    assert "확장 응답을 그리지 못했습니다" in out["screen"]["message"]
    assert out["session"] == ""


# ── 5. 고를 수 없는 줄 ──────────────────────────────────────────────────────────


def test_row_disabled_reason_is_carried_by_the_list_response(client, script):
    script.rows = ext.Rows(
        state="ok",
        rows=(
            ext.Row(ref="r1", title="홍길동", disabled_reason="번호 없음"),
            ext.Row(ref="r2", title="김철수"),
        ),
    )

    out = client.get("/api/ext/ext_a/list", headers=HEADERS).json()

    assert [r["disabled_reason"] for r in out["rows"]] == ["번호 없음", ""]


def test_row_disabled_reason_allows_20_chars_and_rejects_21():
    assert ext.Row(ref="r1", title="t", disabled_reason="가" * 20).disabled_reason == "가" * 20
    with pytest.raises(ValidationError):
        ext.Row(ref="r1", title="t", disabled_reason="가" * 21)


# ── 6. 기존 서술 ────────────────────────────────────────────────────────────────


def test_existing_field_and_form_pass_with_new_slots_at_defaults(client, script):
    field = ext.Field(name="memo", kind="text", label="메모")
    assert (field.today, field.confirm_text, field.columns, field.rows) == (False, "", (), ())
    assert ext.Row(ref="r1", title="t").disabled_reason == ""
    script.on["start"] = ext.Form(title="입력", fields=(field,))

    out = post(client, "start")

    assert out["screen"]["kind"] == "form"
    assert out["screen"]["fields"][0]["name"] == "memo"


def test_table_rejects_duplicate_column_names_and_row_keys() -> None:
    # Arrange — 열 이름이나 줄 열쇠가 겹치면 화면 줄·셀이 뒤섞인다
    columns = (ext.TableColumn(name="col_a", label="열A"), ext.TableColumn(name="col_a", label="열B"))
    rows = (ext.TableRow(key="k1", cells=("a",)), ext.TableRow(key="k1", cells=("b",)))

    # Act / Assert
    with pytest.raises(ValidationError):
        ext.Field(name="tbl_a", kind="table", label="표A", columns=columns)
    with pytest.raises(ValidationError):
        ext.Field(name="tbl_a", kind="table", label="표A", columns=columns[:1], rows=rows)
