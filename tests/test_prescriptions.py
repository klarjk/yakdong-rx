"""`prescriptions.py` — 미리보기·저장·열기·지우기·되살리기. 가짜 값만 쓴다."""
from __future__ import annotations

import dataclasses
import re
from datetime import date
from pathlib import Path

import pytest

from yakdong_rx import numfmt, patients, prescriptions, rules, settings, sheetmap
from yakdong_rx.prescriptions import Draft, DraftItem

TODAY = date(2026, 10, 4)


def make_draft(**overrides) -> Draft:
    """저장 가능한 최소 편집 상태. 필요한 칸만 덮어쓴다."""
    base = dict(
        pres_date="2026.10.1",
        formula_name="",
        formula_source="",
        medicine_kind_slot=None,
        chub_count="2",
        dose_cc="100",
        po_count="3",
        don_to_gram="4",
        items=(DraftItem("황기", "", "3.75"), DraftItem("감초", "", "1")),
        liquid_source="auto",
        liquid_manual=None,
        caution_tags=(),
        reference_tags=(),
        reference="",
        etc_caution="",
        memo="",
        payment_amount="",
        payment_date="",
        payment_method=None,
    )
    base.update(overrides)
    return Draft(**base)


@pytest.fixture
def patient(conn):
    return patients.register(conn, "4821", "홍길동")


def save(conn, draft, patient_id, *, prescription_id=None, confirm=False, now="2026-10-04T09:00:00"):
    return prescriptions.save(
        conn,
        draft,
        patient_id=patient_id,
        prescription_id=prescription_id,
        settings=settings.load_snapshot(conn),
        kinds=settings.medicine_kinds(conn),
        confirm_warnings=confirm,
        today=TODAY,
        now=now,
    )


def blocked_reasons(conn, draft, patient_id) -> list[str]:
    with pytest.raises(prescriptions.SaveBlocked) as info:
        save(conn, draft, patient_id)
    return info.value.blocking


def count(conn, table) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


# ── 1. 저장값은 서버가 다시 계산한 값 ────────────────────────────────────────────


def test_saved_values_are_the_servers_recomputation(conn, patient):
    draft = make_draft()
    form = {
        "chub_count": "2", "dose_cc": "100", "po_count": "3", "don_to_gram": "4",
        "don_1": "3.75", "don_2": "1",
    }
    expected = rules.compute(form, settings.load_snapshot(conn))

    outcome = save(conn, draft, patient.id)

    row = conn.execute("SELECT * FROM prescription WHERE id = ?", (outcome.prescription_id,)).fetchone()
    grams = [r["gram"] for r in conn.execute(
        "SELECT gram FROM prescription_item WHERE prescription_id = ? ORDER BY item_no",
        (outcome.prescription_id,),
    )]
    assert grams == [30.0, 8.0] == expected.raw_grams[:2]
    assert row["total_herb_g"] == expected.raw_total_herb_g == 38.0
    assert row["total_liquid_cc"] == expected.raw_total_liquid_cc_1
    assert row["total_liquid2_cc"] == expected.raw_total_liquid_cc_2
    assert row["total_liquid_cc"] == pytest.approx(38 * 1.35 + 100 * 3 + 800)
    assert row["total_liquid_source"] == "auto"


def test_draft_has_no_gram_or_total_field_even_after_load(conn, patient):
    outcome = save(conn, make_draft(), patient.id)
    loaded = prescriptions.load(conn, outcome.prescription_id)

    names = {f.name for f in dataclasses.fields(Draft)} | {f.name for f in dataclasses.fields(DraftItem)}

    assert not [n for n in names if "gram" in n.replace("don_to_gram", "") or "total" in n]
    assert loaded is not None
    assert {f.name for f in dataclasses.fields(loaded.draft)} == {f.name for f in dataclasses.fields(Draft)}


# ── 2. 직접 입력 ─────────────────────────────────────────────────────────────


def test_manual_liquid_is_stored_as_typed_with_manual_source(conn, patient):
    draft = make_draft(liquid_source="manual", liquid_manual=("1500", "2000"))

    outcome = save(conn, draft, patient.id)

    row = conn.execute("SELECT * FROM prescription WHERE id = ?", (outcome.prescription_id,)).fetchone()
    assert (row["total_liquid_cc"], row["total_liquid2_cc"]) == (1500.0, 2000.0)
    assert row["total_liquid_source"] == "manual"
    loaded = prescriptions.load(conn, outcome.prescription_id)
    assert loaded.draft.liquid_source == "manual"
    assert loaded.draft.liquid_manual == ("1500", "2000")


