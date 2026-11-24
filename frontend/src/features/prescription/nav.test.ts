// 지면 칸 사이의 방향키·Enter 이동(console-look 사양서 4절 P4) — 격자 자리 계산과 키 처리기.
import { fireEvent, render, screen } from "@testing-library/react";
import { createElement } from "react";
import { describe, expect, it } from "vitest";

import { nextCell, onPaperKeyDown, type Cell } from "./nav";

// 지면의 실제 칸 배치(Paper.tsx의 data-nav)를 줄인 것 — 약재 5~34행(3·4·5열)과 오른쪽 묶음.
const ITEM_ROWS = Array.from({ length: 30 }, (_, i) => i + 5);
const CELLS: Cell[] = [
  { r0: 1, r1: 1, c: 7 }, // 0 처방일
  { r0: 3, r1: 3, c: 2 }, // 1 참고
  { r0: 3, r1: 3, c: 7 }, // 2 처방명
  ...ITEM_ROWS.flatMap((row) => [3, 4, 5].map((c) => ({ r0: row, r1: row, c }))), // 3.. 약재 줄
  { r0: 12, r1: 14, c: 8 }, // 기타주의
  { r0: 17, r1: 22, c: 7 }, // 메모
  { r0: 24, r1: 24, c: 8 }, // 첩수
  { r0: 25, r1: 25, c: 8 }, // 용량
  { r0: 34, r1: 34, c: 8 }, // 환산 1돈
  { r0: 35, r1: 35, c: 6 }, // 금액
];
const item = (row: number, col: 3 | 4 | 5) => 3 + (row - 5) * 3 + (col - 3);
const idx = (cell: Cell) => CELLS.findIndex((c) => c.r0 === cell.r0 && c.r1 === cell.r1 && c.c === cell.c);
const MEMO = idx({ r0: 17, r1: 22, c: 7 });
const CHUB = idx({ r0: 24, r1: 24, c: 8 });
const DON_TO_GRAM = idx({ r0: 34, r1: 34, c: 8 });
const AMOUNT = idx({ r0: 35, r1: 35, c: 6 });
const ETC = idx({ r0: 12, r1: 14, c: 8 });
const REFERENCE = idx({ r0: 3, r1: 3, c: 2 });
const PRES_DATE = 0;

describe("nextCell — 격자 자리로 다음 칸 찾기", () => {
  it("약재 줄에서 위아래는 같은 열의 이웃 줄이다", () => {
    expect(nextCell(CELLS, item(10, 4), "down")).toBe(item(11, 4));
    expect(nextCell(CELLS, item(10, 4), "up")).toBe(item(9, 4));
  });

  it("약재 5행에서 위는 참고 칸이다", () => {
    expect(nextCell(CELLS, item(5, 3), "up")).toBe(REFERENCE);
  });

  it("첩수에서 위는 메모이고 왼쪽 표의 돈수가 아니다", () => {
    const up = nextCell(CELLS, CHUB, "up");

    expect(up).toBe(MEMO);
    expect(CELLS[up]!.c).toBeGreaterThanOrEqual(7);
  });

  it("환산 1돈에서 아래는 금액이다", () => {
    expect(nextCell(CELLS, DON_TO_GRAM, "down")).toBe(AMOUNT);
  });

  it("돈수 12~14행 어느 줄에서든 오른쪽은 기타주의다", () => {
    for (const row of [12, 13, 14]) expect(nextCell(CELLS, item(row, 5), "right")).toBe(ETC);
  });

  it("같은 줄에 옆 칸이 없으면 오른쪽으로 가지 않는다", () => {
    expect(nextCell(CELLS, item(5, 5), "right")).toBe(-1);
  });

  it("갈 곳이 없으면 -1이다", () => {
    expect(nextCell(CELLS, PRES_DATE, "up")).toBe(-1);
    expect(nextCell(CELLS, AMOUNT, "down")).toBe(-1);
    expect(nextCell(CELLS, item(7, 3), "left")).toBe(-1);
  });
});

function Rig() {
  const input = (label: string, nav: string) =>
    createElement("input", { key: label, "aria-label": label, "data-nav": nav, defaultValue: `${label}가나다` });
  return createElement(
    "form",
    { onKeyDown: onPaperKeyDown },
    input("위", "5,5,3"),
    input("아래", "6,6,3"),
    input("오른쪽", "5,5,5"),
    createElement("textarea", { "aria-label": "메모", "data-nav": "17,22,7", defaultValue: "첫 줄\n둘째 줄" }),
    createElement("input", { "aria-label": "다음", "data-nav": "23,23,7", defaultValue: "다음" }),
  );
}

function setup() {
  render(createElement(Rig));
  const get = (name: string) => screen.getByLabelText(name) as HTMLInputElement;
  return { top: get("위"), below: get("아래"), right: get("오른쪽"), memo: screen.getByLabelText("메모") as HTMLTextAreaElement };
}

describe("onPaperKeyDown — 키 처리", () => {
  it("Enter는 아래 칸으로 가고 옮긴 칸의 내용을 전체 선택한다", () => {
    const { top, below } = setup();
    top.focus();

    fireEvent.keyDown(top, { key: "Enter" });

    expect(below).toHaveFocus();
    expect(below.selectionStart).toBe(0);
    expect(below.selectionEnd).toBe(below.value.length);
  });

  it("커서가 칸 끝이면 →가 옆 칸으로 옮기고, 가운데면 옮기지 않는다", () => {
    const { top, right } = setup();
    top.focus();
    top.setSelectionRange(1, 1);

    fireEvent.keyDown(top, { key: "ArrowRight" });
    expect(top).toHaveFocus();

    top.setSelectionRange(top.value.length, top.value.length);
    fireEvent.keyDown(top, { key: "ArrowRight" });
    expect(right).toHaveFocus();
  });

  it("커서가 칸 가운데면 ←도 옮기지 않는다", () => {
    const { right } = setup();
    right.focus();
    right.setSelectionRange(1, 1);

    fireEvent.keyDown(right, { key: "ArrowLeft" });

    expect(right).toHaveFocus();
  });

  it("여러 줄 칸에서 Enter는 옮기지 않고, 첫 줄의 ↓도 줄 사이를 움직이게 둔다", () => {
    const { memo } = setup();
    memo.focus();
    memo.setSelectionRange(0, 0);

    const enter = fireEvent.keyDown(memo, { key: "Enter" });
    const down = fireEvent.keyDown(memo, { key: "ArrowDown" });

    expect(memo).toHaveFocus();
    expect(enter).toBe(true); // 기본 동작(줄바꿈)을 막지 않았다
    expect(down).toBe(true);
  });

  it("한글 조합 중에는 Enter가 옮기지 않는다", () => {
    const { top } = setup();
    top.focus();

    fireEvent.keyDown(top, { key: "Enter", isComposing: true });

    expect(top).toHaveFocus();
  });

  it("Shift 조합은 옮기지 않는다", () => {
    const { top } = setup();
    top.focus();

    fireEvent.keyDown(top, { key: "Enter", shiftKey: true });

    expect(top).toHaveFocus();
  });
});
