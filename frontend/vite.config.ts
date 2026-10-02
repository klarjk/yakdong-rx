/// <reference types="vitest/config" />
import { fileURLToPath } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

import { devPorts } from "./scripts/ports.ts";

// 개발 포트는 E2E 포트에서 유도한다(ADR-002 2-6 #12) — 워크트리마다 다른 포트로 겹치지 않는다.
// 001-N18 소유, 노드는 고치지 않는다.
const { vite: vitePort, server: serverPort } = devPorts();

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  build: {
    // 서버가 패키지 안의 이 폴더를 내준다(ADR-002 6-3). 설치본 묶음에 그대로 실린다.
    outDir: "../src/yakdong_rx/web",
    emptyOutDir: true,
  },
  server: {
    // `localhost`는 맥에서 `::1`로 풀려 서버의 Host 허용목록과 어긋날 수 있다(ADR-002 4-4).
    host: "127.0.0.1",
    port: vitePort,
    strictPort: true,
    proxy: {
      // changeOrigin을 켜면 Host가 서버 포트로 바뀌어 헤더 없는 쓰기가 출처 검사에서 막힌다.
      "/api": { target: `http://127.0.0.1:${serverPort}`, changeOrigin: false },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
