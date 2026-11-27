// 상단 띠·메뉴 — console-look 사양서 3-1. 왼쪽부터 앱 아이콘 · 앱 이름 · 메뉴 · 빈 자리 · 편집 상태 딱지.
// 상태 점 자리에 약탕기 아이콘을 둔다(2026-11-24 원장님 — 개편 전 화면처럼).
// 되돌리기 화면(/prescription/deleted)은 메뉴에 없다 — 처방전 화면의 「삭제한 처방」 링크로 간다(경로는 routes.tsx에 남아 있다).
// 「비교」 옆의 담긴 수 딱지와 담기 알림은 ADR-005 결정 7이 더했다(사양서 3절). 담긴 것이 없으면 딱지를 숨긴다(2026-11-27 원장님).
import { NavLink } from "react-router";

import { MAX_PICKS, useCompare } from "@/features/compare/state";

import { useEditStatus } from "./session";

export const NAV_ITEMS = [
  { to: "/prescription", label: "처방전", end: true },
  { to: "/compare", label: "비교", end: true },
  { to: "/patients", label: "불러오기", end: true },
  { to: "/settings", label: "설정", end: true },
] as const;

export function Nav() {
  const { picks } = useCompare();
  return (
    <header className="flex h-12 shrink-0 items-center gap-3.5 bg-ok-soft px-5 text-ok">
      {/* 앱 아이콘(packaging/yakdong-rx-icon.png)에서 흰 선만 남긴 그림 — public에 두어 빌드가 data: 주소로 넣지 않는다(CSP img-src 'self'). */}
      <img src="/brand-mark.png" alt="" className="size-8 shrink-0" />
      <span className="shrink-0 text-strong font-medium">약동</span>
      <nav aria-label="메뉴" className="flex gap-0.5">
        {NAV_ITEMS.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            aria-label={item.to === "/compare" && picks.length > 0 ? `비교, ${MAX_PICKS}개 중 ${picks.length}개 담김` : undefined}
            className={({ isActive }) =>
              "rounded-chip border px-2.5 py-0.5 text-body text-ok no-underline " +
              (isActive ? "border-current font-bold" : "border-transparent font-normal opacity-70")
            }
          >
            {item.to === "/compare" && picks.length > 0 ? (
              <>
                {item.label}
                <span className="ml-1 rounded-chip bg-primary px-1.5 py-px font-mono text-caption font-bold text-on-primary">
                  {picks.length}/{MAX_PICKS}
                </span>
              </>
            ) : (
              item.label
            )}
          </NavLink>
        ))}
      </nav>
      <CompareToastLine />
      <div className="ml-auto flex min-w-0 items-center gap-3.5">
        <EditStatusBadge />
      </div>
    </header>
  );
}

/** 띠 안 알림 — 메뉴 오른쪽 한 줄(사양서 3절). 자리를 늘 잡아 두어 뜨고 사라져도 배치가 움직이지 않는다. */
function CompareToastLine() {
  const { toast } = useCompare();
  const look =
    toast?.tone === "full"
      ? "bg-warn-soft text-warn"
      : toast?.tone === "removed"
        ? "bg-surface-soft text-ink"
        : "bg-bg text-ok";
  return (
    <div role="status" className="flex h-8 min-w-0 items-center">
      {toast ? (
        <span key={toast.seq} className={`truncate rounded-chip px-3 py-1 text-body ${look}`}>
          {toast.text}
        </span>
      ) : null}
    </div>
  );
}

function EditStatusBadge() {
  const { status } = useEditStatus();
  if (status.kind === "none") return null;
  if (status.kind === "dirty") {
    return (
      <span className="shrink-0 rounded-chip bg-danger px-2 py-[3px] text-caption font-bold tracking-[.04em] text-danger-soft">
        저장 전
      </span>
    );
  }
  return <span className="shrink-0 font-mono text-body text-muted">저장됨 {status.at}</span>;
}
