// 편집 리듀서 — 서식 얹기(apply)의 메모 처리(ADR-004 11-6).
import { describe, expect, it } from "vitest";

import type { AppliedFormula, PrescriptionDraft } from "@/contracts/formula";

import { reducer, type EditorState } from "./draft";

const DRAFT: PrescriptionDraft = {
  pres_date: "2026.10.4",
  formula_name: "가짜탕",
  formula_source: "",
  medicine_kind_slot: null,
  chub_count: "20",
  dose_cc: "120",
  po_count: "3",
  don_to_gram: "3.75",
  items: [{ herb_name: "가짜약재", processing: "", don: "2" }],
  liquid_source: "auto",
  liquid_manual: ["", ""],
  caution_tags: [],
  reference_tags: [],
  reference: "",
  etc_caution: "",
  memo: "원래 메모",
  payment_amount: "",
  payment_date: "",
  payment_method: null,
};

const STATE: EditorState = {
  draft: DRAFT,
  revision: 1,
  baseRevision: 1,
  prescriptionId: null,
  patient: null,
  pending: null,
  recorded: null,
  deleted: false,
  importedOriginal: false,
  savedAt: null,
  changedAfterSave: false,
};

const FORMULA: AppliedFormula = {
  formula_name: "시험탕",
  formula_source: null,
  chub_count: null,
  dose_cc: null,
  po_count: null,
  don_to_gram: null,
  caution_tags: null,
  items: [{ herb_name: "시험약재", processing: "", don: "1" }],
};

describe("리듀서 apply", () => {
  it("memo를 받으면 메모 칸을 그 문자열로 바꾸고 처방명·약재도 얹는다", () => {
    const next = reducer(STATE, { type: "apply", formula: FORMULA, memo: "합친 메모" });

    expect(next.draft.memo).toBe("합친 메모");
    expect(next.draft.formula_name).toBe("시험탕");
    expect(next.draft.items).toEqual([{ herb_name: "시험약재", processing: "", don: "1" }]);
  });

  it("memo가 없으면 이전 메모를 그대로 둔다", () => {
    const next = reducer(STATE, { type: "apply", formula: FORMULA });

    expect(next.draft.memo).toBe("원래 메모");
    expect(next.draft.formula_name).toBe("시험탕");
  });

  it("빈 문자열 memo는 메모를 비운다(없음과 구분)", () => {
    const next = reducer(STATE, { type: "apply", formula: FORMULA, memo: "" });

    expect(next.draft.memo).toBe("");
  });
});
