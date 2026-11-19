// 오류 보고 카드 — 확장 자리 사양서 6절(003-N10). 「설정 저장」과 무관하게 바로 동작한다.
// 「들어가는 것·들어가지 않는 것」은 서버가 파일에 쓰는 목록을 그대로 받아 보인다 — 화면에 따로 적지 않는다.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api } from "@/api/client";
import { Button, Card, Notice } from "@/components/ui";

type Result = { made: true; fileName: string } | { made: false; reason: string | null };

export function ErrorReportCard() {
  const { data: contents, isError: contentsFailed } = useQuery({
    queryKey: ["error-report"],
    queryFn: async () => {
      const { data } = await api.GET("/api/common/error-report");
      if (!data) throw new Error("error-report");
      return data;
    },
  });
  const [making, setMaking] = useState(false);
  const [result, setResult] = useState<Result | null>(null);
  const [openFailed, setOpenFailed] = useState(false);

  const make = async () => {
    setMaking(true);
    setResult(null);
    setOpenFailed(false);
    try {
      const { data, error } = await api.POST("/api/common/error-report");
      setResult(data ? { made: true, fileName: data.file_name } : { made: false, reason: error?.message ?? null });
    } catch {
      setResult({ made: false, reason: "서버에 닿지 못했습니다." });
    } finally {
      setMaking(false);
    }
  };

  const openFolder = async () => {
    try {
      const { data } = await api.POST("/api/common/error-report/folder/open");
      if (data?.opened) return;
    } catch {
      // 아래 알림으로 알린다
    }
    setOpenFailed(true);
  };

  return (
    <Card title="오류 보고">
      <div className="flex flex-col items-start gap-3">
        <p className="m-0 text-small text-muted">
          앱이 이상하게 움직였을 때 만든이에게 보낼 파일을 만듭니다. 파일은 이 컴퓨터에만 생기고, 앱이 어디로도
          보내지 않습니다.
        </p>
        {contents ? (
          <ul className="m-0 flex list-disc flex-col gap-1 pl-5 text-small text-ink">
            <li>
              <b>들어가는 것</b> — {contents.included.join(", ")}
            </li>
            <li>
              <b>들어가지 않는 것</b> — {contents.excluded.join(", ")}
            </li>
          </ul>
        ) : contentsFailed ? (
          <p className="m-0 text-small text-ink">
            안에 들어갈 것의 목록을 읽지 못했습니다. 만든 파일 첫머리에서 확인할 수 있습니다.
          </p>
        ) : null}
        <p className="m-0 text-small text-muted">
          보내기 전에 파일을 직접 열어 볼 수 있습니다. 안에 든 것의 목록이 함께 들어 있습니다.
        </p>
        <Button variant="outline" disabled={making} onClick={() => void make()}>
          {making ? "만드는 중…" : "오류 보고 파일 만들기"}
        </Button>
        {result ? (
          <div className="self-stretch">
            {result.made ? (
              <Notice
                tone="success"
                title={`만들었습니다 — ${result.fileName}`}
                action={
                  <Button variant="soft" className="bg-surface!" onClick={() => void openFolder()}>
                    폴더 열기
                  </Button>
                }
              />
            ) : (
              <Notice tone="error" title="만들지 못했습니다." items={result.reason ? [result.reason] : undefined} />
            )}
          </div>
        ) : null}
        {openFailed ? (
          <div className="self-stretch">
            <Notice tone="error" title="폴더를 열지 못했습니다." />
          </div>
        ) : null}
      </div>
    </Card>
  );
}
