// 확장 자리 목록(ADR-004 §3·§4). 확장이 없으면 `{list: null, actions: []}`이고 화면은 그 자리를 그리지 않는다.
//
// 확장이 정하는 글자(목록 이름·단추 이름·구역·딱지·대화상자 제목)는 전부 서버 서술에서 온다 — 이 폴더의
// 코드·시험에 그 글자를 적지 않는다(성공 조건 2).
import { useQuery } from "@tanstack/react-query";

import { api } from "@/api/client";
import type { components } from "@/api/schema";

export type Slots = components["schemas"]["SlotsOut"];
export type ExtAction = components["schemas"]["ActionOut"];
export type ListOut = components["schemas"]["ListOut"];
export type ExtRow = components["schemas"]["Row"];
export type PickOut = components["schemas"]["PickOut"];
export type StepOut = components["schemas"]["StepOut"];
export type StepIn = components["schemas"]["StepIn"];

/** 사양서 4절 — 앱 전체 단추 칸 수. 서버 등록 검증이 정본이고 화면은 넘는 것을 그리지 않는다. */
export const MAX_ACTIONS = 3;

const EMPTY: Slots = { list: null, actions: [], status: [], formula_source: null, place: null };

export function useSlots(): Slots {
  const { data } = useQuery({
    queryKey: ["ext", "slots"],
    queryFn: async () => {
      const { data } = await api.GET("/api/ext/slots");
      if (!data) throw new Error("slots");
      return data;
    },
    staleTime: Infinity,
    retry: false,
  });
  return data ?? EMPTY;
}
