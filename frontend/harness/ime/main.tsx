// 한글 입력기 시험대 — 공통 부품(입력칸·자동완성 칸)을 화면 밖에서 띄운다. 운영 빌드에 실리지 않는다
// (Vite 빌드 입력은 frontend/index.html 하나다). `npm run test:ime`가 쓴다.
import { CSPProvider } from "@base-ui/react/csp-provider";
import { useState } from "react";
import { createRoot } from "react-dom/client";

import { SuggestField, TextField } from "@/components/ui";
import "@/styles/index.css";

const CANDIDATES = ["감초", "감국", "건강"];

function Harness() {
  const [text, setText] = useState("");
  const [herb, setHerb] = useState("");
  return (
    <div className="grid w-100 gap-4 p-5">
      <TextField label="처방명" value={text} onChange={setText} />
      <SuggestField label="약재" value={herb} onChange={setHerb} suggestions={herb ? CANDIDATES : []} />
      <output id="text">{text}</output>
      <output id="herb">{herb}</output>
    </div>
  );
}

const root = document.getElementById("root");
if (root === null) throw new Error("#root가 없습니다");
createRoot(root).render(
  <CSPProvider disableStyleElements>
    <Harness />
  </CSPProvider>,
);
