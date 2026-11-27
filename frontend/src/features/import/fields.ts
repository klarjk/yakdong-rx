// 가져오기 화면의 항목 이름·색과 칸 주소 변환. 이 화면 전용(ADR-003 §10).
// 값의 해석·검증은 두지 않는다 — 해석 값과 사유 문장은 서버 응답 그대로 보인다.
import type { components } from "@/api/schema";

export type Mapping = components["schemas"]["MappingIn"];
export type Items = components["schemas"]["ItemsIn"];
export type FieldKey = components["schemas"]["ResolvedField"]["key"];
export type ItemColumn = "herb_name" | "processing" | "don" | "gram";
export type SkipReason = NonNullable<components["schemas"]["FileResultOut"]["reason"]>;

/** 칸을 고를 대상 — 단일 항목 13개, 약재 표의 열 넷, 약재 표 끝 행. */
export type Target =
  | { kind: "field"; key: FieldKey }
  | { kind: "column"; column: ItemColumn }
  | { kind: "end" };

type Spec = { label: string; color: string };

/** 순서가 곧 화면 순서다(서버 `FIELD_LABELS`와 같은 순서). 필수 4개가 앞이다. */
export const FIELDS: ReadonlyArray<{ key: FieldKey; required: boolean } & Spec> = [
  { key: "date", label: "날짜", color: "#f4c7c3", required: true },
  { key: "chart_no", label: "차트번호", color: "#fbd38d", required: true },
  { key: "name", label: "이름", color: "#f9e79f", required: true },
  { key: "formula_name", label: "처방명", color: "#b7e1cd", required: true },
  { key: "formula_source", label: "출전", color: "#c5e0f5", required: false },
  { key: "chub_count", label: "첩수", color: "#d7c6ef", required: false },
  { key: "dose_cc", label: "용량", color: "#f6c9e4", required: false },
  { key: "po_count", label: "포수", color: "#c8ead3", required: false },
  { key: "total_herb_g", label: "약재총량", color: "#fde2c4", required: false },
  { key: "total_liquid_cc", label: "총물량", color: "#bfe3e8", required: false },
  { key: "total_liquid2_cc", label: "총물량 둘째 줄", color: "#d4ecf0", required: false },
  { key: "don_to_gram", label: "환산 1돈", color: "#e3d9c8", required: false },
  { key: "payment_amount", label: "결제금액", color: "#dfe7b8", required: false },
];

export const ITEM_COLUMNS: ReadonlyArray<{ column: ItemColumn } & Spec> = [
  { column: "herb_name", label: "약재 이름", color: "#a8d5ba" },
  { column: "processing", label: "포제", color: "#cfe8d8" },
  { column: "don", label: "돈수", color: "#d9eedf" },
  { column: "gram", label: "그램", color: "#e6f3ea" },
];

/** 미리보기·결과의 사유별 묶음 머리. 파일마다의 자세한 문장은 서버의 `message`를 그대로 보인다. */
export const REASON_LABELS: Record<SkipReason, string> = {
  not_xlsx: "xlsx 아님",
  too_large: "파일이 너무 큼",
  locked_or_old: "암호·구형 형식",
  unreadable: "열 수 없음",
  multi_sheet: "값이 있는 시트가 둘 이상",
  form_mismatch: "서식이 샘플과 다름",
  missing_required: "필수 항목 없음",
  invalid: "값을 읽을 수 없음",
  name_mismatch: "같은 차트번호·다른 이름",
  chart_conflict: "정리를 기다리는 차트번호",
  duplicate: "중복",
  import_failed: "가져오는 중 오류",
  // 서식 갈래(ADR-007 3-2)
  name_taken: "같은 이름 있음",
  name_repeated: "같은 이름이 둘 이상",
  no_formula_name: "처방명 없음",
  no_herbs: "약재 없음",
  too_many_herbs: "약재 줄이 너무 많음",
  too_long: "글자가 너무 김",
  not_number: "숫자로 읽을 수 없음",
  formula_changed: "그 사이 바뀐 내 서식",
};

export function fieldSpec(key: string) {
  return FIELDS.find((f) => f.key === key);
}

/** 1부터 세는 열 번호 → 엑셀 열 글자(1 → A, 27 → AA). 칸 주소 표기일 뿐 값 계산이 아니다. */
export function columnLetters(col: number): string {
  let n = col;
  let out = "";
  while (n > 0) {
    const rest = (n - 1) % 26;
    out = String.fromCharCode(65 + rest) + out;
    n = Math.floor((n - 1) / 26);
  }
  return out;
}

export function cellName(r: number, c: number): string {
  return `${columnLetters(c)}${r}`;
}

/** 칸을 눌렀을 때 대응을 고친다. 한 칸에 두 단일 항목이 겹치면 앞의 것을 비운다. */
export function assign(mapping: Mapping, target: Target, r: number, c: number): Mapping {
  const letter = columnLetters(c);
  if (target.kind === "field") {
    const cell = cellName(r, c);
    const fields: Record<string, string> = {};
    for (const [key, value] of Object.entries(mapping.fields)) {
      if (value !== cell) fields[key] = value;
    }
    fields[target.key] = cell;
    return { ...mapping, fields };
  }
  const items = mapping.items ?? null;
  if (target.kind === "end") {
    if (!items) return mapping;
    return { ...mapping, items: { ...items, end_row: r } };
  }
  if (target.column === "herb_name") {
    // 약재 이름 칸을 누른 행이 표의 첫 줄이다. 끝 행은 지금 값이 그 아래면 두고, 아니면 같은 행에서 시작한다.
    const end = items && items.end_row >= r ? items.end_row : r;
    return {
      ...mapping,
      items: {
        processing: null,
        don: null,
        gram: null,
        ...items,
        start_row: r,
        end_row: end,
        herb_name: letter,
      },
    };
  }
  if (!items) return mapping;
  return { ...mapping, items: { ...items, [target.column]: letter } };
}

/** 고른 대상을 비운다. 약재 이름을 비우면 약재 표 전체가 빠진다. */
export function clear(mapping: Mapping, target: Target): Mapping {
  if (target.kind === "field") {
    const fields = { ...mapping.fields };
    delete fields[target.key];
    return { ...mapping, fields };
  }
  if (target.kind === "end" || target.column === "herb_name") return { ...mapping, items: null };
  if (!mapping.items) return mapping;
  return { ...mapping, items: { ...mapping.items, [target.column]: null } };
}

export function sameTarget(a: Target | null, b: Target): boolean {
  if (!a || a.kind !== b.kind) return false;
  if (a.kind === "field" && b.kind === "field") return a.key === b.key;
  if (a.kind === "column" && b.kind === "column") return a.column === b.column;
  return true;
}
