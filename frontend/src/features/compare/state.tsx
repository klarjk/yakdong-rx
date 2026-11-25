// 비교에 담은 목록 — ADR-005 결정 1. 앱 껍데기의 Context 하나에 둔다(서버·DB·디스크에 두지 않는다).
//
// - 참조만 쥔다(결정 1-2). 이름·딱지·날짜 같은 보이는 글자는 쥐지 않는다 — 비교 탭은 서버 응답의 글자만 그린다.
// - 담는 수는 3개까지다. 가득 차면 담지 않고 알리기만 한다 — 먼저 담은 것을 밀어내지 않는다(결정 1-3).
// - 라우트를 옮기거나 환자를 바꿔도 남고, 앱을 끄면 프로세스와 함께 사라진다.
// - 비교 탭의 [얹기]는 `pendingApply`에 넣고 처방전 화면으로 간다. 처방전 화면이 한 번만 꺼낸다(결정 4-1).
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import type { components } from "@/api/schema";

export type ComparePick =
  | components["schemas"]["PickUser"]
  | components["schemas"]["PickTemplate"]
  | components["schemas"]["PickPrescription"]
  | components["schemas"]["PickExt"];

/** 담는 수의 한도(원장님 확정). 서버 비교 창구의 상한과 같은 값이다(결정 1-3). */
export const MAX_PICKS = 3;

/** 띠 안 알림(사양서 3절). 새 알림은 앞 알림을 바꿔 낀다. */
export type CompareToast = { tone: "added" | "removed" | "full"; text: string; seq: number };

/** 비교 탭에서 누른 [얹기] — 참조와, 과거 처방이면 서버가 정한 얹기 갈래. */
export type PendingApply = { pick: ComparePick; applyAs: "copy" | "formula" | null };

const TOAST_MS = { added: 4000, removed: 4000, full: 6000 } as const;

export function samePick(a: ComparePick, b: ComparePick): boolean {
  if (a.kind === "ext" || b.kind === "ext")
    return a.kind === "ext" && b.kind === "ext" && a.ext_id === b.ext_id && a.ref === b.ref;
  return a.kind === b.kind && a.id === b.id;
}

type Compare = {
  picks: ReadonlyArray<ComparePick>;
  toast: CompareToast | null;
  has: (pick: ComparePick) => boolean;
  /** 담겨 있으면 빼고, 아니면 담는다(가득 차면 담지 않고 알린다). */
  toggle: (pick: ComparePick) => void;
  remove: (pick: ComparePick) => void;
  clear: () => void;
  requestApply: (pending: PendingApply) => void;
  /** 대기 중인 얹기를 꺼내며 비운다 — 두 번 꺼내지 않는다. */
  takePending: () => PendingApply | null;
};

const CompareContext = createContext<Compare | null>(null);

export function CompareProvider({ children }: { children: ReactNode }) {
  const [picks, setPicks] = useState<ReadonlyArray<ComparePick>>([]);
  const [toast, setToast] = useState<CompareToast | null>(null);
  const picksRef = useRef(picks);
  picksRef.current = picks;
  const seq = useRef(0);
  const pending = useRef<PendingApply | null>(null);

  const announce = useCallback((tone: CompareToast["tone"], text: string) => {
    seq.current += 1;
    setToast({ tone, text, seq: seq.current });
  }, []);

  useEffect(() => {
    if (toast === null) return;
    const timer = setTimeout(() => setToast((now) => (now?.seq === toast.seq ? null : now)), TOAST_MS[toast.tone]);
    return () => clearTimeout(timer);
  }, [toast]);

  const toggle = useCallback(
    (pick: ComparePick) => {
      const now = picksRef.current;
      if (now.some((p) => samePick(p, pick))) {
        const next = now.filter((p) => !samePick(p, pick));
        picksRef.current = next;
        setPicks(next);
        announce("removed", `비교 탭에서 뺐습니다 (${next.length}/${MAX_PICKS})`);
      } else if (now.length >= MAX_PICKS) {
        announce(
          "full",
          `비교 탭이 가득 찼습니다 (${MAX_PICKS}/${MAX_PICKS}) — 담지 않았습니다. 비교 탭에서 칸을 비운 뒤 다시 담으세요.`,
        );
      } else {
        const next = [...now, pick];
        picksRef.current = next;
        setPicks(next);
        announce("added", `비교 탭에 추가되었습니다 (${next.length}/${MAX_PICKS})`);
      }
    },
    [announce],
  );

  const remove = useCallback((pick: ComparePick) => {
    const next = picksRef.current.filter((p) => !samePick(p, pick));
    picksRef.current = next;
    setPicks(next);
  }, []);

  const clear = useCallback(() => {
    picksRef.current = [];
    setPicks([]);
  }, []);

  const requestApply = useCallback((next: PendingApply) => {
    pending.current = next;
  }, []);

  const takePending = useCallback(() => {
    const taken = pending.current;
    pending.current = null;
    return taken;
  }, []);

  const value = useMemo<Compare>(
    () => ({
      picks,
      toast,
      has: (pick) => picks.some((p) => samePick(p, pick)),
      toggle,
      remove,
      clear,
      requestApply,
      takePending,
    }),
    [picks, toast, toggle, remove, clear, requestApply, takePending],
  );
  return <CompareContext.Provider value={value}>{children}</CompareContext.Provider>;
}

export function useCompare(): Compare {
  const compare = useContext(CompareContext);
  if (compare === null) throw new Error("CompareProvider 밖에서 불렸습니다");
  return compare;
}
