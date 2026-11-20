// 상단 띠·메뉴 — 사양서 2-7·2-9. 001-N18 단독 소유(ADR-002 2-5), 이후 아무도 고치지 않는다
// (상표 아이콘·구분선만 2026-11-20 원장님 지시로 더함).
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
      <span className="flex shrink-0 items-center gap-2.5 text-brand font-extrabold text-white">
        {/* 앱 아이콘(packaging/yakdong-rx-icon.png)에서 흰 선만 남긴 그림 — public에 두어 빌드가 data: 주소로 넣지 않는다(CSP img-src 'self'). */}
        <img src="/brand-mark.png" alt="" className="size-10" />
        약동
      </span>
      <span aria-hidden="true" className="h-7 w-px shrink-0 bg-white/30" />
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
