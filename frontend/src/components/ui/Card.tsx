// 카드/판 — console-look 사양서 5절. 카드 면, 그림자 없음(면 색 차이로만 구분), 제목은 13px 보조색 글씨.
import type { HTMLAttributes, ReactNode } from "react";

type Props = HTMLAttributes<HTMLElement> & {
  title?: ReactNode;
  /** 제목 오른쪽(「직접 입력 중」 표, 「직접 입력」 단추 등). */
  aside?: ReactNode;
};

export function Card({ title, aside, className = "", children, ...rest }: Props) {
  return (
    <section className={`rounded-field bg-surface px-5 py-4 ${className}`} {...rest}>
      {title || aside ? (
        <header className="mb-3 flex items-center justify-between gap-3">
          {title ? <h2 className="m-0 text-small font-normal text-muted">{title}</h2> : <span />}
          {aside}
        </header>
      ) : null}
      {children}
    </section>
  );
}

/** 카드 안 작은 묶음(설정의 계산식 한 줄) — 가라앉힌 면 상자. */
export function Inset({ className = "", ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={`rounded-chip bg-sunken px-4 py-3 ${className}`} {...rest} />;
}

/**
 * 딱지 — 12px, 모서리 6. 나무색은 출처·분류, 주의색은 「미발행」처럼 눈에 띄어야 하는 표시,
 * 강조색 없는 것(plain)은 「복용주의 그대로」처럼 알기만 하면 되는 표시. 글자가 뜻을 싣는다.
 */
export function Badge({ tone = "wood", children }: { tone?: "wood" | "warn" | "plain"; children: ReactNode }) {
  return (
    <span
      className={
        "inline-flex shrink-0 items-center rounded-chip px-2 py-[3px] text-caption whitespace-nowrap " +
        (tone === "warn" ? "bg-warn-soft text-warn" : tone === "plain" ? "bg-sunken text-muted" : "bg-wood-soft text-wood")
      }
    >
      {children}
    </span>
  );
}

/** 「직접 입력 중」 표. 색과 글자가 함께 뜻을 싣는다. */
export function ManualBadge() {
  return <Badge tone="warn">직접 입력 중</Badge>;
}
