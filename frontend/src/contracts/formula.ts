// 처방 서식 패널 계약 — ADR-002 2-6 #13. 뼈대는 001-N18, `PrescriptionDraft` 확정과 패널 놓는 자리는
// 001-N7(**001-N7 회수 때 동결**), 패널 본문은 001-N10. 동결 뒤 이 파일은 아무도 고치지 않는다.

/**
 * 001-N7이 편집 상태 타입으로 바꿔 끼우는 자리표(사람이 친 문자열 그대로).
 * 지금은 빈 자리표다 — ADR-002 2-7 판정 2는 이것이 001-N7의 실제 타입일 때만 참이다.
 */
export type PrescriptionDraft = Record<string, never>;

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
  onApply: (formula: AppliedFormula) => void;
};
