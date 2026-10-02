// 개발 실행 — 서버와 Vite를 함께 띄운다. `npm run dev`가 부른다(Node 24의 타입 지우기로 바로 돈다).
//
// 토큰을 하나 만들어 서버에는 YAKDONG_RX_DEV_TOKEN, Vite에는 VITE_YAKDONG_DEV_TOKEN으로 넘긴다
// (ADR-002 4-5). 개발 토큰은 Vite가 내주는 모듈에 실려 같은 PC의 프로그램이 읽을 수 있다 —
// 개발 실행 한정의 잔존 단점이다. 실제 진료 자료가 든 자료 폴더로 개발 실행을 돌리지 않는다.
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";

import { createServer } from "vite";

import { devPorts } from "./ports.ts";

const ports = devPorts();
const token = randomBytes(32).toString("base64url");

const server = spawn(
  "uv",
  ["run", "--project", "..", "python", "-m", "yakdong_rx.dev", "--port", String(ports.server)],
  { stdio: "inherit", env: { ...process.env, YAKDONG_RX_DEV_TOKEN: token }, shell: process.platform === "win32" },
);

process.env.VITE_YAKDONG_DEV_TOKEN = token;
const vite = await createServer();
await vite.listen();
vite.printUrls();
console.log(`서버 http://127.0.0.1:${ports.server} — 브라우저로 위의 Vite 주소를 여세요.`);

function shutdown(code: number) {
  server.kill();
  void vite.close().then(() => process.exit(code));
}
server.on("exit", (code) => shutdown(code ?? 1));
process.on("SIGINT", () => shutdown(0));
process.on("SIGTERM", () => shutdown(0));
