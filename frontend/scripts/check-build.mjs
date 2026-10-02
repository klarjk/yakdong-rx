// 빌드 뒤 검사 — 운영 빌드 결과물에 개발 토큰 통로가 남지 않았는지 본다(ADR-002 4-5).
// 개발 토큰은 Vite가 내주는 모듈에 실려 같은 PC의 프로그램이 읽을 수 있다 — 설치본에는 없어야 한다.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const outDir = fileURLToPath(new URL("../../src/yakdong_rx/web", import.meta.url));
const forbidden = ["VITE_YAKDONG_DEV_TOKEN", "YAKDONG_RX_DEV_TOKEN"];

function* walk(dir) {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) yield* walk(path);
    else yield path;
  }
}

let checked = 0;
const hits = [];
for (const file of walk(outDir)) {
  if (!/\.(js|html|css|map)$/.test(file)) continue;
  checked += 1;
  const text = readFileSync(file, "utf8");
  for (const word of forbidden) if (text.includes(word)) hits.push(`${file}: ${word}`);
}

if (!statSync(join(outDir, "index.html")).isFile()) {
  console.error("빌드 결과물에 index.html이 없습니다");
  process.exit(1);
}
if (hits.length > 0) {
  console.error("운영 빌드에 개발 토큰 통로가 남았습니다:\n" + hits.join("\n"));
  process.exit(1);
}
console.log(`빌드 검사 통과 — 파일 ${checked}개에 개발 토큰 문자열 없음`);
