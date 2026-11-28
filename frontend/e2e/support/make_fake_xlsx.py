"""가져오기 E2E용 가짜 처방전 xlsx를 만든다 — 시험 표본 전용(앱의 발행 경로가 아니다).

내장 서식 사본에 가짜 값만 채운다. 사용법: python make_fake_xlsx.py <출력 폴더>
만드는 파일: 샘플.xlsx · 정상-1.xlsx · 정상-2.xlsx · 이름비움.xlsx
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import openpyxl

from yakdong_rx import config


def make(path: Path, chart, name, formula, herb) -> None:
    wb = openpyxl.load_workbook(config.BUNDLED_TEMPLATE_PATH)
    ws = wb.worksheets[0]
    ws["C1"] = chart
    ws["G1"] = datetime(2026, 1, 5)
    ws["B2"] = name
    ws["G3"] = formula
    ws["C5"] = herb
    ws["E5"] = 2
    ws["F5"] = 7.5
    ws["H28"] = 7.5
    ws["H34"] = 4
    wb.save(path)


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    make(out / "샘플.xlsx", 1, "홍길동", "가짜처방갑", "황기")
    make(out / "정상-1.xlsx", 2, "김가짜", "가짜처방을", "당귀")
    make(out / "정상-2.xlsx", 3, "이가짜", "가짜처방병", "인삼")
    make(out / "이름비움.xlsx", 4, None, "가짜처방정", "백출")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
