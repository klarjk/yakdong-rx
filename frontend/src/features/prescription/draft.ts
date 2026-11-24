// 처방전 편집 상태 — 리듀서와 서버 모양 사이의 옮겨 담기(ADR-002 3-1·3-3).
//
// - 편집 상태에 계산 결과를 넣지 않는다. 숫자는 사람이 친 문자열 아니면 서버가 준 문자열이다.
// - `revision`은 편집마다 1씩 오르는 화면 안 판 번호다. 미리보기·저장 응답은 요청 때 붙잡은 판이 지금과
//   같을 때만 반영한다.
// - 화면을 옮겨도 편집을 잃지 않게 모듈 변수에 보관한다. 브라우저 저장소에는 두지 않는다 — 환자 정보가
//   디스크에 남는다.
import type { components } from "@/api/schema";
import type { AppliedFormula, PrescriptionDraft } from "@/contracts/formula";

export type DraftIn = components["schemas"]["DraftIn"];
export type DraftOut = components["schemas"]["DraftOut"];
export type PatientRef = components["schemas"]["PatientRef"];
export type PrescriptionOut = components["schemas"]["PrescriptionOut"];
export type KindOption = components["schemas"]["KindOption"];

type Item = PrescriptionDraft["items"][number];
type TextField = {
  [K in keyof PrescriptionDraft]: PrescriptionDraft[K] extends string ? K : never;
}[keyof PrescriptionDraft];

/**
 * 「등록 전」 환자(ADR-004 §5-3) — 확장 목록에서 골랐고 등록부에 없는 사람. 저장하면 서버가 등록한다.
 * 차트번호는 확장에서 온 값이라 고치지 않는다. 이름은 고칠 수 있다.
 */
export type PendingPatient = { pickId: string; chartNo: string; name: string };

export type EditorState = {
  draft: PrescriptionDraft;
  revision: number;
  /** 서버 상태와 같은 판. `revision`과 다르면 저장 안 한 편집이 있다. */
  baseRevision: number;
  prescriptionId: number | null;
  patient: PatientRef | null;
  /** 등록 전 환자. 있으면 `patient`는 null이다. */
  pending: PendingPatient | null;
  /** 저장된 처방을 열었을 때 그 행의 차트번호·이름(종이에 찍힌 사실). 새 처방이면 null. */
  recorded: { patient_no: string; patient_name: string; name_changed: boolean } | null;
  deleted: boolean;
  /** 엑셀에서 가져온 뒤 한 번도 다시 저장하지 않은 처방(서버 판정, ADR-003 6-7). 경고 띠를 띄운다. */
  importedOriginal: boolean;
  /** 이 화면에서 저장에 성공한 서버 시각(HH:MM). */
  savedAt: string | null;
  /** 저장 요청 뒤에 더 친 글자가 있어 서버값으로 다시 채우지 않았다. */
  changedAfterSave: boolean;
  /** 미발행 표시(ADR-004 결정 17-2) — 서버가 판정한 값 그대로다. 저장된 처방이 아니면 false. */
  unexported: boolean;
};

/** 칸을 벗어난 뒤 서버의 정리 문자열로 바뀌는 칸(ADR-004 결정 17-3). */
export type TidyField = "pres_date" | "payment_amount";

export type Action =
  | { type: "field"; field: TextField; value: string }
  | { type: "item"; index: number; field: keyof Item; value: string }
  | { type: "removeItem"; index: number }
  | { type: "kind"; kind: KindOption | null }
  | { type: "tag"; group: "caution_tags" | "reference_tags"; key: string; on: boolean }
  | { type: "cyclePayment" }
  | { type: "toManual"; values: readonly [string, string] }
  | { type: "toAuto" }
  | { type: "manualValue"; line: 0 | 1; value: string }
  | { type: "apply"; formula: AppliedFormula; memo?: string }
  | { type: "patient"; patient: PatientRef }
  | { type: "pendingName"; name: string }
  | { type: "start"; draft: DraftOut; patient: PatientRef | null; pending?: PendingPatient | null }
  | { type: "open"; prescription: PrescriptionOut }
  | { type: "saved"; prescription: PrescriptionOut; savedAt: string; atRevision: number }
  | { type: "tidy"; field: TidyField; from: string; value: string }
  | { type: "exported"; unexported: boolean };

