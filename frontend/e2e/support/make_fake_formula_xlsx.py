"""서식 가져오기 E2E용 가짜 처방전 xlsx를 앱 발행 함수로 만든다 — 시험 표본 전용(007-N5).

발행 함수(`export.export_prescription`)로 만들어 복용주의 도형 강조가 실물과 같은 모양으로 남는다. 가짜 값만 쓴다.
사용법: python make_fake_formula_xlsx.py <출력 폴더>
만드는 파일: 샘플.xlsx · 환자.xlsx · 서식/가짜서식탕.xlsx(환자 칸 채움 · 같은 이름 덮어쓰기용) · 서식/새가짜서식탕.xlsx
"""
from __future__ import annotations

import sys
from pathlib import Path

from yakdong_rx import config, export


def row(**overrides) -> dict:
    base = {
        "patient_no": "0001", "patient_name": "홍길동", "date": "2026-01-05", "formula_name": "가짜탕",
        "formula_source": "가상출전", "reference": "", "etc_caution": "", "memo": "", "chub_count": 10,
        "dose_cc": 120, "po_count": 20, "don_to_gram": 4.0, "total_herb_g": 120.0, "total_liquid_cc": 1500,
        "total_liquid2_cc": 2000, "payment_amount": None, "payment_text": None, "payment_date": None,
        "payment_method": None, "caution_tags": "", "reference_tags": "",
    }
    base.update(overrides)
    return base


def make(target: Path, herb: str, **overrides) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.unlink(missing_ok=True)
    export.export_prescription(
        row(**overrides), [{"herb_name": herb, "processing": "", "don": 2.0, "gram": 8.0}],
        template=config.BUNDLED_TEMPLATE_PATH, target=target,
        payment_print=False, mono_print=False, liquid2_enabled=True,
    )


def main(out: Path) -> None:
    make(out / "샘플.xlsx", "황기", formula_name="가짜처방갑")
    # 환자 처방은 실제로 환자가 등록된다 — 다른 E2E의 홍길동과 겹치지 않게 다른 가짜 이름을 쓴다.
    make(out / "환자.xlsx", "당귀", formula_name="가짜처방을", patient_no="0009", patient_name="박가짜")
    make(out / "서식" / "가짜서식탕.xlsx", "생강", formula_name="가짜서식탕", caution_tags="alcohol")
    make(
        out / "서식" / "새가짜서식탕.xlsx", "대추", formula_name="새가짜서식탕",
        patient_no=None, patient_name=None, date=None,
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
