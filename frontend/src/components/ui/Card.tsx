// 카드 — 사양서 2-6. 흰 바탕, 테두리 없음, 그림자는 카드 그림자 하나.
import type { HTMLAttributes, ReactNode } from "react";

type Props = HTMLAttributes<HTMLElement> & {
  title?: ReactNode;
  /** 제목 오른쪽(「직접 입력 중」 표, 「직접 입력」 단추 등). */
  aside?: ReactNode;
};

export function Card({ title, aside, className = "", children, ...rest }: Props) {
  return (
    <section className={`rounded-card bg-surface shadow-card px-6 py-5 ${className}`} {...rest}>
      {title || aside ? (
        <header className="mb-3 flex items-center justify-between gap-3">
          {title ? <h2 className="m-0 text-strong font-extrabold">{title}</h2> : <span />}
          {aside}
        </header>
      ) : null}
      {children}
    </section>
  );
}

/** 카드 안 작은 묶음(설정의 계산식 한 줄) — 바탕색 상자. */
export function Inset({ className = "", ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={`rounded-option bg-bg px-4 py-3 ${className}`} {...rest} />;
}

/** 「직접 입력 중」 표(사양서 2-8). 색과 글자가 함께 뜻을 싣는다. */
export function ManualBadge() {
  return (
    <span className="inline-flex h-7 items-center rounded-pill bg-manual-soft px-3 text-caption font-bold text-manual-ink">
      직접 입력 중
    </span>
  );
}
