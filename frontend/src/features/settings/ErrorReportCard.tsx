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
  const [channelFailed, setChannelFailed] = useState<string | null>(null);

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

  // 주소는 보내지 않는다 — 서버가 쥔 창구 표에서 키로 고른다(DEV_PLAN-011 011-N7).
  const openChannel = async (key: string) => {
    setChannelFailed(null);
    try {
      const { data } = await api.POST("/api/common/error-report/channel/{key}/open", { params: { path: { key } } });
      if (data?.opened) return;
    } catch {
      // 아래 알림으로 알린다
    }
    setChannelFailed(key);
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
        {contents && contents.channels.length > 0 ? (
          <div className="flex flex-col items-start gap-2 self-stretch">
            <p className="m-0 text-small text-ink">
              <b>어디로 보내나요</b> — 아래 창구에 겪은 일을 적고, 만든 파일을 붙여 보냅니다. 단추는 브라우저로 창구를
              열 뿐이고, 글과 파일은 직접 올립니다.
            </p>
            <div className="self-stretch">
              <Notice
                tone="manual"
                title="환자 정보는 가려 주세요"
                items={[
                  "글·화면 사진·붙이는 파일에 환자 이름·차트번호·처방 내용이 들어가지 않게 해 주세요.",
                  "화면 사진은 환자 정보를 가린 뒤 올리거나, 가짜 환자로 다시 재현해 찍어 주세요.",
                ]}
              />
            </div>
            {contents.channels.map((channel) => (
              <div key={channel.key} className="flex flex-col items-start gap-1">
                <Button variant="outline" onClick={() => void openChannel(channel.key)}>
                  {channel.label} 열기
                </Button>
                <span className="text-small text-muted">
                  {channel.note} 주소: {channel.url}
                </span>
                {channelFailed === channel.key ? (
                  <div className="self-stretch">
                    <Notice
                      tone="error"
                      title="브라우저를 열지 못했습니다."
                      items={[`브라우저 주소 칸에 직접 입력해 주세요: ${channel.url}`]}
                    />
                  </div>
                ) : null}
              </div>
            ))}
          </div>
        ) : null}
      </div>
    </Card>
  );
}
