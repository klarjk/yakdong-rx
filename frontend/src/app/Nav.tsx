// 상단 띠·메뉴 — 사양서 2-7·2-9. 001-N18 단독 소유(ADR-002 2-5), 이후 아무도 고치지 않는다.
import { NavLink } from "react-router";

import { ExtActions } from "@/features/ext/ExtActions";

import { useEditStatus } from "./session";

export const NAV_ITEMS = [
  { to: "/prescription", label: "처방전", end: true },
  { to: "/prescription/deleted", label: "되돌리기", end: true },
  { to: "/patients", label: "불러오기", end: true },
  { to: "/settings", label: "설정", end: true },
] as const;

export function Nav() {
  const { status } = useEditStatus();
  return (
    <header className="flex h-18 shrink-0 items-center gap-6 bg-primary px-7 py-3.5">
      <span className="shrink-0 text-brand font-extrabold text-white">약동</span>
      <nav aria-label="메뉴" className="flex gap-1">
        {NAV_ITEMS.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) =>
              "flex h-11 items-center rounded-pill px-5 text-strong no-underline " +
              (isActive ? "bg-surface font-bold text-ink" : "font-normal text-on-primary-muted")
            }
          >
            {item.label}
          </NavLink>
        ))}
      </nav>
      <div className="ml-auto flex min-w-0 items-center gap-3.5">
        <ExtActions divider={status.kind !== "none"} />
        <EditStatusBadge />
      </div>
    </header>
  );
}

function EditStatusBadge() {
  const { status } = useEditStatus();
  if (status.kind === "none") return null;
  if (status.kind === "dirty") {
    return (
      <span className="flex items-center gap-2 text-small font-bold text-white">
        <span aria-hidden="true" className="size-2.5 rounded-pill bg-warn-dot" />
        저장 전
      </span>
    );
  }
  return <span className="text-small font-bold text-white">저장됨 {status.at}</span>;
}
