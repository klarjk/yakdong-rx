// 알림 줄 — 사양서 2-10(저장·발행 결과)·2-11(막는 사유 목록)·2-13(새 자료 폴더 띠).
// 실패 셋은 서로 다른 문장으로 구분한다. 색은 언제나 글자와 함께 뜻을 싣는다.
import type { ReactNode } from "react";

export type NoticeTone =
  | "error" // 저장 실패·발행 실패·막는 사유
  | "manual" // 발행 성공·열기 실패
  | "success" // 발행 성공·되살림
  | "info"; // 새 자료 폴더 띠

const tones: Record<NoticeTone, string> = {
  error: "bg-danger-soft text-danger",
  manual: "bg-manual-soft text-manual-ink",
  success: "bg-surface-soft text-primary",
  info: "bg-surface-soft text-ink",
};

export function Notice({
  tone,
  title,
  items,
  action,
}: {
  tone: NoticeTone;
  title: ReactNode;
  /** 사유 문장 목록(•, 14px). 서버가 준 문장을 그대로 보인다. */
  items?: ReadonlyArray<string>;
  /** 오른쪽 약한 단추(「발행 폴더 열기」 등). */
  action?: ReactNode;
}) {
  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={`flex items-start justify-between gap-3 rounded-field px-4 py-3 ${tones[tone]}`}
    >
      <div className="flex flex-col gap-1">
        <span className="text-body font-bold">{title}</span>
        {items && items.length > 0 ? (
          <ul className="m-0 list-disc pl-5 text-small">
            {items.map((item, index) => (
              <li key={index}>{item}</li>
            ))}
          </ul>
        ) : null}
      </div>
      {action}
    </div>
  );
}