def test_manual_liquid_at_the_upper_limit_is_accepted(conn, patient):
    limit = str(prescriptions.MAX_MANUAL_LIQUID_CC)

    outcome = save(conn, make_draft(liquid_source="manual", liquid_manual=(limit, "0")), patient.id)

    row = conn.execute(
        "SELECT total_liquid_cc FROM prescription WHERE id = ?", (outcome.prescription_id,)
    ).fetchone()
    assert row["total_liquid_cc"] == prescriptions.MAX_MANUAL_LIQUID_CC


@pytest.mark.parametrize(
    ("manual", "expected"),
    [
        (("", "2000"), "총물량 첫째 줄이 비어 있습니다."),
        (("abc", "2000"), "총물량 첫째 줄을 숫자로 읽을 수 없습니다."),
        (("-1", "2000"), "총물량 첫째 줄이 음수입니다."),
        ((str(prescriptions.MAX_MANUAL_LIQUID_CC + 1), "2000"), "너무 큽니다"),
        (("1500", "abc"), "총물량 둘째 줄을 숫자로 읽을 수 없습니다."),
        (("1500", ""), "총물량 둘째 줄이 비어 있습니다."),
        (None, "총물량 첫째 줄이 비어 있습니다."),
    ],
)
def test_manual_liquid_blocks_blank_nonnumeric_negative_or_oversized_values(
    conn, patient, manual, expected
):
    draft = make_draft(liquid_source="manual", liquid_manual=manual)

    reasons = blocked_reasons(conn, draft, patient.id)

    assert any(expected in reason for reason in reasons), reasons
    assert count(conn, "prescription") == 0


def test_blank_second_line_is_saved_as_null_when_second_formula_is_disabled(conn, patient):
    conn.execute("UPDATE app_setting SET liquid2_enabled = 0 WHERE id = 1")
    conn.commit()

    outcome = save(conn, make_draft(liquid_source="manual", liquid_manual=("1500", "")), patient.id)

    row = conn.execute("SELECT * FROM prescription WHERE id = ?", (outcome.prescription_id,)).fetchone()
    assert row["total_liquid_cc"] == 1500.0
    assert row["total_liquid2_cc"] is None


@pytest.mark.parametrize("second", ["2000", "abc", "-1", str(prescriptions.MAX_MANUAL_LIQUID_CC + 1)])
def test_second_line_is_ignored_when_second_formula_is_disabled(conn, patient, second):
    # 화면은 둘째 줄을 숨기지만 편집 상태에 남은 값이 올 수 있다 — 고칠 칸 없이 저장이 막히거나,
    # 끈 설정과 달리 종이에 찍히면 안 된다(원장님 결정 2026-10-05).
    conn.execute("UPDATE app_setting SET liquid2_enabled = 0 WHERE id = 1")
    conn.commit()

    outcome = save(conn, make_draft(liquid_source="manual", liquid_manual=("1500", second)), patient.id)

    row = conn.execute("SELECT * FROM prescription WHERE id = ?", (outcome.prescription_id,)).fetchone()
    assert row["total_liquid_cc"] == 1500.0
    assert row["total_liquid2_cc"] is None
    assert prescriptions.load(conn, outcome.prescription_id).draft.liquid_manual == ("1500", "")


# ── 3. 환산 1돈 ──────────────────────────────────────────────────────────────


def test_blank_and_zero_don_to_gram_fail_with_different_sentences_and_save_nothing(conn, patient):
    blank = blocked_reasons(conn, make_draft(don_to_gram=""), patient.id)
    zero = blocked_reasons(conn, make_draft(don_to_gram="0"), patient.id)

    assert "환산 1돈이 비어 있습니다." in blank
    assert "환산 1돈은 0보다 커야 합니다." in zero
    assert "환산 1돈이 비어 있습니다." not in zero
    assert "환산 1돈은 0보다 커야 합니다." not in blank
    assert count(conn, "prescription") == 0


def test_row_with_only_processing_is_blocked_instead_of_silently_dropped(conn, patient):
    draft = make_draft(
        items=(
            DraftItem(herb_name="황기", processing="", don="3"),
            DraftItem(herb_name="", processing="초", don=""),
        )
    )

    reasons = blocked_reasons(conn, draft, patient.id)

    assert "2번 줄에 약재 이름이 없습니다." in reasons
    assert count(conn, "prescription") == 0


