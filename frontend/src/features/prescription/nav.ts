// 지면 칸 사이의 방향키·Enter 이동(console-look 사양서 4절 P4).
//
// 칸마다 지면 격자의 자리를 `data-nav="첫 행,끝 행,열"`로 적는다. 화면 좌표를 재지 않는다 — 지면은 통째로
// 줄고 늘어도 격자 자리는 같다.
// - ↑↓는 위아래 칸, ←→는 커서가 칸 끝에 있을 때 옆 칸, Enter는 아래 칸. 옮겨 간 칸은 내용을 전체 선택한다
//   (여러 줄 칸 제외). 여러 줄 칸에서는 첫 줄·끝 줄에서만 넘어가고 Enter는 줄바꿈이다.
// - 한글 조합 중·보조키 조합·열린 자동완성(그쪽이 먼저 받아 기본 동작을 막는다)은 건드리지 않는다.
import type { KeyboardEvent } from "react";

export type Cell = { r0: number; r1: number; c: number };
export type Direction = "up" | "down" | "left" | "right";

/** 지면의 왼쪽 표(약재)와 오른쪽 묶음을 가르는 열. 위아래 이동은 같은 쪽 칸을 먼저 찾는다. */
const RIGHT_SIDE = 7;

function parse(value: string): Cell {
  const [r0, r1, c] = value.split(",").map(Number) as [number, number, number];
  return { r0, r1, c };
}

/** `from`에서 `direction`으로 갈 칸의 번호. 없으면 -1. */
export function nextCell(cells: ReadonlyArray<Cell>, from: number, direction: Direction): number {
  const here = cells[from]!;
  let best = -1;
  let bestScore = Infinity;
  cells.forEach((cell, index) => {
    if (index === from) return;
    let score: number;
    if (direction === "up" || direction === "down") {
      const gap = direction === "up" ? here.r0 - cell.r1 : cell.r0 - here.r1;
      if (gap <= 0) return;
      const otherSide = here.c >= RIGHT_SIDE !== cell.c >= RIGHT_SIDE;
      score = (otherSide ? 100_000 : 0) + gap * 100 + Math.abs(cell.c - here.c);
    } else {
      if (cell.r0 > here.r0 || cell.r1 < here.r0) return; // 같은 줄에 걸친 칸만
      const gap = direction === "left" ? here.c - cell.c : cell.c - here.c;
      if (gap <= 0) return;
      score = gap;
    }
    if (score < bestScore) {
      bestScore = score;
      best = index;
    }
  });
  return best;
}

type Field = HTMLInputElement | HTMLTextAreaElement;

function direction(event: KeyboardEvent<HTMLElement>, field: Field): Direction | null {
  const { selectionStart: start, selectionEnd: end, value } = field;
  const multiline = field instanceof HTMLTextAreaElement;
  switch (event.key) {
    case "Enter":
      return multiline ? null : "down";
    case "ArrowUp":
      return multiline && value.slice(0, start ?? 0).includes("\n") ? null : "up";
    case "ArrowDown":
      return multiline && value.slice(end ?? 0).includes("\n") ? null : "down";
    case "ArrowLeft":
      return start === 0 && end === 0 ? "left" : null;
    case "ArrowRight":
      return start === value.length && end === value.length ? "right" : null;
    default:
      return null;
  }
}

/** 지면 전체에 한 번 거는 키 처리기. */
export function onPaperKeyDown(event: KeyboardEvent<HTMLElement>): void {
  const field = event.target;
  if (!(field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement)) return;
  if (field.dataset.nav === undefined || event.defaultPrevented) return;
  if (event.nativeEvent.isComposing || event.shiftKey || event.ctrlKey || event.altKey || event.metaKey) return;
  const to = direction(event, field);
  if (to === null) return;
  const fields = [...event.currentTarget.querySelectorAll<Field>("[data-nav]")];
  const index = nextCell(
    fields.map((each) => parse(each.dataset.nav!)),
    fields.indexOf(field),
    to,
  );
  if (index < 0) return;
  event.preventDefault();
  const target = fields[index]!;
  target.focus();
  if (target instanceof HTMLInputElement) target.select();
}
