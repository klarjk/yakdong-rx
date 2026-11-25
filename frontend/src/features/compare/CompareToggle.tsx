// 목록 줄의 [비교] 단추 — 사양서 4절. 늘 보이고 Tab 순서 밖이다. 줄의 원래 동작(얹기·복사·열기)을 부르지 않는다.
import { useCompare, type ComparePick } from "./state";

export function CompareToggle({ pick, name }: { pick: ComparePick; /** 이름표 앞머리(처방명·날짜). */ name: string }) {
  const { has, toggle } = useCompare();
  const picked = has(pick);
  return (
    <button
      type="button"
      tabIndex={-1}
      aria-pressed={picked}
      aria-label={picked ? `${name} 비교에서 빼기` : `${name} 비교에 담기`}
      onClick={(event) => {
        event.stopPropagation();
        toggle(pick);
      }}
      className={
        "mr-2 h-7.5 shrink-0 cursor-pointer rounded-chip border px-2.5 text-body whitespace-nowrap " +
        (picked ? "border-ok bg-ok-soft text-ok" : "border-line-strong text-muted hover:bg-surface-soft")
      }
    >
      {picked ? "✓ 담김" : "비교"}
    </button>
  );
}