def test_blank_don_to_gram_is_not_silently_replaced_by_the_setting_value(conn, patient):
    assert settings.load_snapshot(conn).don_to_gram == 4.0

    with pytest.raises(prescriptions.SaveBlocked):
        save(conn, make_draft(don_to_gram=""), patient.id)

    assert count(conn, "prescription") == 0
    assert count(conn, "prescription_item") == 0


# ── 4. 경고 확인 왕복 ────────────────────────────────────────────────────────


def duplicate_herbs_draft() -> Draft:
    return make_draft(items=(DraftItem("황기", "", "3"), DraftItem("황기", "", "3")))


def test_duplicate_herb_needs_confirmation_and_saves_nothing_until_confirmed(conn, patient):
    with pytest.raises(prescriptions.NeedsConfirm) as info:
        save(conn, duplicate_herbs_draft(), patient.id)

    assert any("같은 약재" in w for w in info.value.warnings)
    assert count(conn, "prescription") == 0

    outcome = save(conn, duplicate_herbs_draft(), patient.id, confirm=True)

    assert outcome.created is True
    assert count(conn, "prescription") == 1
    assert count(conn, "prescription_item") == 2


def test_blocking_reason_wins_over_confirmation_and_carries_warnings(conn, patient):
    draft = make_draft(
        pres_date="",
        items=(DraftItem("황기", "", "3"), DraftItem("황기", "", "3")),
    )

    with pytest.raises(prescriptions.SaveBlocked) as info:
        save(conn, draft, patient.id, confirm=True)

    assert "처방일이 비어 있습니다." in info.value.blocking
    assert any("같은 약재" in w for w in info.value.warnings)
    assert count(conn, "prescription") == 0


# ── 5. 재저장 ────────────────────────────────────────────────────────────────


def test_resave_bumps_revision_keeps_snapshot_and_replaces_items(conn, patient):
    first = save(conn, make_draft(), patient.id)

    second = save(
        conn,
        make_draft(items=(DraftItem("당귀", "주초", "5"),)),
        patient.id,
        prescription_id=first.prescription_id,
        now="2026-10-04T10:00:00",
    )

    assert second.prescription_id == first.prescription_id
    assert second.revision == 2 and second.created is False
    assert count(conn, "prescription") == 1
    history = conn.execute("SELECT * FROM prescription_history").fetchall()
    assert len(history) == 1
    assert history[0]["revision"] == 1
    assert history[0]["prescription_id"] == first.prescription_id
    assert "황기" in history[0]["snapshot_json"] and "감초" in history[0]["snapshot_json"]
    items = conn.execute(
        "SELECT herb_name, processing, item_no FROM prescription_item WHERE prescription_id = ?",
        (first.prescription_id,),
    ).fetchall()
    assert [(i["herb_name"], i["processing"], i["item_no"]) for i in items] == [("당귀", "주초", 1)]
    row = conn.execute("SELECT revision FROM prescription").fetchone()
    assert row["revision"] == 2


def test_resave_with_a_different_patient_is_rejected_and_original_stays(conn, patient):
    other = patients.register(conn, "0002", "김철수")
    first = save(conn, make_draft(), patient.id)

    with pytest.raises(prescriptions.Rejected):
        save(
            conn,
            make_draft(items=(DraftItem("당귀", "", "5"),)),
            other.id,
            prescription_id=first.prescription_id,
        )

    row = conn.execute("SELECT * FROM prescription").fetchone()
    assert row["patient_id"] == patient.id
    assert row["revision"] == 1
    assert count(conn, "prescription_history") == 0
    names = [r["herb_name"] for r in conn.execute("SELECT herb_name FROM prescription_item ORDER BY item_no")]
    assert names == ["황기", "감초"]


def test_resave_of_a_deleted_prescription_is_rejected(conn, patient):
    first = save(conn, make_draft(), patient.id)
    prescriptions.delete(conn, first.prescription_id, patient_id=patient.id)

    with pytest.raises(prescriptions.Rejected):
        save(conn, make_draft(), patient.id, prescription_id=first.prescription_id)

    assert conn.execute("SELECT revision FROM prescription").fetchone()["revision"] == 1
    assert count(conn, "prescription_history") == 0


