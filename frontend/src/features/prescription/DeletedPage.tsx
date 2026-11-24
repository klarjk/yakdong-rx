// 되돌리기 화면(`#/prescription/deleted`) — 진입 파일. 001-N7이 채운다. 파일 이름·기본 내보내기를 바꾸지 않는다.
//
// 사양서 3-2. 영영 지우는 기능은 없다 — 지우기는 되살릴 수 있는 표시다. 되살리기는 서버 응답 뒤에 그 줄을
// 없앤다(ADR-002 3-7).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { api } from "@/api/client";
import { Button, Card, Notice, type NoticeTone } from "@/components/ui";

export default function DeletedPage() {
  const queryClient = useQueryClient();
  const [busyId, setBusyId] = useState<number | null>(null);
  const [notice, setNotice] = useState<{ tone: NoticeTone; title: string; items?: string[] } | null>(
    null,
  );
  const { data, isError } = useQuery({
    queryKey: ["prescription", "deleted"],
    queryFn: async () => {
      const { data } = await api.GET("/api/prescription/deleted");
      if (!data) throw new Error("deleted");
      return data;
    },
  });

  const restore = async (id: number) => {
    setBusyId(id);
    setNotice(null);
    try {
      const { data: done, error } = await api.POST("/api/prescription/{prescription_id}/restore", {
        params: { path: { prescription_id: id } },
      });
      if (done) {
        await queryClient.invalidateQueries({ queryKey: ["prescription"] });
        setNotice({ tone: "success", title: "되살렸습니다" });
      } else {
        setNotice({
          tone: "error",
          title: "되살리지 못했습니다.",
          items: error && "message" in error ? [error.message] : [],
        });
      }
    } catch {
      setNotice({ tone: "error", title: "되살리지 못했습니다.", items: ["서버에 닿지 못했습니다."] });
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section aria-labelledby="deleted-title" className="flex flex-col gap-4 px-7 py-6">
      <header className="flex items-start justify-between gap-4">
        <div>
          <h1 id="deleted-title" className="m-0 text-title font-bold">
            지운 처방
          </h1>
          <p className="m-0 mt-1 text-body text-muted">
            되살리면 처방 목록으로 돌아옵니다. 영영 지우는 기능은 없습니다.
          </p>
        </div>
        {/* 이 화면은 메뉴에 없다 — 처방전 화면의 「삭제한 처방」 링크로 오고 이 링크로 돌아간다. 모양은 글자 단추. */}
        <Link
          to="/prescription"
          className="inline-flex h-9 shrink-0 items-center rounded-chip bg-surface-soft px-3.5 text-body whitespace-nowrap text-muted no-underline hover:bg-line-strong"
        >
          처방전으로
        </Link>
      </header>
      {notice ? <Notice tone={notice.tone} title={notice.title} items={notice.items} /> : null}
      {isError ? <Notice tone="error" title="지운 처방 목록을 읽지 못했습니다." /> : null}
      {data ? (
        <Card>
          {data.entries.length === 0 ? (
            <p className="m-0 py-10 text-center text-body text-muted">지운 처방이 없습니다.</p>
          ) : (
            <table className="w-full border-separate border-spacing-0 text-strong">
              <thead>
                <tr className="text-left text-caption text-muted">
                  <th className="py-2 pl-3.5 font-normal">지운 날짜</th>
                  <th className="py-2 font-normal">처방일</th>
                  <th className="py-2 font-normal">차트번호</th>
                  <th className="py-2 font-normal">이름</th>
                  <th className="py-2 font-normal">처방명</th>
                  <th className="py-2">
                    <span className="sr-only">되살리기</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {data.entries.map((entry) => (
                  <tr key={entry.id} className="h-13 hover:bg-surface-soft">
                    <td className="rounded-l-chip pl-3.5 font-mono text-muted">{entry.deleted_at.replace("T", " ").slice(0, 16)}</td>
                    <td className="font-mono text-muted">{entry.date}</td>
                    <td className="font-mono text-muted">{entry.patient_no}</td>
                    <td>{entry.patient_name}</td>
                    <td>{entry.formula_name}</td>
                    <td className="rounded-r-chip pr-2 text-right">
                      <Button
                        variant="soft"
                        disabled={busyId !== null}
                        aria-label={`${entry.date} ${entry.patient_name} 처방 되살리기`}
                        onClick={() => void restore(entry.id)}
                      >
                        되살리기
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {data.total > data.entries.length ? (
            <p className="m-0 mt-3 text-small text-muted">
              최근 {data.entries.length}건만 보입니다(모두 {data.total}건).
            </p>
          ) : null}
        </Card>
      ) : null}
    </section>
  );
}