export function fromServer(out: DraftOut): PrescriptionDraft {
  return {
    pres_date: out.pres_date,
    formula_name: out.formula_name,
    formula_source: out.formula_source,
    medicine_kind_slot: out.medicine_kind_slot,
    chub_count: out.chub_count,
    dose_cc: out.dose_cc,
    po_count: out.po_count,
    don_to_gram: out.don_to_gram,
    items: out.items.map((item) => ({
      herb_name: item.herb_name ?? "",
      processing: item.processing ?? "",
      don: item.don ?? "",
    })),
    liquid_source: out.liquid_source,
    liquid_manual: [out.total_liquid_cc, out.total_liquid2_cc],
    caution_tags: out.caution_tags,
    reference_tags: out.reference_tags,
    reference: out.reference,
    etc_caution: out.etc_caution,
    memo: out.memo,
    payment_amount: out.payment_amount,
    payment_date: out.payment_date,
    payment_method: out.payment_method,
  };
}

/** 미리보기·저장 본문. 자동이면 총물량 숫자 칸이 아예 없다(ADR-002 3-3). */
export function toServer(draft: PrescriptionDraft): DraftIn {
  const { liquid_source, liquid_manual, items, caution_tags, reference_tags, ...rest } = draft;
  return {
    ...rest,
    items: [...items],
    caution_tags: [...caution_tags],
    reference_tags: [...reference_tags],
    liquid:
      liquid_source === "auto"
        ? { liquid_source: "auto" }
        : {
            liquid_source: "manual",
            total_liquid_cc: liquid_manual[0],
            total_liquid2_cc: liquid_manual[1],
          },
  };
}

function opened(prescription: PrescriptionOut, revision: number): Partial<EditorState> {
  return {
    draft: fromServer(prescription.draft),
    revision,
    baseRevision: revision,
    prescriptionId: prescription.id,
    patient: prescription.patient,
    pending: null,
    recorded: {
      patient_no: prescription.patient_no,
      patient_name: prescription.patient_name,
      name_changed: prescription.name_changed,
    },
    deleted: prescription.deleted,
    importedOriginal: prescription.imported_original,
    changedAfterSave: false,
    unexported: prescription.unexported,
  };
}

const PAYMENT_CYCLE = [null, "cash", "card"] as const;

function edit(state: EditorState, draft: PrescriptionDraft): EditorState {
  return { ...state, draft, revision: state.revision + 1 };
}

