// 설치본 자동 확인(003-N9)의 받침 — 설치된 앱을 띄워 붙고, 캡처를 남기고, 파일 고르기 창에 답한다.
//
// 붙는 길: WebView2는 환경 변수 `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS`의 인자를 앱이 준 인자 뒤에 덧붙인다
// (Microsoft WebView2 문서). 거기에 원격 디버깅 포트를 실어 띄우고 Playwright가 그 포트(CDP)에 붙는다 —
// 본체 코드는 고치지 않는다. 화면은 진짜 창 다리로 토큰을 받는 설치본 그대로다.
import { execFile, spawn } from "node:child_process";
import { createServer } from "node:net";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

import { chromium, type Browser, type Page } from "@playwright/test";

const run = promisify(execFile);
const script = (name: string) => fileURLToPath(new URL(`./${name}`, import.meta.url));

/** 실행 파일 이름(확장자 없이). 파일 고르기 창과 종료 확인이 이 이름의 프로세스를 찾는다. */
export const PROCESS_NAME = "yakdong-rx";

export function requireEnv(name: string): string {
  const value = process.env[name];
  if (!value) throw new Error(`${name}이 없습니다 — 윈도우 빌드 워크플로가 정한다`);
  return value;
}

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** `check`가 값을 줄 때까지 기다린다. 끝내 못 받으면 `what`을 실어 던진다. */
async function until<T>(what: string, seconds: number, check: () => Promise<T | undefined>): Promise<T> {
  const deadline = Date.now() + seconds * 1000;
  let last = "";
  for (;;) {
    const value = await check().catch((error: Error & { cause?: { code?: string } }) => {
      last = ` (마지막 오류: ${error.cause?.code ?? error.message})`;
      return undefined;
    });
    if (value !== undefined) return value;
    if (Date.now() >= deadline) throw new Error(`${what} — ${seconds}초 안에 되지 않았습니다${last}`);
    await sleep(500);
  }
}

function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = createServer();
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      server.close(() => (address && typeof address === "object" ? resolve(address.port) : reject(new Error("포트 없음"))));
    });
  });
}

/** 설치된 앱을 띄우고 그 화면에 붙는다. 첫 실행은 WebView2 준비까지 걸려 넉넉히 기다린다. */
export async function launchInstalled(exe: string): Promise<{ browser: Browser; page: Page }> {
  // 아래 정책 값은 기계 전체의 WebView2 앱에 디버깅 포트를 건다 — 일회용 빌드 기계 밖에서는 돌리지 않는다.
  if (process.env.GITHUB_ACTIONS !== "true") throw new Error("설치본 확인은 GitHub 윈도우 빌드 기계에서만 돈다");
  const port = await freePort();
  const debugging = `--remote-debugging-port=${port}`;
  // 빌드 기계는 관리자 권한으로 돈다. WebView2는 150판부터 관리자 권한 프로세스에서 환경 변수와 사용자 영역(HKCU)
  // 정책 값을 일부러 무시하고(WebView2Feedback #5640, "by design"), 기계 영역(HKLM) 정책 값만 받는다 — 윈도우
  // 1·2회차 실행에서 실측. 그래서 같은 인자를 HKLM 정책으로도 준다. 값 자리는 문서의 꼴(실행 파일 이름별)과
  // 위 이슈의 꼴 둘 다 쓴다. 일회용 빌드 기계라 남는 것이 없다.
  const policy = "HKLM\\Software\\Policies\\Microsoft\\Edge\\WebView2";
  await run("reg", ["add", `${policy}\\AdditionalBrowserArguments`, "/v", `${PROCESS_NAME}.exe`, "/t", "REG_SZ", "/d", debugging, "/f"]);
  await run("reg", ["add", policy, "/v", "AdditionalBrowserArguments", "/t", "REG_SZ", "/d", debugging, "/f"]);
  const child = spawn(exe, [], {
    detached: true,
    stdio: "ignore",
    env: { ...process.env, WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: debugging },
  });
  child.unref();

  const endpoint = `http://127.0.0.1:${port}`;
  await until("앱 창의 디버깅 포트가 열리기", 90, async () => {
    const response = await fetch(`${endpoint}/json/version`);
    return response.ok ? true : undefined;
  }).catch(async (error: Error) => {
    const seen = await run("powershell.exe", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script("diagnose.ps1")])
      .then(({ stdout }) => stdout)
      .catch(() => "(진단 실패)");
    throw new Error(`${error.message}\n요청한 포트 ${port}\n${seen}`);
  });
  const browser = await chromium.connectOverCDP(endpoint);
  // 앱 창은 사생활 모드라 기본 묶음 밖에 있을 수 있다 — 모든 묶음에서 자기 서버 주소의 쪽을 찾는다.
  const pages = () => browser.contexts().flatMap((context) => context.pages());
  const page = await until("앱 화면 찾기", 60, async () =>
    pages().find((candidate) => candidate.url().startsWith("http://127.0.0.1:")),
  ).catch((error: Error) => {
    // 못 찾았으면 무엇이 보였는지 남긴다 — 사생활 모드 창이 잡히지 않는 경우를 가려내는 단서다.
    throw new Error(`${error.message} (보인 쪽: ${pages().map((seen) => seen.url()).join(", ") || "없음"})`);
  });
  return { browser, page };
}

