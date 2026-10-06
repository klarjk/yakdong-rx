// 창 다리의 가져오기 고르기 — 다리가 없는 개발 실행(브라우저)과 있는 창을 가른다.
import { afterEach, describe, expect, it, vi } from "vitest";

import { canChooseImport, chooseImport } from "./bridge";

afterEach(() => {
  delete window.pywebview;
});

describe("가져오기 고르기 다리", () => {
  it("다리가 아예 없으면 쓸 수 없고 고르기는 null이다", async () => {
    expect(canChooseImport()).toBe(false);
    expect(await chooseImport("files")).toBeNull();
  });

  it("다리에 choose_import가 없으면 쓸 수 없고 고르기는 null이다", async () => {
    window.pywebview = { api: { get_token: vi.fn(), set_dirty: vi.fn() } };

    expect(canChooseImport()).toBe(false);
    expect(await chooseImport("sample")).toBeNull();
  });

  it("choose_import가 있으면 쓸 수 있고 종류를 넘기며 결과를 그대로 돌려준다", async () => {
    const choose = vi.fn().mockResolvedValue({ added: 3, error: "" });
    window.pywebview = { api: { get_token: vi.fn(), set_dirty: vi.fn(), choose_import: choose } };

    expect(canChooseImport()).toBe(true);
    expect(await chooseImport("folder")).toEqual({ added: 3, error: "" });
    expect(choose).toHaveBeenCalledWith("folder");
  });
});