export function reducer(state: EditorState, action: Action): EditorState {
  const { draft } = state;
  switch (action.type) {
    case "field":
      return edit(state, { ...draft, [action.field]: action.value });
    case "item": {
      // 지면의 30줄 가운데 아직 없는 줄에 치면 그 줄까지 빈 줄로 채운다 — 줄 번호가 자리다.
      const items = [...draft.items];
      while (items.length <= action.index) items.push({ herb_name: "", processing: "", don: "" });
      items[action.index] = { ...items[action.index]!, [action.field]: action.value };
      return edit(state, { ...draft, items });
    }
    case "removeItem":
      return edit(state, { ...draft, items: draft.items.filter((_, i) => i !== action.index) });
    case "kind":
      // 「고르지 않음」 — 약종만 비운다. 첩수·용량·포수는 사람이 고치도록 그대로 둔다.
      if (action.kind === null) return edit(state, { ...draft, medicine_kind_slot: null });
      // 서버가 format_exact로 준 문자열을 그대로 넣는다. 약재 목록은 건드리지 않는다(ADR-002 3-6).
      return edit(state, {
        ...draft,
        medicine_kind_slot: action.kind.slot,
        chub_count: action.kind.chub_count,
        dose_cc: action.kind.dose_cc,
        po_count: action.kind.po_count,
      });
    case "tag": {
      const others = draft[action.group].filter((key) => key !== action.key);
      return edit(state, { ...draft, [action.group]: action.on ? [...others, action.key] : others });
    }
    case "cyclePayment": {
      const next = (PAYMENT_CYCLE.indexOf(draft.payment_method) + 1) % PAYMENT_CYCLE.length;
      return edit(state, { ...draft, payment_method: PAYMENT_CYCLE[next] ?? null });
    }
    case "toManual":
      return edit(state, { ...draft, liquid_source: "manual", liquid_manual: action.values });
    case "toAuto":
      return edit(state, { ...draft, liquid_source: "auto", liquid_manual: ["", ""] });
    case "manualValue": {
      const values: [string, string] = [...draft.liquid_manual];
      values[action.line] = action.value;
      return edit(state, { ...draft, liquid_manual: values });
    }
    case "apply": {
      const f = action.formula;
      return edit(state, {
        ...draft,
        formula_name: f.formula_name,
        formula_source: f.formula_source ?? draft.formula_source,
        chub_count: f.chub_count ?? draft.chub_count,
        dose_cc: f.dose_cc ?? draft.dose_cc,
        po_count: f.po_count ?? draft.po_count,
        don_to_gram: f.don_to_gram ?? draft.don_to_gram,
        caution_tags: f.caution_tags ?? draft.caution_tags,
        // 서버가 합친 메모 전문을 그대로 넣는다(ADR-004 11-6). 없으면 건드리지 않는다.
        memo: action.memo ?? draft.memo,
        items: f.items.map((item) => ({
          herb_name: item.herb_name,
          processing: item.processing,
          don: item.don ?? "",
        })),
      });
    }
    case "patient": {
      // 손대지 않은 새 처방에서 환자만 정한 것은 편집이 아니다 — 그 환자의 새 처방과 같다. 과거 처방을 누를 때
      // 버릴 편집이 없는데 묻지 않게 한다. 판 번호는 올려 기다리던 옛 응답을 버린다.
      const next = { ...edit(state, draft), patient: action.patient, pending: null };
      return isDirty(state) ? next : { ...next, baseRevision: next.revision };
    }
    case "pendingName":
      return state.pending ? { ...edit(state, draft), pending: { ...state.pending, name: action.name } } : state;
    case "start": {
      const revision = state.revision + 1;
      return {
        ...state,
        draft: fromServer(action.draft),
        revision,
        baseRevision: revision,
        prescriptionId: null,
        patient: action.patient,
        pending: action.pending ?? null,
        recorded: null,
        deleted: false,
        importedOriginal: false,
        savedAt: null,
        changedAfterSave: false,
        unexported: false,
      };
    }
    case "open":
      return { ...state, ...opened(action.prescription, state.revision + 1), savedAt: null };
    case "saved":
      if (state.revision !== action.atRevision) {
        // 저장 요청 뒤에 더 쳤다 — 친 글자를 덮지 않는다. 다음 저장은 같은 처방의 재저장이다.
        return {
          ...state,
          prescriptionId: action.prescription.id,
          patient: action.prescription.patient,
          pending: null,
          importedOriginal: action.prescription.imported_original,
          savedAt: action.savedAt,
          changedAfterSave: true,
          unexported: action.prescription.unexported,
        };
      }
      return { ...state, ...opened(action.prescription, state.revision + 1), savedAt: action.savedAt };
    case "tidy":
      // 정리 교체는 편집이 아니다 — 판 번호를 올리지 않는다(ADR-004 결정 17-3). 저장 뒤 서버가 돌려줄
      // 문자열과 같아 계산값도 저장값도 바뀌지 않는다. 그 사이 칸을 다시 고쳤으면 덮지 않는다.
      if (draft[action.field] !== action.from) return state;
      return { ...state, draft: { ...draft, [action.field]: action.value } };
    case "exported":
      return { ...state, unexported: action.unexported };
  }
}

export function isDirty(state: EditorState): boolean {
  return state.revision !== state.baseRevision;
}

export function initialState(newDraft: DraftOut): EditorState {
  return {
    draft: fromServer(newDraft),
    revision: 0,
    baseRevision: 0,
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
}

// 화면을 옮겨도 편집을 잃지 않게 하는 보관 자리. 앱 창을 닫으면 사라진다.
let kept: EditorState | null = null;

export function keptState(): EditorState | null {
  return kept;
}

export function keepState(state: EditorState): void {
  kept = state;
}