def test_save_with_unknown_patient_or_unknown_prescription_is_rejected(conn, patient):
    with pytest.raises(prescriptions.Rejected):
        save(conn, make_draft(), 999)
    with pytest.raises(prescriptions.Rejected):
        save(conn, make_draft(), patient.id, prescription_id=999)

    assert count(conn, "prescription") == 0


# ── 6. 이름·차트번호는 마스터에서 복사 ───────────────────────────────────────


def test_name_and_chart_no_are_copied_from_master_and_rename_is_flagged_on_load(conn, patient):
    outcome = save(conn, make_draft(), patient.id)
    before = prescriptions.load(conn, outcome.prescription_id)
    assert before.name_changed is False

    conn.execute("UPDATE patient SET name = '김철수' WHERE id = ?", (patient.id,))
    conn.commit()
    after = prescriptions.load(conn, outcome.prescription_id)

    assert after.patient_name == "홍길동"
    assert after.patient_no == "4821"
    assert after.patient.name == "김철수"
    assert after.name_changed is True


# ── 7. 차트번호 앞의 0 ───────────────────────────────────────────────────────


def test_chart_no_without_leading_zero_is_the_stored_form_through_register_lookup_save_and_load(conn):
    registered = patients.register(conn, "0123", "홍길동")
    found = patients.lookup_by_chart_no(conn, "0123").patient
    assert found == registered

    outcome = save(conn, make_draft(), found.id)
    loaded = prescriptions.load(conn, outcome.prescription_id)

    assert loaded.patient_no == "123"
    assert loaded.patient.chart_no == "123"
    stored = conn.execute("SELECT patient_no, typeof(patient_no) AS t FROM prescription").fetchone()
    assert (stored["patient_no"], stored["t"]) == ("123", "text")


# ── 9. 지우기·되살리기 ───────────────────────────────────────────────────────


def ledger(conn) -> list[str]:
    return [r["action"] for r in conn.execute("SELECT action FROM prescription_deletion ORDER BY id")]


def test_delete_only_stamps_tombstone_and_keeps_rows(conn, patient):
    saved = save(conn, make_draft(), patient.id)

    prescriptions.delete(conn, saved.prescription_id, patient_id=patient.id, now="2026-10-04T11:00:00")

    row = conn.execute("SELECT deleted_at, revision FROM prescription").fetchone()
    assert row["deleted_at"] == "2026-10-04T11:00:00"
    assert row["revision"] == 1
    assert count(conn, "prescription") == 1
    assert count(conn, "prescription_item") == 2
    assert ledger(conn) == ["delete"]
    assert prescriptions.load(conn, saved.prescription_id).deleted is True


def test_delete_twice_does_not_stack_ledger_rows_or_move_the_stamp(conn, patient):
    saved = save(conn, make_draft(), patient.id)

    prescriptions.delete(conn, saved.prescription_id, patient_id=patient.id, now="2026-10-04T11:00:00")
    prescriptions.delete(conn, saved.prescription_id, patient_id=patient.id, now="2026-10-04T12:00:00")

    assert ledger(conn) == ["delete"]
    assert conn.execute("SELECT deleted_at FROM prescription").fetchone()[0] == "2026-10-04T11:00:00"


def test_restore_clears_tombstone_and_is_idempotent(conn, patient):
    saved = save(conn, make_draft(), patient.id)
    prescriptions.delete(conn, saved.prescription_id, patient_id=patient.id)

    prescriptions.restore(conn, saved.prescription_id)
    prescriptions.restore(conn, saved.prescription_id)

    assert conn.execute("SELECT deleted_at FROM prescription").fetchone()[0] is None
    assert ledger(conn) == ["delete", "restore"]
    assert count(conn, "prescription_item") == 2


def test_restore_on_a_live_prescription_writes_no_ledger_row(conn, patient):
    saved = save(conn, make_draft(), patient.id)

    prescriptions.restore(conn, saved.prescription_id)

    assert ledger(conn) == []


def test_delete_with_another_patients_id_is_rejected_and_changes_nothing(conn, patient):
    other = patients.register(conn, "0002", "김철수")
    saved = save(conn, make_draft(), patient.id)

    with pytest.raises(prescriptions.Rejected):
        prescriptions.delete(conn, saved.prescription_id, patient_id=other.id)

    assert conn.execute("SELECT deleted_at FROM prescription").fetchone()[0] is None
    assert ledger(conn) == []


