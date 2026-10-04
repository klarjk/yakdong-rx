// 미리보기 — 서버가 계산한다(ADR-002 3-2). 화면은 계산하지 않는다.
//
// - 입력이 멎고 300ms 뒤에 부른다. 한글 조합 중에는 부르지 않는다(조합이 끝나면 다시 잰다).
// - 응답은 요청 때 붙잡은 편집 판(`revision`)이 지금과 같을 때만 반영한다. 늦게 온 옛 응답은 버린다.
import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import type { PrescriptionDraft } from "@/contracts/formula";

import { toServer } from "./draft";

export type PreviewOut = components["schemas"]["PreviewOut"];

/** 미리보기 디바운스(ADR-002 「확정하지 않은 것」 — 001-N7이 정한다). */
export const PREVIEW_DELAY_MS = 300;

type Shown = { revision: number; data: PreviewOut | null };

async function fetchPreview(draft: PrescriptionDraft): Promise<PreviewOut | null> {
  try {
    const { data } = await api.POST("/api/prescription/preview", { body: toServer(draft) });
    return data ?? null;
  } catch {
    return null;
  }
}

export function usePreview(draft: PrescriptionDraft, revision: number, composing: boolean) {
  const [shown, setShown] = useState<Shown>({ revision: -1, data: null });
  const latest = useRef({ draft, revision });
  latest.current = { draft, revision };

  const run = useCallback(async (): Promise<Shown> => {
    const asked = latest.current;
    const data = await fetchPreview(asked.draft);
    const result = { revision: asked.revision, data };
    if (asked.revision === latest.current.revision) setShown(result);
    return result;
  }, []);

  useEffect(() => {
    if (composing) return;
    const timer = window.setTimeout(() => void run(), PREVIEW_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [revision, composing, run]);

  /**
   * 지금 판의 미리보기. 이미 받았으면 그것을, 아니면 기다림을 건너뛰고 즉시 부른다.
   * 응답이 오는 사이에 판이 바뀌었으면 null(옛 판의 값을 쓰지 않는다).
   */
  const current = useCallback(async (): Promise<PreviewOut | null | "stale"> => {
    if (shown.revision === latest.current.revision) return shown.data;
    const result = await run();
    return result.revision === latest.current.revision ? result.data : "stale";
  }, [shown, run]);

  return {
    /** 가장 최근에 반영된 미리보기(판이 지났을 수 있다 — 표시만 한다). */
    data: shown.data,
    /** 요청이 나가 있고 지금 판이 아직 반영되지 않았다. */
    pending: shown.revision !== revision,
    current,
  };
}
