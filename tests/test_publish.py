"""`publish.py` — 발행 이름·겹침·저장 폴더·장부 기록·열기. 가짜 값만 쓴다."""
from __future__ import annotations

import dataclasses
import logging
from datetime import date
from pathlib import Path

import pytest

from yakdong_rx import config, export, opener, patients, prescriptions, publish, settings
from yakdong_rx.prescriptions import Draft, DraftItem

TODAY = date(2026, 10, 4)


def make_draft() -> Draft:
    return Draft(
        pres_date="2026.10.1", formula_name="", formula_source="", medicine_kind_slot=None,
        chub_count="2", dose_cc="100", po_count="3", don_to_gram="4",
        items=(DraftItem("황기", "", "3.75"), DraftItem("감초", "", "1")),
        liquid_source="auto", liquid_manual=None, caution_tags=(), reference_tags=(),
        reference="", etc_caution="", memo="", payment_amount="", payment_date="",
        payment_method=None,
    )


@pytest.fixture
def out_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "out"
    folder.mkdir()
    return folder


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """실제 앱이 뜨지 않게 열기를 가로채고, 열려던 경로를 모은다."""
    calls: list[Path] = []
    monkeypatch.setattr(opener, "open_path", lambda path: calls.append(path))
    return calls


@pytest.fixture
def snap(conn, out_dir: Path):
    return dataclasses.replace(settings.load_snapshot(conn), export_dir=out_dir)


@pytest.fixture(autouse=True)
def default_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "default-exports"
    monkeypatch.setattr(config, "DEFAULT_EXPORT_DIR", path)
    return path


@pytest.fixture
def rx_id(conn) -> int:
    patient = patients.register(conn, "0001", "홍길동")
    outcome = prescriptions.save(
        conn, make_draft(), patient_id=patient.id, prescription_id=None,
        settings=settings.load_snapshot(conn), kinds=settings.medicine_kinds(conn),
        confirm_warnings=False, today=TODAY, now="2026-10-04T09:00:00",
    )
    return outcome.prescription_id


def row_of(conn, rid):
    return conn.execute("SELECT * FROM prescription WHERE id = ?", (rid,)).fetchone()


# ── 정상 발행 ────────────────────────────────────────────────────────────────


def test_publish_creates_file_records_it_and_keeps_revision(conn, snap, out_dir, opened, rx_id):
    before = row_of(conn, rx_id)

    done = publish.publish(conn, rx_id, snap, name_format=snap.name_format)

    assert done.file_name == "261001_0001_홍길동.xlsx"
    assert (out_dir / done.file_name).is_file()
    after = row_of(conn, rx_id)
    assert after["exported_file"] == str(out_dir / done.file_name)
    assert (after["revision"], after["updated_at"]) == (before["revision"], before["updated_at"])
    assert done.opened is True and opened == [out_dir / done.file_name]


# ── 겹침 번호 ────────────────────────────────────────────────────────────────


def test_same_name_gets_numbered_and_existing_file_is_not_overwritten(
    conn, snap, out_dir, opened, rx_id
):
    first = publish.publish(conn, rx_id, snap, name_format=snap.name_format)
    marker = out_dir / first.file_name
    original = marker.read_bytes()

    second = publish.publish(conn, rx_id, snap, name_format=snap.name_format)
    third = publish.publish(conn, rx_id, snap, name_format=snap.name_format)

    assert (second.file_name, third.file_name) == (
        "261001_0001_홍길동-2.xlsx", "261001_0001_홍길동-3.xlsx",
    )
    assert marker.read_bytes() == original
    assert row_of(conn, rx_id)["exported_file"] == str(out_dir / third.file_name)


def test_blocked_beyond_max_suffix_is_rejected(conn, snap, out_dir, opened, rx_id, monkeypatch):
    monkeypatch.setattr(publish, "MAX_SUFFIX", 2)
    publish.publish(conn, rx_id, snap, name_format=snap.name_format)
    publish.publish(conn, rx_id, snap, name_format=snap.name_format)

    with pytest.raises(publish.PublishRejected):
        publish.publish(conn, rx_id, snap, name_format=snap.name_format)

    assert sorted(p.name for p in out_dir.iterdir()) == [
        "261001_0001_홍길동-2.xlsx", "261001_0001_홍길동.xlsx",
    ]


def test_stored_template_path_is_ignored_and_bundled_template_is_used(
    conn, snap, out_dir, opened, rx_id, tmp_path
):
    # 서식 파일 변경은 막혀 있다 — 예전에 저장된 경로가 남아 있어도 발행은 기본 서식만 쓴다.
    stale = dataclasses.replace(snap, template_path=tmp_path / "none.xlsx")

    done = publish.publish(conn, rx_id, stale, name_format=snap.name_format)

    assert (out_dir / done.file_name).is_file()


def test_non_collision_rejection_stops_without_numbering(
    conn, snap, out_dir, opened, rx_id, tmp_path, monkeypatch
):
    monkeypatch.setattr(config, "BUNDLED_TEMPLATE_PATH", tmp_path / "none.xlsx")
    calls = []
    real = export.export_prescription

    def spy(*args, **kwargs):
        calls.append(kwargs["target"].name)
        return real(*args, **kwargs)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(export, "export_prescription", spy)
        with pytest.raises(publish.PublishRejected):
            publish.publish(conn, rx_id, snap, name_format=snap.name_format)

    assert calls == ["261001_0001_홍길동.xlsx"]
    assert list(out_dir.iterdir()) == []
    assert row_of(conn, rx_id)["exported_file"] is None


