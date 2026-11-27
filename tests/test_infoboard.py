"""정보판 집계 시험 — infoboard.board와 GET /api/prescription/info-board. ADR-005 결정 5.

날짜 경계는 DB에 처방을 직접 넣고 오늘을 바꿔 가며 본다. 가짜 값만 쓴다.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from yakdong_rx import app as app_module
from yakdong_rx import infoboard

TOKEN = "test-token-0123456789"
AUTH = {"x-yakdong-token": TOKEN, "sec-fetch-site": "same-origin"}
TODAY = date(2026, 11, 25)


def _patient(conn, n: int = 1) -> int:
    cur = conn.execute("INSERT INTO patient (chart_no, name) VALUES (?, ?)", (str(80000 + n), f"가짜환자{n}"))
    return cur.lastrowid


def _rx(conn, pid, day, name="가짜탕", herbs=("황기",), deleted=False, batch=None, gram=10) -> int:
    cur = conn.execute(
        "INSERT INTO prescription (patient_id, patient_no, patient_name, date, formula_name, deleted_at, import_batch)"
        " VALUES (?, '1', '가짜', ?, ?, ?, ?)",
        (pid, day, name, "2026-01-01T00:00:00" if deleted else None, batch),
    )
    for n, herb in enumerate(herbs, 1):
        conn.execute(
            "INSERT INTO prescription_item (prescription_id, item_no, herb_name, don, gram) VALUES (?, ?, ?, 1, ?)",
            (cur.lastrowid, n, herb, gram),
        )
    return cur.lastrowid


@pytest.fixture
def pid(conn) -> int:
    return _patient(conn)


# ── 숫자 네 칸 ──────────────────────────────────────────────────────────────────


def test_empty_database_gives_zeros_and_empty_lists(conn):
    board = infoboard.board(conn, TODAY)

    assert (board.patients, board.prescriptions, board.user_formulas, board.this_month) == ("0", "0", "0", "0")
    assert board.herbs == [] and board.formulas == []
    assert board.herbs_caption == "최근 1년 · 처방 0건 중"
    assert board.formulas_caption == "최근 1년"


def test_counts_include_patients_without_prescriptions_imported_rx_and_user_formulas_only(conn, pid):
    _patient(conn, 2)  # 처방이 없는 환자도 센다
    _rx(conn, pid, "2026-11-01")
    _rx(conn, pid, "2026-10-01", batch="b1")  # 가져온 처방도 센다
    conn.execute("INSERT INTO user_formula (formula_name) VALUES ('가짜내서식')")
    conn.execute("INSERT INTO formula_template (formula_name) VALUES ('가짜기본')")

    board = infoboard.board(conn, TODAY)

    assert board.patients == "2"
    assert board.prescriptions == "2"
    assert board.user_formulas == "1"  # 기본 서식은 세지 않는다
    assert board.this_month == "1"


def test_deleted_prescriptions_are_excluded_everywhere(conn, pid):
    _rx(conn, pid, "2026-11-10", name="가짜탕", herbs=("황기",))
    _rx(conn, pid, "2026-11-11", name="지운탕", herbs=("지운약",), deleted=True)

    board = infoboard.board(conn, TODAY)

    assert (board.prescriptions, board.this_month) == ("1", "1")
    assert [h.name for h in board.herbs] == ["황기"]
    assert [f.name for f in board.formulas] == ["가짜탕"]
    assert board.herbs_caption == "최근 1년 · 처방 1건 중"


def test_numbers_use_thousands_separator(conn, pid):
    conn.executemany(
        "INSERT INTO prescription (patient_id, patient_no, patient_name, date, formula_name)"
        " VALUES (?, '1', '가짜', '2026-11-02', '가짜탕')",
        [(pid,)] * 1234,
    )

    board = infoboard.board(conn, TODAY)

    assert board.prescriptions == "1,234" and board.this_month == "1,234"
    assert board.formulas[0].count == "1,234건"
    assert board.herbs_caption == "최근 1년 · 처방 1,234건 중"


# ── 달 경계 ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "today, inside, outside",
    [
        (date(2026, 2, 28), ["2026-02-01", "2026-02-28"], ["2026-01-31", "2026-03-01"]),
        (date(2026, 12, 31), ["2026-12-01", "2026-12-31"], ["2026-11-30", "2027-01-01"]),
        (date(2028, 2, 10), ["2028-02-29"], ["2028-03-01", "2028-01-31"]),  # 윤년
    ],
)
def test_this_month_counts_first_through_last_day_of_the_month_of_today(conn, pid, today, inside, outside):
    for day in inside + outside:
        _rx(conn, pid, day)

    assert infoboard.board(conn, today).this_month == str(len(inside))


# ── 1년 창 경계 ─────────────────────────────────────────────────────────────────


def test_year_window_drops_365_days_ago_and_keeps_the_next_day_and_today(conn, pid):
    _rx(conn, pid, "2025-11-25", name="빠진탕", herbs=("빠진약",))  # 오늘 − 365일
    _rx(conn, pid, "2025-11-26", name="든탕", herbs=("든약",))  # 오늘 − 364일
    _rx(conn, pid, "2026-11-25", name="오늘탕", herbs=("오늘약",))

    board = infoboard.board(conn, TODAY)

    assert sorted(f.name for f in board.formulas) == ["든탕", "오늘탕"]
    assert sorted(h.name for h in board.herbs) == ["든약", "오늘약"]
    assert board.herbs_caption == "최근 1년 · 처방 2건 중"
    assert board.prescriptions == "3"  # 총 처방 수는 창과 무관


# ── 많이 쓰는 약재 ──────────────────────────────────────────────────────────────


def test_herb_ranks_by_total_grams_not_prescription_count(conn, pid):
    for _ in range(3):
        _rx(conn, pid, "2026-11-01", herbs=("감초",), gram=4)  # 3건 · 12g
    _rx(conn, pid, "2026-11-02", herbs=("황기",), gram=30)  # 1건 · 30g

    herbs = [(h.name, h.count) for h in infoboard.board(conn, TODAY).herbs]

    assert herbs == [("황기", "30g"), ("감초", "12g")]


def test_same_herb_twice_in_one_prescription_adds_both_lines(conn, pid):
    _rx(conn, pid, "2026-11-01", herbs=("황기", "황기", "감초"), gram=7.5)

    herbs = {h.name: h.count for h in infoboard.board(conn, TODAY).herbs}

    assert herbs == {"황기": "15g", "감초": "8g"}  # 7.5 → 8 (짝수 쪽 반올림)


def test_herbs_sorted_by_grams_then_name_limited_to_eight_with_bars(conn, pid):
    for _ in range(3):
        _rx(conn, pid, "2026-11-01", herbs=("다약",))
    _rx(conn, pid, "2026-11-02", herbs=("나약", "가약", "라약", "마약", "바약", "사약", "아약", "자약", "차약"))

    herbs = infoboard.board(conn, TODAY).herbs

    assert [h.name for h in herbs] == ["다약", "가약", "나약", "라약", "마약", "바약", "사약", "아약"]
    assert [h.bar for h in herbs] == [100] + [33] * 7  # 1위가 100, 나머지는 반올림
    assert herbs[0].count == "30g"


def test_herb_gram_sum_rounds_to_whole_grams_with_thousands_separator(conn, pid):
    _rx(conn, pid, "2026-11-01", herbs=("황기",), gram=1234.6)
    _rx(conn, pid, "2026-11-02", herbs=("감초",), gram=2.4)

    herbs = {h.name: h.count for h in infoboard.board(conn, TODAY).herbs}

    assert herbs == {"황기": "1,235g", "감초": "2g"}


def test_herb_lines_without_grams_are_left_out(conn, pid):
    _rx(conn, pid, "2026-11-01", herbs=("가져온약",), gram=None, batch="b1")  # 가져온 처방은 그램이 빌 수 있다
    _rx(conn, pid, "2026-11-01", herbs=("영약",), gram=0)
    _rx(conn, pid, "2026-11-02", herbs=("황기",))

    assert [h.name for h in infoboard.board(conn, TODAY).herbs] == ["황기"]


def test_blank_herb_names_are_not_counted(conn, pid):
    _rx(conn, pid, "2026-11-01", herbs=("", "황기"))

    assert [h.name for h in infoboard.board(conn, TODAY).herbs] == ["황기"]


# ── 자주 쓰는 서식 ──────────────────────────────────────────────────────────────


def test_formulas_sorted_by_count_then_name_limited_to_five_and_blank_or_null_names_skipped(conn, pid):
    for name in ("마탕", "라탕", "다탕", "나탕", "가탕", "바탕"):
        _rx(conn, pid, "2026-11-01", name=name)
    _rx(conn, pid, "2026-11-02", name="마탕")
    _rx(conn, pid, "2026-11-03", name="")
    _rx(conn, pid, "2026-11-03", name=None)

    formulas = infoboard.board(conn, TODAY).formulas

    assert [(f.name, f.count) for f in formulas] == [
        ("마탕", "2건"), ("가탕", "1건"), ("나탕", "1건"), ("다탕", "1건"), ("라탕", "1건"),
    ]


def test_badge_priority_is_user_then_template_then_none(conn, pid):
    for name in ("겹친탕", "기본탕", "없는탕"):
        _rx(conn, pid, "2026-11-01", name=name)
    conn.execute("INSERT INTO user_formula (formula_name) VALUES ('겹친탕')")
    conn.execute("INSERT INTO formula_template (formula_name) VALUES ('겹친탕')")
    conn.execute("INSERT INTO formula_template (formula_name) VALUES ('기본탕')")

    badges = {f.name: f.badge for f in infoboard.board(conn, TODAY).formulas}

    assert badges == {"겹친탕": "내 서식", "기본탕": "기본 서식", "없는탕": None}


def test_board_writes_nothing(conn, pid):
    _rx(conn, pid, "2026-11-01")
    conn.commit()
    before = conn.total_changes

    infoboard.board(conn, TODAY)

    assert conn.total_changes == before


# ── HTTP ────────────────────────────────────────────────────────────────────────


@pytest.fixture
def client(tmp_path: Path, boot_settings):
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    boot_settings({"db_path": str(tmp_path / "rx.db"), "backup_dir": str(backup_dir)})
    application = app_module.create_app(frozen=False, web_dir=tmp_path / "no-build")
    application.state.api_token = TOKEN
    with TestClient(application, base_url="http://127.0.0.1") as test_client:
        yield test_client


def test_info_board_route_reports_saved_prescription_without_patient_identity(client):
    today = date.today()
    patient = client.post("/api/patients", json={"chart_no": "90210", "name": "홍길동"}, headers=AUTH).json()["id"]
    draft = {
        "pres_date": f"{today.year}.{today.month}.{today.day}",
        "formula_name": "가짜탕",
        "chub_count": "2",
        "dose_cc": "100",
        "po_count": "3",
        "don_to_gram": "4",
        "items": [{"herb_name": "황기", "processing": "", "don": "3"}],
        "liquid": {"liquid_source": "auto"},
    }
    saved = client.post("/api/prescription", json={"patient_id": patient, "draft": draft}, headers=AUTH)
    assert saved.status_code == 200, saved.text

    res = client.get("/api/prescription/info-board", headers=AUTH)

    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["patients"], body["prescriptions"], body["this_month"], body["user_formulas"]) == ("1", "1", "1", "0")
    assert body["herbs"] == [{"name": "황기", "count": "24g", "bar": 100}]  # 3돈 × 2첩 × 4g
    assert body["formulas"] == [{"name": "가짜탕", "badge": None, "count": "1건"}]
    assert "홍길동" not in res.text and "90210" not in res.text
