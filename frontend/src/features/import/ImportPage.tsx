// 엑셀 처방전 가져오기(`#/settings/import`) — 진입 파일. 002-N5가 채운다(ADR-003 §10).
//
// 한 페이지 두 단계: 샘플로 칸 맞추기·샘플 템플릿 저장 → 나머지 파일 넣기·미리보기·가져오기·결과.
// 저장된 템플릿이 있으면 둘째 단계로 바로 갈 수 있다. 파일 경로는 화면에 오지 않는다 — 서버 목록의
// 번호와 표시 이름만 본다. 화면은 값을 해석·검증하지 않고 서버가 준 문장을 그대로 보인다.
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";

import { api } from "@/api/client";
import { Button, Notice } from "@/components/ui";

import { SampleStep, type TemplateOut } from "./SampleStep";
import { SourcesStep } from "./SourcesStep";

export default function ImportPage() {
  const navigate = useNavigate();
  const [template, setTemplate] = useState<TemplateOut | null>(null);
  const [broken, setBroken] = useState(false);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");

  // 페이지가 열릴 때 서버의 가져오기 목록을 비운다(ADR-003 3-1).
  useEffect(() => {
    let alive = true;
    api
      .POST("/api/import/session")
      .then(({ data }) => {
        if (!alive) return;
        if (!data) return setState("error");
        setTemplate(data.template ?? null);
        setBroken(data.template_broken);
        setState("ready");
      })
      .catch(() => alive && setState("error"));
    return () => {
      alive = false;
    };
  }, []);

  return (
    <section aria-labelledby="import-title" className="flex flex-col gap-4 px-7 py-6">
      <header className="flex items-start justify-between gap-4">
        <div>
          <h1 id="import-title" className="m-0 text-page font-extrabold">
            엑셀 처방전 가져오기
          </h1>
          <p className="m-0 mt-1 text-body text-muted">
            처방마다 엑셀 파일 하나로 보관하던 옛 처방을 옮깁니다. 가져오기 직전에 처방 DB를 자동으로 백업합니다.
          </p>
        </div>
        <Button variant="round" onClick={() => void navigate("/settings")}>
          설정으로
        </Button>
      </header>

      {state === "error" ? <Notice tone="error" title="가져오기 화면을 열지 못했습니다. 잠시 뒤 다시 해 주세요." /> : null}
      {state === "ready" ? (
        <>
          {broken ? (
            <Notice tone="error" title="저장된 샘플 템플릿을 읽지 못했습니다. 샘플로 템플릿을 다시 만들어 주세요." />
          ) : template ? (
            <Notice
              tone="info"
              title="저장된 샘플 템플릿이 있습니다. 서식이 같으면 바로 2단계로 가세요."
            />
          ) : null}
          <SampleStep onSaved={setTemplate} />
          <SourcesStep enabled={template !== null} />
        </>
      ) : null}
    </section>
  );
}
