// 편집 리듀서 — 서식 얹기(apply)의 메모 처리(ADR-004 11-6)와 지면 편집·정리(tidy)·미발행 표시.
import { describe, expect, it } from "vitest";

import type { AppliedFormula, PrescriptionDraft } from "@/contracts/formula";

import { isDirty, reducer, type DraftOut, type EditorState, type PrescriptionOut } from "./draft";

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
  unexported: false,
};

describe("리듀서 patient", () => {
  const PATIENT = { id: 1, chart_no: "0001", name: "홍길동" };

  it("손대지 않은 새 처방에서 환자만 정한 것은 편집으로 세지 않는다", () => {
    const next = reducer(STATE, { type: "patient", patient: PATIENT });

    expect(next.patient).toEqual(PATIENT);
    expect(isDirty(next)).toBe(false);
    expect(next.revision).toBe(STATE.revision + 1); // 기다리던 옛 응답은 여전히 버려진다
  });

  it("이미 친 내용이 있으면 환자를 정해도 저장 안 한 편집으로 남는다", () => {
    const typed = reducer(STATE, { type: "field", field: "memo", value: "고침" });

    const next = reducer(typed, { type: "patient", patient: PATIENT });

    expect(isDirty(next)).toBe(true);
  });
});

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

describe("리듀서 item", () => {
  it("아직 없는 줄에 치면 그 앞을 빈 줄로 채워 구멍 없는 배열이 된다", () => {
    const next = reducer(STATE, { type: "item", index: 4, field: "herb_name", value: "새약재" });

    expect(next.draft.items).toHaveLength(5);
    expect(next.draft.items[0]).toEqual({ herb_name: "가짜약재", processing: "", don: "2" });
    expect(next.draft.items.slice(1, 4)).toEqual(Array(3).fill({ herb_name: "", processing: "", don: "" }));
    expect(next.draft.items[4]).toEqual({ herb_name: "새약재", processing: "", don: "" });
    expect(next.draft.items.every((each) => each !== undefined)).toBe(true);
  });
});

describe("리듀서 kind", () => {
  it("고르지 않음(null)은 약종만 비우고 첩수·용량·포수는 그대로다", () => {
    const picked = { ...STATE, draft: { ...DRAFT, medicine_kind_slot: 2 } };

    const next = reducer(picked, { type: "kind", kind: null });

    expect(next.draft.medicine_kind_slot).toBeNull();
    expect(next.draft.chub_count).toBe("20");
    expect(next.draft.dose_cc).toBe("120");
    expect(next.draft.po_count).toBe("3");
  });
});

describe("리듀서 tidy", () => {
  const typed = { ...STATE, draft: { ...DRAFT, pres_date: "260820" }, revision: 4, baseRevision: 4 };

  it("칸 글자가 요청 때와 같으면 값만 바꾸고 판 번호를 올리지 않는다", () => {
    const next = reducer(typed, { type: "tidy", field: "pres_date", from: "260820", value: "2026.8.20" });

    expect(next.draft.pres_date).toBe("2026.8.20");
    expect(next.revision).toBe(4);
    expect(isDirty(next)).toBe(false);
  });

  it("편집이 있던 상태에서도 정리 교체가 dirty 판정을 바꾸지 않는다", () => {
    const dirty = { ...typed, revision: 5 };

    const next = reducer(dirty, { type: "tidy", field: "pres_date", from: "260820", value: "2026.8.20" });

    expect(isDirty(next)).toBe(true);
    expect(next.revision).toBe(5);
  });

  it("그 사이 칸을 다시 고쳤으면 아무것도 바꾸지 않는다", () => {
    const edited = { ...typed, draft: { ...typed.draft, pres_date: "260821" }, revision: 5 };

    const next = reducer(edited, { type: "tidy", field: "pres_date", from: "260820", value: "2026.8.20" });

    expect(next).toBe(edited);
  });

  it("금액 칸에도 같은 규칙이 적용된다", () => {
    const amount = { ...STATE, draft: { ...DRAFT, payment_amount: "550000" } };

    const next = reducer(amount, { type: "tidy", field: "payment_amount", from: "550000", value: "550,000" });

    expect(next.draft.payment_amount).toBe("550,000");
    expect(next.revision).toBe(STATE.revision);
  });
});

const SERVER_DRAFT: DraftOut = {
  pres_date: "2026.10.4",
  formula_name: "가짜탕",
  formula_source: "",
  medicine_kind_slot: null,
  chub_count: "20",
  dose_cc: "120",
  po_count: "3",
  don_to_gram: "3.75",
  items: [],
  liquid_source: "auto",
  total_liquid_cc: "",
  total_liquid2_cc: "",
  caution_tags: [],
  reference_tags: [],
  reference: "",
  etc_caution: "",
  memo: "",
  payment_amount: "",
  payment_date: "",
  payment_method: null,
};

function stored(unexported: boolean): PrescriptionOut {
  return {
    id: 9,
    revision: 1,
    deleted: false,
    patient: { id: 1, chart_no: "0001", name: "홍길동" },
    patient_no: "0001",
    patient_name: "홍길동",
    name_changed: false,
    draft: SERVER_DRAFT,
    imported_original: false,
    unexported,
  };
}

describe("리듀서 미발행 표시", () => {
  it("exported는 서버가 준 값을 그대로 싣는다", () => {
    const shown = reducer({ ...STATE, unexported: true }, { type: "exported", unexported: false });
    const back = reducer(shown, { type: "exported", unexported: true });

    expect(shown.unexported).toBe(false);
    expect(back.unexported).toBe(true);
  });

  it("saved는 저장 응답의 unexported를 싣는다", () => {
    const next = reducer(STATE, { type: "saved", prescription: stored(true), savedAt: "10:30", atRevision: STATE.revision });

    expect(next.unexported).toBe(true);
    expect(next.prescriptionId).toBe(9);
  });

  it("저장 요청 뒤에 더 쳤어도 unexported는 응답 값을 싣고 글자는 덮지 않는다", () => {
    const moved = { ...STATE, revision: STATE.revision + 1 };

    const next = reducer(moved, { type: "saved", prescription: stored(true), savedAt: "10:30", atRevision: STATE.revision });

    expect(next.unexported).toBe(true);
    expect(next.draft).toBe(moved.draft);
    expect(next.changedAfterSave).toBe(true);
  });
});
