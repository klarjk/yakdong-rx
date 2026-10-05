import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { canChooseFolder, chooseFolder, getToken, resetTokenForTests, setDirty, TokenUnavailableError } from "./bridge";

function makeApi(token = "tok-1") {
  return {
    get_token: vi.fn<() => Promise<string>>().mockResolvedValue(token),
    set_dirty: vi.fn<(dirty: boolean) => Promise<void>>().mockResolvedValue(undefined),
  };
}

beforeEach(() => {
  resetTokenForTests();
  delete window.pywebview;
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.useRealTimers();
  delete window.pywebview;
  resetTokenForTests();
});

describe("getToken 운영 갈래", () => {
  beforeEach(() => {
    vi.stubEnv("DEV", false);
  });

  it("다리가 이미 있으면 get_token 결과를 바로 돌려준다", async () => {
    const api = makeApi("abc");
    window.pywebview = { api };

    await expect(getToken()).resolves.toBe("abc");
    expect(api.get_token).toHaveBeenCalledTimes(1);
  });

  it("다리가 늦게 주입되면 pywebviewready 사건을 기다렸다가 토큰을 받는다", async () => {
    const api = makeApi("late");
    const pending = getToken();

    window.pywebview = { api };
    window.dispatchEvent(new Event("pywebviewready"));

    await expect(pending).resolves.toBe("late");
  });

  it("사건이 와도 다리가 없으면 TokenUnavailableError로 거절한다", async () => {
    const pending = getToken();
    window.dispatchEvent(new Event("pywebviewready"));

    await expect(pending).rejects.toBeInstanceOf(TokenUnavailableError);
  });

  it("다리가 상한 시간 안에 나타나지 않으면 TokenUnavailableError로 거절한다", async () => {
    await expect(getToken(50)).rejects.toBeInstanceOf(TokenUnavailableError);
  });

  it("가짜 타이머로 10초 상한이 지나면 거절한다", async () => {
    vi.useFakeTimers();
    const pending = getToken();
    const assertion = expect(pending).rejects.toBeInstanceOf(TokenUnavailableError);

    await vi.advanceTimersByTimeAsync(10_000);
    await assertion;
  });

  it("get_token이 빈 문자열을 주면 거절한다", async () => {
    window.pywebview = { api: makeApi("") };

    await expect(getToken()).rejects.toBeInstanceOf(TokenUnavailableError);
  });

  it("실패한 뒤 다시 부르면 재시도된다", async () => {
    await expect(getToken(20)).rejects.toBeInstanceOf(TokenUnavailableError);

    window.pywebview = { api: makeApi("retry") };
    await expect(getToken(20)).resolves.toBe("retry");
  });

  it("한 번 얻은 토큰은 get_token을 다시 부르지 않고 재사용한다", async () => {
    const api = makeApi("once");
    window.pywebview = { api };

    const first = await getToken();
    const second = await getToken();

    expect([first, second]).toEqual(["once", "once"]);
    expect(api.get_token).toHaveBeenCalledTimes(1);
  });
});

describe("getToken 개발 갈래", () => {
  it("DEV이고 개발 토큰이 있으면 그 값을 돌려준다", async () => {
    vi.stubEnv("DEV", true);
    vi.stubEnv("VITE_YAKDONG_DEV_TOKEN", "dev-token");

    await expect(getToken()).resolves.toBe("dev-token");
  });

  it("DEV이지만 개발 토큰이 없으면 거절한다", async () => {
    vi.stubEnv("DEV", true);
    vi.stubEnv("VITE_YAKDONG_DEV_TOKEN", "");

    await expect(getToken()).rejects.toBeInstanceOf(TokenUnavailableError);
  });
});

describe("폴더 고르기", () => {
  function withChooser(result: string) {
    const choose_folder = vi.fn<() => Promise<string>>().mockResolvedValue(result);
    window.pywebview = { api: { ...makeApi(), choose_folder } };
    return choose_folder;
  }

  it("canChooseFolder는 choose_folder가 있을 때만 참이다", () => {
    expect(canChooseFolder()).toBe(false);
    window.pywebview = { api: makeApi() };
    expect(canChooseFolder()).toBe(false);
    withChooser("/x");
    expect(canChooseFolder()).toBe(true);
  });

  it("고른 경로를 그대로 돌려준다", async () => {
    withChooser("/home/hong/out");

    await expect(chooseFolder()).resolves.toBe("/home/hong/out");
  });

  it("취소(빈 문자열)면 null이다", async () => {
    withChooser("");

    await expect(chooseFolder()).resolves.toBeNull();
  });

  it("다리가 없으면 null이다", async () => {
    await expect(chooseFolder()).resolves.toBeNull();
  });
});

describe("setDirty", () => {
  it.each([true, false])("다리가 있으면 set_dirty(%s)를 부른다", (dirty) => {
    const api = makeApi();
    window.pywebview = { api };

    setDirty(dirty);

    expect(api.set_dirty).toHaveBeenCalledWith(dirty);
  });

  it("다리가 없으면 예외 없이 아무것도 하지 않는다", () => {
    expect(() => setDirty(true)).not.toThrow();
  });
});
