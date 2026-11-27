"""정보판 집계 — 3열 환자 카드 아래 목록 자리의 숫자와 자주 쓰는 약재·서식(ADR-005 결정 5).
많이 쓰는 약재(화면 제목, 처음에는 「자주 쓰는 약재」)는 처방 수가 아니라 그 약재의 저장된 그램(``prescription_item.gram``) 합으로 줄 세운다(2026-11-27 원장님).

그때그때 SQL로 센다. 미리 셈한 표·캐시가 없고 아무것도 쓰지 않는다. 지운 처방은 어디서도 세지 않는다.
환자 이름·차트번호를 내지 않는다 — 처방명·약재명만이다. 숫자는 천 단위 쉼표 문자열이다.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

HERB_LIMIT = 8
FORMULA_LIMIT = 5
#: "자주 쓰는"의 창 — 처방일이 오늘 − 365일 초과 오늘 이하(결정 5-3).
WINDOW_DAYS = 365


@dataclass(frozen=True)
class HerbUse:
    name: str
    count: str
    bar: int


@dataclass(frozen=True)
class FormulaUse:
    name: str
    badge: str | None
    count: str


@dataclass(frozen=True)
class Board:
    patients: str
    prescriptions: str
    user_formulas: str
    this_month: str
    herbs_caption: str
    herbs: list[HerbUse]
    formulas_caption: str
    formulas: list[FormulaUse]


def _comma(value: int) -> str:
    return f"{value:,}"


def _grams(value: float) -> str:
    """그램 합의 표시 — 1년 합이라 정수 그램으로 반올림하고 천 단위 쉼표. 숫자 칸(52px)에 ``12,345g``까지 들어간다."""
    return f"{round(value):,}g"


def _scalar(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> int:
    return int(conn.execute(sql, params).fetchone()[0])


def _badge(conn: sqlite3.Connection, name: str) -> str | None:
    """내 서식 > 기본 서식 > 없음. 확장 서식은 집계를 위해 부르지 않는다."""
    if conn.execute("SELECT 1 FROM user_formula WHERE formula_name = ?", (name,)).fetchone():
        return "내 서식"
    if conn.execute("SELECT 1 FROM formula_template WHERE formula_name = ?", (name,)).fetchone():
        return "기본 서식"
    return None


def board(conn: sqlite3.Connection, today: date) -> Board:
    live = "deleted_at IS NULL"
    month_start = today.replace(day=1)
    next_month = (month_start + timedelta(days=32)).replace(day=1)
    window = ((today - timedelta(days=WINDOW_DAYS)).isoformat(), today.isoformat())

    in_window = _scalar(
        conn, f"SELECT COUNT(*) FROM prescription WHERE {live} AND date > ? AND date <= ?", window
    )
    herb_rows = conn.execute(
        "SELECT i.herb_name AS name, SUM(i.gram) AS n "
        "FROM prescription_item i JOIN prescription p ON p.id = i.prescription_id "
        "WHERE p.deleted_at IS NULL AND p.date > ? AND p.date <= ? "
        "AND i.herb_name IS NOT NULL AND i.herb_name <> '' AND i.gram > 0 "
        "GROUP BY i.herb_name ORDER BY n DESC, i.herb_name LIMIT ?",
        (*window, HERB_LIMIT),
    ).fetchall()
    formula_rows = conn.execute(
        f"SELECT formula_name AS name, COUNT(*) AS n FROM prescription "
        f"WHERE {live} AND date > ? AND date <= ? AND formula_name IS NOT NULL AND formula_name <> '' "
        f"GROUP BY formula_name ORDER BY n DESC, formula_name LIMIT ?",
        (*window, FORMULA_LIMIT),
    ).fetchall()
    top = herb_rows[0]["n"] if herb_rows else 0
    return Board(
        patients=_comma(_scalar(conn, "SELECT COUNT(*) FROM patient")),
        prescriptions=_comma(_scalar(conn, f"SELECT COUNT(*) FROM prescription WHERE {live}")),
        user_formulas=_comma(_scalar(conn, "SELECT COUNT(*) FROM user_formula")),
        this_month=_comma(
            _scalar(
                conn,
                f"SELECT COUNT(*) FROM prescription WHERE {live} AND date >= ? AND date < ?",
                (month_start.isoformat(), next_month.isoformat()),
            )
        ),
        herbs_caption=f"최근 1년 · 처방 {_comma(in_window)}건 중",
        herbs=[
            HerbUse(name=row["name"], count=_grams(row["n"]), bar=round(row["n"] * 100 / top))
            for row in herb_rows
        ],
        formulas_caption="최근 1년",
        formulas=[
            FormulaUse(name=row["name"], badge=_badge(conn, row["name"]), count=f"{_comma(row['n'])}건")
            for row in formula_rows
        ],
    )