def test_delete_and_restore_of_unknown_prescription_are_rejected(conn):
    with pytest.raises(prescriptions.Rejected):
        prescriptions.delete(conn, 999, patient_id=1)
    with pytest.raises(prescriptions.Rejected):
        prescriptions.restore(conn, 999)


def test_deleted_entries_lists_newest_first_with_total(conn, patient):
    first = save(conn, make_draft(), patient.id)
    second = save(conn, make_draft(), patient.id)
    prescriptions.delete(conn, first.prescription_id, patient_id=patient.id, now="2026-10-04T11:00:00")
    prescriptions.delete(conn, second.prescription_id, patient_id=patient.id, now="2026-10-04T12:00:00")

    entries, total = prescriptions.deleted_entries(conn)

    assert total == 2
    assert [e.id for e in entries] == [second.prescription_id, first.prescription_id]
    assert entries[0].patient_no == "4821" and entries[0].patient_name == "홍길동"


def test_patient_entries_lists_latest_date_first_with_display_date_and_total(conn, patient):
    early = save(conn, make_draft(pres_date="2026.1.3", formula_name="갑"), patient.id)
    late = save(conn, make_draft(pres_date="2026.1.5", formula_name="을"), patient.id)

    entries, total = prescriptions.patient_entries(conn, patient.id)

    assert total == 2
    assert [e.id for e in entries] == [late.prescription_id, early.prescription_id]
    assert [e.date for e in entries] == ["2026.1.5", "2026.1.3"]
    assert [e.formula_name for e in entries] == ["을", "갑"]


def test_patient_entries_same_date_orders_by_id_descending(conn, patient):
    first = save(conn, make_draft(pres_date="2026.1.5"), patient.id)
    second = save(conn, make_draft(pres_date="2026.1.5"), patient.id)

    entries, _ = prescriptions.patient_entries(conn, patient.id)

    assert [e.id for e in entries] == [second.prescription_id, first.prescription_id]


def test_patient_entries_excludes_deleted_and_other_patients(conn, patient):
    other = patients.register(conn, "0002", "김철수")
    kept = save(conn, make_draft(), patient.id)
    gone = save(conn, make_draft(), patient.id)
    save(conn, make_draft(), other.id)
    prescriptions.delete(conn, gone.prescription_id, patient_id=patient.id, now="2026-10-04T11:00:00")

    entries, total = prescriptions.patient_entries(conn, patient.id)

    assert total == 1
    assert [e.id for e in entries] == [kept.prescription_id]


def test_patient_entries_truncates_to_limit_but_total_counts_all(conn, patient):
    ids = [save(conn, make_draft(), patient.id).prescription_id for _ in range(3)]

    entries, total = prescriptions.patient_entries(conn, patient.id, limit=2)

    assert total == 3
    assert [e.id for e in entries] == [ids[2], ids[1]]


def test_source_has_no_physical_delete_of_prescription_or_patient_rows():
    source_dir = Path(prescriptions.__file__).parent
    # `prescription_item` 교체용 DELETE는 허용 — 뒤에 `_`가 이어지는 이름은 걸리지 않는다.
    pattern = re.compile(r"DELETE\s+FROM\s+(prescription|patient)(?![A-Za-z0-9_])", re.IGNORECASE)

    files = sorted(source_dir.glob("*.py"))
    offenders = [p.name for p in files if pattern.search(p.read_text(encoding="utf-8"))]

    assert len(files) > 5, "소스 폴더를 못 찾으면 이 시험이 비어 통과한다"
    assert offenders == []


# ── 10. 폼 복귀 무반올림 · 미리보기 ──────────────────────────────────────────


def test_form_return_strings_are_not_rounded(conn, patient):
    draft = make_draft(don_to_gram="3.75", items=(DraftItem("황기", "", "3.75"),))

    outcome = save(conn, draft, patient.id)
    loaded = prescriptions.load(conn, outcome.prescription_id)

    assert loaded.draft.don_to_gram == "3.75"  # 3.8이 아니다
    assert loaded.draft.items[0].don == "3.75"


def test_preview_liquid_exact_is_format_exact_string_of_unrounded_value(conn):
    snap = settings.load_snapshot(conn)
    draft = make_draft(don_to_gram="3.75", items=(DraftItem("황기", "", "3.75"),), chub_count="1",
                       dose_cc="0", po_count="0")

    result = prescriptions.preview(draft, snap)

    herb = 3.75 * 1 * 3.75
    expected = numfmt.format_exact(herb * snap.liquid1_coef + snap.liquid1_const)
    assert result.liquid_exact is not None
    assert result.liquid_exact[0] == expected
    assert isinstance(result.liquid_exact[1], str)
    assert result.total_herb_g == numfmt.format_display(herb)


