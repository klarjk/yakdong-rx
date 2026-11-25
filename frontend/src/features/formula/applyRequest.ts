// 서식 얹기 요청 — 서식 찾기 패널과 처방전 화면(비교 탭에서 온 얹기)이 함께 부른다(ADR-005 결정 4-2).
// 서버 응답을 다듬지 않고 돌려준다. "마지막 요청만 반영"·메모 대조는 부르는 쪽이 한다(ADR-004 11-6).
import { api } from "@/api/client";
import type { AppliedFormula } from "@/contracts/formula";

export const UNREACHABLE = "서버에 닿지 못했습니다. 잠시 뒤 다시 해 주세요.";

export type FormulaSource =
  | { origin: "user"; id: number }
  | { origin: "template"; id: number }
  | { origin: "ext"; ext_id: string; ref: string };

export type AppliedResult =
  | {
      ok: true;
      formula: AppliedFormula;
      /** 확장 서식일 때 서버가 합친 메모 전문(없으면 null). */
      memo: string | null;
      /** 이력에 없는 약재(확장 서식만, 결정 17-4). */
      unfamiliar: ReadonlyArray<string>;
    }
  | { ok: false; title: string };

/** `memo`는 확장 서식일 때만 실어 보낸다 — 요청 때의 메모 칸. */
export async function requestApplied(source: FormulaSource, memo: string): Promise<AppliedResult> {
  try {
    if (source.origin === "ext") {
      const { data, error } = await api.POST("/api/ext/{ext_id}/formula/apply", {
        params: { path: { ext_id: source.ext_id } },
        body: { ref: source.ref, memo },
      });
      if (!data) {
        const message = error && "message" in error ? error.message : null;
        return { ok: false, title: message ?? "확장 서식을 얹지 못했습니다" };
      }
      return { ok: true, formula: data.formula, memo: data.memo, unfamiliar: data.unfamiliar };
    }
    const { data } =
      source.origin === "user"
        ? await api.GET("/api/formula/user/{formula_id}", { params: { path: { formula_id: source.id } } })
        : await api.GET("/api/formula/template/{template_id}", { params: { path: { template_id: source.id } } });
    if (!data) return { ok: false, title: "서식을 찾지 못했습니다. 다시 찾아 주세요." };
    return { ok: true, formula: data, memo: null, unfamiliar: [] };
  } catch {
    return { ok: false, title: UNREACHABLE };
  }
}