# ── file_stem ────────────────────────────────────────────────────────────────


def stem(fmt="{날짜}_{차트번호}_{이름}", *, name="홍길동", chart_no="0001", d=date(2026, 1, 5)):
    return publish.file_stem(fmt, pres_date=d, chart_no=chart_no, name=name)


def test_stem_replaces_path_and_control_characters_with_underscore():
    assert stem(name='a\\b/c:d*e?f"g<h>i|j\x01k\x7fl') == "260105_0001_a_b_c_d_e_f_g_h_i_j_k_l"


def test_stem_strips_trailing_dots_and_spaces():
    assert stem(name="홍길동. . ") == "260105_0001_홍길동"


def test_stem_that_strips_to_nothing_falls_back_to_a_fixed_name():
    assert stem("{이름}", name="..") == "처방전"


def test_stem_leaves_format_expressions_as_literal_text():
    assert stem("{0.__class__}_{이름}") == "{0.__class__}_홍길동"
    assert stem(name="{0.__class__}") == "260105_0001_{0.__class__}"


def test_stem_date_is_yymmdd_zero_padded():
    assert stem("{날짜}", d=date(2026, 1, 5)) == "260105"


# ── 거절 ─────────────────────────────────────────────────────────────────────


def test_deleted_prescription_is_rejected(conn, snap, out_dir, opened, rx_id):
    prescriptions.delete(conn, rx_id, patient_id=row_of(conn, rx_id)["patient_id"])

    with pytest.raises(publish.PublishRejected):
        publish.publish(conn, rx_id, snap, name_format=snap.name_format)

    assert list(out_dir.iterdir()) == [] and opened == []


def test_unknown_prescription_is_rejected(conn, snap):
    with pytest.raises(publish.PublishRejected):
        publish.publish(conn, 999, snap, name_format=snap.name_format)


# ── 저장 폴더 ────────────────────────────────────────────────────────────────


def test_unset_export_dir_uses_and_creates_default_dir(conn, opened, rx_id, default_dir):
    snap = dataclasses.replace(settings.load_snapshot(conn), export_dir=None)
    assert not default_dir.exists()

    done = publish.publish(conn, rx_id, snap, name_format=snap.name_format)

    assert (default_dir / done.file_name).is_file()


def test_missing_user_folder_is_not_created_and_is_rejected(conn, opened, rx_id, tmp_path):
    gone = tmp_path / "unplugged"
    snap = dataclasses.replace(settings.load_snapshot(conn), export_dir=gone)

    with pytest.raises(publish.PublishRejected):
        publish.publish(conn, rx_id, snap, name_format=snap.name_format)

    assert not gone.exists()


# ── 열기 ─────────────────────────────────────────────────────────────────────


def test_open_failure_keeps_file_and_logs_no_name(conn, snap, out_dir, rx_id, monkeypatch, caplog):
    def boom(path):
        raise OSError("연결 프로그램 없음")

    monkeypatch.setattr(opener, "open_path", boom)

    with caplog.at_level(logging.DEBUG):
        done = publish.publish(conn, rx_id, snap, name_format=snap.name_format)

    assert done.opened is False
    assert (out_dir / done.file_name).is_file()
    assert "홍길동" not in caplog.text and "0001" not in caplog.text
    assert done.file_name not in caplog.text and str(out_dir) not in caplog.text
    assert "OSError" in caplog.text


def test_open_export_folder_true_when_folder_exists(conn, snap, out_dir, opened):
    assert publish.open_export_folder(snap) is True
    assert opened == [out_dir]


def test_open_export_folder_false_when_folder_missing(conn, opened, tmp_path):
    snap = dataclasses.replace(settings.load_snapshot(conn), export_dir=tmp_path / "gone")

    assert publish.open_export_folder(snap) is False
    assert opened == []


def test_open_export_folder_false_when_open_fails(conn, snap, monkeypatch):
    def boom(path):
        raise OSError("x")

    monkeypatch.setattr(opener, "open_path", boom)

    assert publish.open_export_folder(snap) is False


def test_stem_prefixes_underscore_on_windows_reserved_name():
    assert stem("CON") == "_CON"


def test_stem_prefixes_underscore_on_reserved_name_before_first_dot_ignoring_case():
    assert stem("{이름}", name="com1.메모") == "_com1.메모"


@pytest.mark.parametrize("reserved", ["COM0", "lpt0", "CONIN$", "conout$.메모"])
def test_stem_prefixes_underscore_on_zero_ports_and_console_names(reserved):
    assert stem("{이름}", name=reserved) == "_" + reserved


def test_stem_does_not_prefix_name_that_only_starts_with_reserved_word():
    assert stem("CONSOLE") == "CONSOLE"


def test_stem_strips_trailing_dot_exposed_by_truncation():
    # Arrange: 100자 경계 바로 앞이 점이라 자른 뒤 끝이 점이 된다
    name = "a" * 99 + ".bc"

    # Act
    result = stem("{이름}", name=name)

    # Assert
    assert result == "a" * 99
