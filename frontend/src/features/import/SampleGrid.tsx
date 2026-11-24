// 샘플 첫 시트를 엑셀처럼 그린다 — 칸 너비·높이·병합·글자는 서버가 준 그대로(ADR-003 7-1 `grid`).
// 항목이 놓인 칸은 항목 색으로 칠하고, 서버가 잡은 이름표 칸은 점선으로 두른다. 칸을 누르면 그 칸 주소를 알린다.
import type { components } from "@/api/schema";

import { FIELDS, ITEM_COLUMNS, cellName, columnLetters, type Mapping } from "./fields";

type Grid = components["schemas"]["GridOut"];
type Label = components["schemas"]["LabelOut"];

const HEADER_W = 36;
const HEADER_H = 22;

type Paint = { color: string; title: string; end?: boolean };

/** 칸 주소 → 칠할 색. 단일 항목 칸과 약재 표의 열 넷. */
function paints(mapping: Mapping): Map<string, Paint> {
  const out = new Map<string, Paint>();
  const items = mapping.items;
  if (items) {
    for (const spec of ITEM_COLUMNS) {
      const letter = items[spec.column];
      if (!letter) continue;
      for (let r = items.start_row; r <= items.end_row; r += 1) {
        out.set(`${letter}${r}`, { color: spec.color, title: spec.label, end: r === items.end_row });
      }
    }
  }
  for (const spec of FIELDS) {
    const cell = mapping.fields[spec.key];
    if (cell) out.set(cell, { color: spec.color, title: spec.label });
  }
  return out;
}

export function SampleGrid({
  grid,
  mapping,
  labels,
  onPick,
}: {
  grid: Grid;
  mapping: Mapping;
  labels: ReadonlyArray<Label>;
  onPick: (r: number, c: number) => void;
}) {
  const texts = new Map(grid.cells.map((cell) => [cellName(cell.r, cell.c), cell.text]));
  const covered = new Set<string>();
  const spans = new Map<string, { rows: number; cols: number }>();
  for (const m of grid.merges) {
    spans.set(cellName(m.r1, m.c1), { rows: m.r2 - m.r1 + 1, cols: m.c2 - m.c1 + 1 });
    for (let r = m.r1; r <= m.r2; r += 1) {
      for (let c = m.c1; c <= m.c2; c += 1) {
        if (r !== m.r1 || c !== m.c1) covered.add(cellName(r, c));
      }
    }
  }
  const painted = paints(mapping);
  const labelCells = new Set(labels.map((label) => label.cell));

  const cells = [];
  for (let r = 1; r <= grid.rows; r += 1) {
    for (let c = 1; c <= grid.cols; c += 1) {
      const name = cellName(r, c);
      if (covered.has(name)) continue;
      const span = spans.get(name) ?? { rows: 1, cols: 1 };
      const paint = painted.get(name);
      const text = texts.get(name) ?? "";
      const isLabel = labelCells.has(name);
      cells.push(
        <button
          key={name}
          type="button"
          aria-label={name}
          title={paint ? `${name} · ${paint.title}` : name}
          onClick={() => onPick(r, c)}
          className={
            "min-w-0 cursor-pointer overflow-hidden border-r border-b border-line px-1 text-left " +
            "text-caption leading-tight whitespace-nowrap hover:outline-2 hover:outline-primary " +
            // 항목 색은 밝은 색이라 그 칸의 글씨만 어둡게 쓴다.
            (paint ? "text-on-primary " : "text-ink ") +
            (isLabel ? "outline-2 -outline-offset-2 outline-dashed outline-ink " : "") +
            (paint?.end ? "border-b-2 border-b-ink " : "")
          }
          style={{
            gridRow: `${r + 1} / span ${span.rows}`,
            gridColumn: `${c + 1} / span ${span.cols}`,
            background: paint?.color ?? "var(--color-surface)",
          }}
        >
          {text}
        </button>,
      );
    }
  }

  return (
    <div className="overflow-auto rounded-field border border-line bg-surface">
      <div
        role="group"
        aria-label="샘플 칸"
        className="grid w-max"
        style={{
          gridTemplateColumns: `${HEADER_W}px ${grid.col_widths_px.map((w) => `${w}px`).join(" ")}`,
          gridTemplateRows: `${HEADER_H}px ${grid.row_heights_px.map((h) => `${h}px`).join(" ")}`,
        }}
      >
        <span className="sticky top-0 left-0 z-20 border-r border-b border-line-strong bg-surface-soft" />
        {grid.col_widths_px.map((_, index) => (
          <span
            key={`col-${index}`}
            aria-hidden="true"
            className="sticky top-0 z-10 border-r border-b border-line-strong bg-surface-soft text-center text-caption text-muted"
            style={{ gridRow: 1, gridColumn: index + 2 }}
          >
            {columnLetters(index + 1)}
          </span>
        ))}
        {grid.row_heights_px.map((_, index) => (
          <span
            key={`row-${index}`}
            aria-hidden="true"
            className="sticky left-0 z-10 border-r border-b border-line-strong bg-surface-soft text-center text-caption text-muted"
            style={{ gridRow: index + 2, gridColumn: 1 }}
          >
            {index + 1}
          </span>
        ))}
        {cells}
      </div>
    </div>
  );
}
