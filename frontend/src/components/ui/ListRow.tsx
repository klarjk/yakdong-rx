// 목록 줄 — console-look 사양서 5절. 높이 52, 왼쪽 고정폭 보조 글씨 + 본문 글씨, 올리면 선 색 면.
// 줄 자체가 단추다. 지우기 류(RowAction)는 줄 오른쪽에 두고 Tab 순서에서 뺀다 — 줄에 올리거나 포커스가 갔을 때만 보인다.
import type { ButtonHTMLAttributes, ReactNode } from "react";

type RowProps = Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children"> & {
  /** 왼쪽 고정폭 글씨(날짜·차트번호). 서버가 준 문자열 그대로다. */
  lead?: ReactNode;
  /** 본문 글씨(처방명·이름). 길면 한 줄에서 줄인다. */
  children: ReactNode;
  /** 본문 뒤 딱지 등. */
  trailing?: ReactNode;
  /** 줄 오른쪽 끝의 지우기 류 — RowAction을 넘긴다. */
  action?: ReactNode;
};

export function ListRow({ lead, children, trailing, action, className = "", type = "button", ...rest }: RowProps) {
  return (
    <div className={`group flex shrink-0 items-center ${className}`}>
      <button
        type={type}
        className={
          "flex h-13 min-w-0 flex-1 cursor-pointer items-center gap-3.5 rounded-chip px-3.5 text-left " +
          "enabled:hover:bg-surface-soft disabled:cursor-default disabled:opacity-50"
        }
        {...rest}
      >
        {lead ? <span className="shrink-0 font-mono text-strong text-muted">{lead}</span> : null}
        <span className="min-w-0 flex-1 truncate text-strong text-ink">{children}</span>
        {trailing}
      </button>
      {action}
    </div>
  );
}

/** 줄 오른쪽의 지우기 류 단추. Tab 순서 밖이고, 줄에 올렸을 때만 보인다. */
export function RowAction({ className = "", type = "button", ...rest }: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type={type}
      tabIndex={-1}
      className={
        "mr-2 shrink-0 cursor-pointer rounded-chip px-2.5 py-1.5 text-body text-muted opacity-0 " +
        "group-hover:opacity-100 focus:opacity-100 hover:bg-danger-soft hover:text-danger " +
        className
      }
      {...rest}
    />
  );
}