def test_preview_liquid_exact_is_none_when_a_don_cell_is_not_a_number(conn):
    draft = make_draft(items=(DraftItem("황기", "", "abc"), DraftItem("감초", "", "1")))

    result = prescriptions.preview(draft, settings.load_snapshot(conn))

    assert result.liquid_exact is None
    assert any("숫자로 읽을 수 없습니다" in w for w in result.warnings)


def test_preview_does_not_write_anything(conn, patient):
    prescriptions.preview(make_draft(), settings.load_snapshot(conn))

    assert count(conn, "prescription") == 0


# ── 11. 약재 줄 ──────────────────────────────────────────────────────────────


def test_more_than_thirty_items_is_blocked(conn, patient):
    over = sheetmap.ITEM_ROW_COUNT + 1
    items = tuple(DraftItem(f"약재{i}", "", "1") for i in range(over))

    reasons = blocked_reasons(conn, make_draft(items=items), patient.id)

    assert any(f"{sheetmap.ITEM_ROW_COUNT}줄까지" in r for r in reasons)
    assert count(conn, "prescription") == 0


def test_exactly_thirty_items_is_saved(conn, patient):
    items = tuple(DraftItem(f"약재{i}", "", "1") for i in range(sheetmap.ITEM_ROW_COUNT))

    outcome = save(conn, make_draft(items=items), patient.id)

    n = conn.execute(
        "SELECT COUNT(*) FROM prescription_item WHERE prescription_id = ?", (outcome.prescription_id,)
    ).fetchone()[0]
    assert n == sheetmap.ITEM_ROW_COUNT


def test_don_on_a_row_without_herb_name_is_blocked(conn, patient):
    items = (DraftItem("황기", "", "3"), DraftItem("", "", "2"))

    reasons = blocked_reasons(conn, make_draft(items=items), patient.id)

    assert "2번 줄에 약재 이름이 없습니다." in reasons
    assert count(conn, "prescription") == 0


# ── 12. 태그 ─────────────────────────────────────────────────────────────────


def test_tags_drop_unknown_keys_and_follow_sheetmap_order(conn, patient):
    draft = make_draft(
        caution_tags=("coffee", "bogus", "alcohol"),
        reference_tags=("call", "emergency", "x"),
    )

    outcome = save(conn, draft, patient.id)

    row = conn.execute("SELECT caution_tags, reference_tags FROM prescription").fetchone()
    assert row["caution_tags"] == "alcohol,coffee"
    assert row["reference_tags"] == "emergency,call"
    loaded = prescriptions.load(conn, outcome.prescription_id)
    assert loaded.draft.caution_tags == ("alcohol", "coffee")
    assert loaded.draft.reference_tags == ("emergency", "call")


# ── 13. 결제 ─────────────────────────────────────────────────────────────────


def test_numeric_payment_is_stored_as_amount_and_returns_with_commas(conn, patient):
    outcome = save(conn, make_draft(payment_amount="200,000"), patient.id)

    row = conn.execute("SELECT payment_amount, payment_text FROM prescription").fetchone()
    assert row["payment_amount"] == 200000
    assert row["payment_text"] is None
    assert prescriptions.load(conn, outcome.prescription_id).draft.payment_amount == "200,000"


def test_text_payment_is_stored_as_text_only(conn, patient):
    outcome = save(conn, make_draft(payment_amount="자보"), patient.id)

    row = conn.execute("SELECT payment_amount, payment_text FROM prescription").fetchone()
    assert row["payment_amount"] is None
    assert row["payment_text"] == "자보"
    assert prescriptions.load(conn, outcome.prescription_id).draft.payment_amount == "자보"


def test_payment_date_is_stored_iso_and_unreadable_one_is_blocked(conn, patient):
    outcome = save(conn, make_draft(payment_date="2026-10-02"), patient.id)

    assert conn.execute("SELECT payment_date FROM prescription").fetchone()[0] == "2026-10-02"
    assert prescriptions.load(conn, outcome.prescription_id).draft.payment_date == "2026-10-02"

    reasons = blocked_reasons(conn, make_draft(payment_date="10월 2일"), patient.id)
    assert any("결제일" in r for r in reasons)
    assert count(conn, "prescription") == 1
