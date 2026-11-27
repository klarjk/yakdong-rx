// 받기 알림 — ADR-006 결정 16. 받기 상태 창구를 5초마다 읽고, 사건 번호가 오른 것만 알린다(16-3).
//
// - 화면은 수를 견주기만 한다 — 받기 진행·판을 계산하지 않는다.
// - 창구가 꺼짐(`active` 거짓)을 알리면 이 쪽의 수명 동안 조회를 멈추고 떠 있던 완료 알림도 거둔다(16-5).
// - 조회 실패는 그 회차만 버리고, 토큰 실패(401)면 조회를 멈춘다(16-6) — 다시 시작 안내는 공통 처리가 띄운다.
// - 닫기는 화면 상태만 바꾸고 서버에 보내지 않는다(창구는 읽기 전용).
import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";

export const UPDATE_POLL_MS = 5000;
/** 받는 중 알림이 떠 있는 시간(원장님 확정). */
export const DOWNLOADING_MS = 4000;
export const DOWNLOADING_TEXT = "새 판을 받는 중입니다";
export const READY_TEXT = "새 판을 받았습니다 — 다시 켜면 새 판이 적용됩니다";

export type UpdateNotice = {
  /** 받는 중 알림이 떠 있으면 그 알림의 번호(뜰 때마다 오른다), 아니면 null. */
  downloading: number | null;
  /** 받기 완료 알림이 떠 있는가 — 닫기를 누를 때까지 남는다. */
  ready: boolean;
  closeReady: () => void;
};

export function useUpdateNotice(): UpdateNotice {
  const [downloading, setDownloading] = useState<number | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let stopped = false;
    let seen = { started: 0, ready: 0 };
    let seq = 0;
    let pollTimer: ReturnType<typeof setTimeout> | undefined;
    let hideTimer: ReturnType<typeof setTimeout> | undefined;

    const showDownloading = () => {
      seq += 1;
      const mine = seq;
      setDownloading(mine);
      clearTimeout(hideTimer);
      hideTimer = setTimeout(() => setDownloading((now) => (now === mine ? null : now)), DOWNLOADING_MS);
    };

    const poll = async () => {
      let result: Awaited<ReturnType<typeof readStatus>> | undefined;
      try {
        result = await readStatus();
      } catch {
        result = undefined;
      }
      if (stopped) return;
      if (result?.response.status === 401) {
        stopped = true;
        return;
      }
      const data = result?.data;
      if (data !== undefined) {
        if (!data.active) {
          stopped = true;
          clearTimeout(hideTimer);
          setDownloading(null);
          setReady(false);
          return;
        }
        if (data.ready > seen.ready) {
          clearTimeout(hideTimer);
          setDownloading(null);
          setReady(true);
        } else if (data.started > seen.started) {
          showDownloading();
        }
        seen = { started: data.started, ready: data.ready };
      }
      pollTimer = setTimeout(() => void poll(), UPDATE_POLL_MS);
    };

    void poll();
    return () => {
      stopped = true;
      clearTimeout(pollTimer);
      clearTimeout(hideTimer);
    };
  }, []);

  const closeReady = useCallback(() => setReady(false), []);
  return { downloading, ready, closeReady };
}

function readStatus() {
  return api.GET("/api/settings/update-status");
}
