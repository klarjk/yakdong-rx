// 비교에 담은 목록 — 담기·가득 참·빼기·참조 같음 판정·대기 얹기 한 번만 꺼내기(ADR-005 결정 1·4).
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";

import { CompareProvider, MAX_PICKS, samePick, useCompare, type ComparePick } from "./state";

const wrapper = ({ children }: { children: ReactNode }) => <CompareProvider>{children}</CompareProvider>;
const setup = () => renderHook(() => useCompare(), { wrapper });

const U1: ComparePick = { kind: "user", id: 1 };
const U2: ComparePick = { kind: "user", id: 2 };
const T1: ComparePick = { kind: "template", id: 1 };
const P9: ComparePick = { kind: "prescription", id: 9 };

describe("담기·빼기", () => {
  it("담으면 목록에 들어가고 알림에 담긴 수가 실린다", () => {
    const { result } = setup();

    act(() => result.current.toggle(U1));

    expect(result.current.picks).toEqual([U1]);
    expect(result.current.has(U1)).toBe(true);
    expect(result.current.toast?.text).toBe("비교 탭에 추가되었습니다 (1/3)");
  });

  it("담은 순서가 그대로 유지된다", () => {
    const { result } = setup();

    act(() => result.current.toggle(U2));
    act(() => result.current.toggle(P9));
    act(() => result.current.toggle(U1));

    expect(result.current.picks).toEqual([U2, P9, U1]);
  });

  it("네 번째는 담지 않고 목록 그대로 가득 참을 알린다", () => {
    const { result } = setup();
    act(() => result.current.toggle(U1));
    act(() => result.current.toggle(U2));
    act(() => result.current.toggle(T1));
    expect(result.current.picks).toHaveLength(MAX_PICKS);

    act(() => result.current.toggle(P9));

    expect(result.current.picks).toEqual([U1, U2, T1]);
    expect(result.current.has(P9)).toBe(false);
    expect(result.current.toast?.tone).toBe("full");
    expect(result.current.toast?.text).toContain("가득 찼습니다 (3/3)");
  });

  it("같은 것을 한 렌더 안에서 두 번 눌러도 둘로 늘지 않는다(담았다 뺌)", () => {
    const { result } = setup();

    act(() => {
      result.current.toggle(U1);
      result.current.toggle(U1);
    });

    expect(result.current.picks).toEqual([]);
  });

  it("담긴 것을 다시 toggle하면 빠지고 알림이 나온다", () => {
    const { result } = setup();
    act(() => result.current.toggle(U1));
    act(() => result.current.toggle(U2));

    act(() => result.current.toggle(U1));

    expect(result.current.picks).toEqual([U2]);
    expect(result.current.toast?.text).toBe("비교 탭에서 뺐습니다 (1/3)");
  });

  it("가득 찼다가 하나 빼면 다시 담을 수 있다", () => {
    const { result } = setup();
    act(() => result.current.toggle(U1));
    act(() => result.current.toggle(U2));
    act(() => result.current.toggle(T1));
    act(() => result.current.remove(U2));

    act(() => result.current.toggle(P9));

    expect(result.current.picks).toEqual([U1, T1, P9]);
  });

  it("전체 비우기는 모두 뺀다", () => {
    const { result } = setup();
    act(() => result.current.toggle(U1));
    act(() => result.current.toggle(U2));

    act(() => result.current.clear());

    expect(result.current.picks).toEqual([]);
  });
});

describe("참조 같음 판정", () => {
  it("종류가 다르면 번호가 같아도 다른 참조다", () => {
    expect(samePick(U1, T1)).toBe(false);
    expect(samePick(U1, { kind: "user", id: 1 })).toBe(true);
  });

  it("확장 참조는 ext_id와 ref가 둘 다 같아야 같다", () => {
    const base: ComparePick = { kind: "ext", ext_id: "fake-ext", ref: "r1" };

    expect(samePick(base, { kind: "ext", ext_id: "fake-ext", ref: "r1" })).toBe(true);
    expect(samePick(base, { kind: "ext", ext_id: "fake-ext", ref: "r2" })).toBe(false);
    expect(samePick(base, { kind: "ext", ext_id: "other-ext", ref: "r1" })).toBe(false);
    expect(samePick(base, U1)).toBe(false);
    expect(samePick(U1, base)).toBe(false);
  });

  it("같은 ref의 확장 참조를 다시 담으면 빠지고, ref가 다르면 따로 담긴다", () => {
    const { result } = setup();
    const a: ComparePick = { kind: "ext", ext_id: "fake-ext", ref: "r1" };
    const b: ComparePick = { kind: "ext", ext_id: "fake-ext", ref: "r2" };

    act(() => result.current.toggle(a));
    act(() => result.current.toggle(b));
    expect(result.current.picks).toEqual([a, b]);

    act(() => result.current.toggle({ ...a }));
    expect(result.current.picks).toEqual([b]);
  });
});

describe("대기 중인 얹기", () => {
  it("꺼내면 값을 주고 두 번째부터는 null이다", () => {
    const { result } = setup();
    act(() => result.current.requestApply({ pick: P9, applyAs: "copy" }));

    expect(result.current.takePending()).toEqual({ pick: P9, applyAs: "copy" });
    expect(result.current.takePending()).toBeNull();
  });

  it("요청이 없으면 null이다", () => {
    const { result } = setup();

    expect(result.current.takePending()).toBeNull();
  });
});
