// 처방 서식 패널 계약 — ADR-002 2-6 #13. 뼈대는 001-N18, `PrescriptionDraft` 확정과 패널 놓는 자리는
// 001-N7(**001-N7 회수 때 동결**), 패널 본문은 001-N10. 동결 뒤 이 파일은 아무도 고치지 않는다.
// 예외 하나: ADR-004 13-2(004-N3)가 `onApply`에 생략 가능한 둘째 인자 `memo`를 더했다. 그 밖은 동결 그대로다.

/**
 * 처방전 편집 상태 — **사람이 친 문자열 그대로**(001-N7 확정). 계산 결과 칸(그램·약재총량·자동 총물량)이
 * 없다 — 그것은 서버 미리보기 응답에만 있다(ADR-002 3-1). 숫자 칸도 전부 문자열이다(3-4).
 */
export type PrescriptionDraft = {
  pres_date: string;
  formula_name: string;
  formula_source: string;
  /** 약종 슬롯 1~5. 고르지 않았으면 null. */
  medicine_kind_slot: number | null;
  chub_count: string;
  dose_cc: string;
  po_count: string;
  don_to_gram: string;
  items: ReadonlyArray<{ herb_name: string; processing: string; don: string }>;
  /** 총물량 두 줄을 함께 지배하는 출처 하나(ADR-002 3-3). */
  liquid_source: "auto" | "manual";
  /** 직접 입력한 총물량 두 줄 — liquid_source가 manual일 때만 뜻을 갖는다. */
  liquid_manual: readonly [string, string];
  caution_tags: ReadonlyArray<string>;
  reference_tags: ReadonlyArray<string>;
  reference: string;
  etc_caution: string;
  memo: string;
  payment_amount: string;
  /** `2026-10-02` 꼴 문자열. */
  payment_date: string;
  payment_method: "cash" | "card" | null;
};

/**
 * 얹기: 서식 → 처방전. **모든 숫자는 서버가 format_exact로 만든 문자열**(ADR-002 3-4).
 * null = "화면의 현재 값을 건드리지 않는다".
 */
export type AppliedFormula = {
  formula_name: string;
  formula_source: string | null;
  chub_count: string | null;
  dose_cc: string | null;
  po_count: string | null;
  don_to_gram: string | null;
  /** [] = 전부 해제, null = 건드리지 않음 */
  caution_tags: ReadonlyArray<string> | null;
  items: ReadonlyArray<{ herb_name: string; processing: string; don: string | null }>;
};

/** 저장: 처방전 → 서식. 패널은 draft를 서버로 보내고 서버가 정규화·재계산해 저장한다(ADR-002 3-5). */
export type FormulaPanelProps = {
  draft: Readonly<PrescriptionDraft>;
  /**
   * `memo`는 서버가 합친 메모 전문 — 확장 서식을 얹을 때, 요청에 실은 메모가 응답 순간에도 그대로일 때만
   * 넘어온다(ADR-004 11-6). 받는 쪽은 다듬거나 합치지 않고 메모 칸에 그대로 넣는다. 없으면 메모를 건드리지 않는다.
   */
  onApply: (formula: AppliedFormula, memo?: string) => void;
};
