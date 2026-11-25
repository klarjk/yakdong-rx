// 설정 화면의 편집 상태 — 서버가 준 문자열을 그대로 담고, 그대로 돌려보낸다.
// 화면은 숫자를 바꾸거나 검증하지 않는다(ADR-002 3-4·3-8). 걸린 칸은 서버의 422가 알려 준다.
import type { components } from "@/api/schema";

export type SettingsOut = components["schemas"]["SettingsOut"];
export type SettingsIn = components["schemas"]["SettingsIn"];
export type FieldError = components["schemas"]["FieldErrorOut"];

export type KindForm = {
  slot: number;
  name: string;
  chub_count: string;
  dose_cc: string;
  po_count: string;
};

/** 편집 상태. 경로 칸의 `null`은 「앱 기본값」이다 — 빈 문자열(서버가 거절)과 다르다. */
export type SettingsForm = Omit<SettingsIn, "kinds"> & { kinds: KindForm[] };

export function toForm(out: SettingsOut): SettingsForm {
  return {
    don_to_gram: out.don_to_gram,
    liquid1_coef: out.liquid1_coef,
    liquid1_const: out.liquid1_const,
    liquid2_coef: out.liquid2_coef,
    liquid2_const: out.liquid2_const,
    liquid2_enabled: out.liquid2_enabled,
    auto_calc_default: out.auto_calc_default,
    payment_print: out.payment_print,
    mono_print: out.mono_print,
    export_dir: out.export_dir,
    template_path: out.template_path,
    name_format: out.name_format,
    kinds: out.kinds.map((kind) => ({ ...kind })),
    backup_dir: out.boot.backup_dir_is_default ? null : out.boot.backup_dir,
    backup_keep: out.boot.backup_keep,
    auto_update: out.boot.auto_update,
  };
}

/** 저장 본문 — 편집 상태 그대로다. */
export function toBody(form: SettingsForm): SettingsIn {
  return { ...form, kinds: form.kinds.map((kind) => ({ ...kind })) };
}

/** 서버의 칸별 사유를 칸 이름으로 찾게 만든다. 칸 이름은 서버가 정한 그대로(`kind_<슬롯>_<칸>` 포함). */
export function errorsByField(errors: ReadonlyArray<FieldError>): Record<string, string> {
  const map: Record<string, string> = {};
  for (const error of errors) {
    if (!(error.field in map)) map[error.field] = error.message;
  }
  return map;
}

export function kindField(slot: number, column: keyof Omit<KindForm, "slot">): string {
  return `kind_${slot}_${column}`;
}