/** 단계별 캡처를 번호 붙여 남긴다. `page`는 화면 내용만, `desktop`은 창 틀·운영체제 창까지 담는다. */
export class Shots {
  private count = 0;
  private readonly dir: string;

  constructor(dir: string) {
    this.dir = dir;
  }

  private next(name: string): string {
    this.count += 1;
    return join(this.dir, `${String(this.count).padStart(2, "0")}-${name}.png`);
  }

  async page(page: Page, name: string): Promise<void> {
    await page.screenshot({ path: this.next(name) });
  }

  async desktop(name: string): Promise<void> {
    await run("powershell.exe", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script("screen.ps1"), "-OutFile", this.next(name)]);
  }
}

/** 떠 있는 파일 고르기 창에 `filePath`를 넣고 연다. 창이 안 뜨거나 안 닫히면 그 사유를 실어 던진다. */
export async function answerFileDialog(filePath: string): Promise<void> {
  const args = ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script("file-dialog.ps1")];
  try {
    await run("powershell.exe", [...args, "-ProcessName", PROCESS_NAME, "-FilePath", filePath], { timeout: 90_000 });
  } catch (error) {
    const { stdout = "", stderr = "" } = error as { stdout?: string; stderr?: string };
    throw new Error(`파일 고르기 창을 조작하지 못했습니다\n${stdout}\n${stderr}`);
  }
}

/** 연결 프로그램이 없는 파일을 열 때 윈도우가 띄우는 "앱 고르기" 창을 닫는다. 없으면 아무 일도 없다. */
export async function dismissOpenWith(): Promise<void> {
  await run("taskkill", ["/F", "/IM", "OpenWith.exe"]).catch(() => undefined);
}

async function running(): Promise<boolean> {
  const { stdout } = await run("tasklist", ["/FI", `IMAGENAME eq ${PROCESS_NAME}.exe`, "/NH"]);
  return stdout.toLowerCase().includes(`${PROCESS_NAME}.exe`);
}

/** 창 닫기 요청(강제 종료가 아니다)을 보내고 앱이 스스로 끝나기를 기다린다 — 종료 순서(종료 백업)가 돈다. */
export async function closeGracefully(): Promise<void> {
  await run("taskkill", ["/IM", `${PROCESS_NAME}.exe`]);
  await until("앱이 스스로 끝나기", 60, async () => ((await running()) ? undefined : true));
}

/** 뒷정리 — 남아 있으면 강제로 끝낸다. 확인이 실패해도 빌드 기계에 창이 남지 않게 한다. */
export async function killIfRunning(): Promise<void> {
  if (await running()) await run("taskkill", ["/F", "/IM", `${PROCESS_NAME}.exe`]).catch(() => undefined);
}
