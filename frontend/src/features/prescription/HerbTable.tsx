// 약재 표 카드 — 사양서 3-1. 줄마다 약재 이름 | 수치 | 돈수 | 그램 미리보기 | 지우기.
// 끝에 빈 줄 하나가 늘 있어 바로 칠 수 있다. 그램·돈수 합·약재총량은 서버 미리보기 글자다.
//
// 수치(processing) 칸은 사양서 3-1에 없다 — DB·발행·처방 서식 얹기에 있는 값이라 칸이 없으면 보이지 않는
// 값이 저장·발행된다(노드 결과에 사양서 이탈로 보고).
import { useQuery } from "@tanstack/react-query";
import type { Dispatch } from "react";

import { api } from "@/api/client";
import { Button, Card, PreviewNumber, SuggestField, TextField } from "@/components/ui";
import type { PrescriptionDraft } from "@/contracts/formula";

import type { Action } from "./draft";
import type { PreviewOut } from "./usePreview";

const ROW_FIELD = "h-10 border-line-strong focus:border-field-border";

function HerbName({ index, value, dispatch }: { index: number; value: string; dispatch: Dispatch<Action> }) {
  const { data } = useQuery({
    queryKey: ["prescription", "herbs", value],
    queryFn: async () => {
      const { data } = await api.GET("/api/prescription/herbs", { params: { query: { q: value } } });
      return data?.names ?? [];
    },
    enabled: value !== "",
    staleTime: 30_000,
  });
  return (
    <SuggestField
      label={`약재 ${index + 1} 이름`}
      hideLabel
      value={value}
      suggestions={data ?? []}
      onChange={(next) => dispatch({ type: "item", index, field: "herb_name", value: next })}
      className="min-w-0 flex-1"
      inputClassName={ROW_FIELD}
    />
  );
}

export function HerbTable({
  draft,
  preview,
  pending,
  dispatch,
  fill = false,
}: {
  draft: PrescriptionDraft;
  preview: PreviewOut | null;
  pending: boolean;
  dispatch: Dispatch<Action>;
  /** 카드가 칸의 남는 높이를 다 쓰고, 표 아래 남는 자리에 옅은 줄 장식을 그린다(확장 사양서 2-5). */
  fill?: boolean;
}) {
  // 끝의 빈 줄은 화면에만 있다. 거기 치면 실제 줄이 된다.
  const rows = [...draft.items, { herb_name: "", processing: "", don: "" }];
  const lastIndex = rows.length - 1;
  const focusBlankRow = () =>
    document.querySelector<HTMLInputElement>(`[data-herb-row="${lastIndex}"] input`)?.focus();

  return (
    <Card className={`flex min-h-0 flex-col ${fill ? "flex-1" : ""}`} aria-label="약재">
      <div className="flex gap-3 border-b border-line pb-2 text-caption text-muted" aria-hidden="true">
        <span className="flex-1">약재</span>
        <span className="w-24">수치</span>
        <span className="w-30 text-right">돈수</span>
        <span className="w-37.5 text-right">그램</span>
        <span className="w-10" />
      </div>
      <ol className={`m-0 min-h-0 list-none overflow-auto p-0 ${fill ? "flex-initial" : "flex-1"}`}>
        {rows.map((item, index) => (
          <li
            key={index}
            data-herb-row={index}
            className="flex h-11.5 items-center gap-3 border-b border-line"
          >
            <HerbName index={index} value={item.herb_name} dispatch={dispatch} />
            <TextField
              label={`약재 ${index + 1} 수치`}
              hideLabel
              value={item.processing}
              onChange={(value) => dispatch({ type: "item", index, field: "processing", value })}
              className="w-24"
              inputClassName={ROW_FIELD}
            />
            <TextField
              label={`약재 ${index + 1} 돈수`}
              hideLabel
              numeric
              value={item.don}
              onChange={(value) => dispatch({ type: "item", index, field: "don", value })}
              className="w-30"
              inputClassName={ROW_FIELD}
            />
            <span className="w-37.5 text-right">
              {index < lastIndex ? (
                <PreviewNumber value={preview?.grams[index] ?? null} unit="g" pending={pending} />
              ) : null}
            </span>
            <span className="w-10">
              {index < lastIndex ? (
                <Button
                  variant="icon"
                  aria-label={`약재 ${index + 1} 줄 지우기`}
                  onClick={() => dispatch({ type: "removeItem", index })}
                >
                  <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
                    <path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" strokeWidth="1.75" fill="none" />
                  </svg>
                </Button>
              ) : null}
            </span>
          </li>
        ))}
      </ol>
      <div className="mt-2 flex items-center gap-6 border-t-2 border-ink pt-3">
        <Button variant="soft" onClick={focusBlankRow}>
          + 약재 추가
        </Button>
        <span className="ml-auto text-body text-muted">
          돈수 합 <PreviewNumber value={preview?.don_sum ?? null} pending={pending} />
        </span>
        <span className="text-body text-muted">
          약재총량{" "}
          <PreviewNumber
            value={preview?.total_herb_g ?? null}
            unit="g"
            pending={pending}
            emphasis="total"
          />
        </span>
      </div>
      {fill ? (
        // 빈 자리 장식 — 요소 하나의 배경. 글자·단추 모양이 없고 포인터를 받지 않는다.
        <div
          aria-hidden="true"
          data-testid="herb-filler"
          className="pointer-events-none mt-2 min-h-0 flex-1"
          style={{
            backgroundImage:
              "repeating-linear-gradient(to bottom, transparent 0 45px, var(--color-line) 45px 46px)",
            maskImage: "linear-gradient(to bottom, #000, transparent 92%)",
          }}
        />
      ) : null}
    </Card>
  );
}
