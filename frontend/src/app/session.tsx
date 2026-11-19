// 앱 껍데기가 화면들에 나눠 주는 상태 — 기동 사실·편집 상태 표시·토큰 실패·가져오기 진행 중. 001-N18 소유.
//
// - 기동 사실(`GET /api/common/boot`)은 껍데기가 한 번 읽는다. 새 DB 알림을 첫 화면에 보이는 것은
//   처방전 화면(001-N7)이 `useBoot()`로 읽어서 한다.
// - 편집 상태(사양서 2-9)는 처방전 화면이 `useEditStatus().set(...)`으로 알린다. 상단 띠가 그것을 보이고,
//   창 다리에 "저장 안 한 편집 있음"을 알린다(ADR-002 7-4 set_dirty). 서버 응답 전에는 「저장됨」으로
//   바꾸지 않는다(ADR-002 3-7) — 그 판단은 부르는 쪽 몫이다.
import { useQuery } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { setDirty } from "@/api/bridge";
import { api, onAuthFailure } from "@/api/client";
import type { components } from "@/api/schema";

export type BootInfo = components["schemas"]["BootInfo"];

export type EditStatus =
  | { kind: "none" } // 새 처방, 아무것도 안 넣음 — 표시 없음
  | { kind: "dirty" } // 저장 안 한 편집 있음 — 「저장 전」
  | { kind: "saved"; at: string }; // 저장됨 — 「저장됨 HH:MM」. 시각 문자열은 서버 응답에서 온다

/**
 * 커스텀 단추가 쓰는 지금 처방전의 대상(ADR-004 §2). 번호만 쥔다 — 이름·차트번호는 서버가 다시 읽는다.
 * `saved`는 편집 상태가 저장값과 같은가다(편집 중이면 처방 단추를 막는다).
 */
export type ExtTarget = {
  patientId: number | null;
  pickId: string | null;
  prescriptionId: number | null;
  saved: boolean;
};

const NO_TARGET: ExtTarget = { patientId: null, pickId: null, prescriptionId: null, saved: false };

type Session = {
  boot: BootInfo | undefined;
  authFailed: boolean;
  editStatus: EditStatus;
  setEditStatus: (status: EditStatus) => void;
  importing: boolean;
  setImporting: (importing: boolean) => void;
  extTarget: ExtTarget;
  setExtTarget: (target: ExtTarget) => void;
  extConfirming: boolean;
  setExtConfirming: (confirming: boolean) => void;
};

const SessionContext = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [authFailed, setAuthFailed] = useState(false);
  const [editStatus, setEditStatus] = useState<EditStatus>({ kind: "none" });
  // 엑셀 가져오기가 도는 중(ADR-003 7-2). 창 닫기 확인은 이 자리 한 곳에서만 건다 — 가져오기 페이지가
  // 다리를 직접 부르면 끝날 때 보관 중인 처방 편집의 닫기 확인까지 꺼 버린다.
  const [importing, setImporting] = useState(false);
  const [extTarget, setExtTarget] = useState<ExtTarget>(NO_TARGET);
  // 확장의 확인(되돌릴 수 없는 바깥 쓰기)이 도는 중 — 창을 닫으려 하면 묻는다(ADR-004 3-4-1).
  const [extConfirming, setExtConfirming] = useState(false);

  useEffect(() => onAuthFailure(() => setAuthFailed(true)), []);
  useEffect(
    () => setDirty(editStatus.kind === "dirty" || importing || extConfirming),
    [editStatus.kind, importing, extConfirming],
  );

  const bootQuery = useQuery({
    queryKey: ["common", "boot"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/common/boot");
      if (error !== undefined || data === undefined) throw new Error("boot");
      return data;
    },
    staleTime: Infinity,
    retry: false,
  });

  const value = useMemo<Session>(
    () => ({
      boot: bootQuery.data,
      authFailed,
      editStatus,
      setEditStatus,
      importing,
      setImporting,
      extTarget,
      setExtTarget,
      extConfirming,
      setExtConfirming,
    }),
    [bootQuery.data, authFailed, editStatus, importing, extTarget, extConfirming],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

function useSession(): Session {
  const session = useContext(SessionContext);
  if (session === null) throw new Error("SessionProvider 밖에서 불렸습니다");
  return session;
}

/** 기동 사실. 아직 못 받았으면 undefined. */
export function useBoot(): BootInfo | undefined {
  return useSession().boot;
}

export function useEditStatus(): { status: EditStatus; set: (status: EditStatus) => void } {
  const session = useSession();
  return { status: session.editStatus, set: session.setEditStatus };
}

/** 가져오기 진행 중 표시. 참인 동안 창을 닫으려 하면 확인을 묻는다. */
export function useImporting(): (importing: boolean) => void {
  return useSession().setImporting;
}

/** 처방전 화면이 알리는 커스텀 단추의 대상. 상단 띠의 단추가 읽는다. */
export function useExtTarget(): { target: ExtTarget; set: (target: ExtTarget) => void } {
  const session = useSession();
  return { target: session.extTarget, set: session.setExtTarget };
}

export function useExtConfirming(): (confirming: boolean) => void {
  return useSession().setExtConfirming;
}

export function useAuthFailed(): boolean {
  return useSession().authFailed;
}
