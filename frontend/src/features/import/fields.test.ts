// 가져오기 화면의 칸 대응 고치기 — 칸을 눌렀을 때 대응이 어떻게 바뀌는가.
import { describe, expect, it } from "vitest";

import { assign, clear, columnLetters, type Mapping } from "./fields";

const BASE: Mapping = {
  fields: { date: "B1", chart_no: "B2", name: "B3" },
  items: { start_row: 5, end_row: 9, herb_name: "A", processing: "B", don: "C", gram: null },
};

describe("columnLetters", () => {
  it("1부터 세는 열 번호를 엑셀 열 글자로 바꾼다", () => {
    expect(columnLetters(1)).toBe("A");
    expect(columnLetters(26)).toBe("Z");
    expect(columnLetters(27)).toBe("AA");
    expect(columnLetters(52)).toBe("AZ");
    expect(columnLetters(53)).toBe("BA");
    expect(columnLetters(702)).toBe("ZZ");
    expect(columnLetters(703)).toBe("AAA");
  });
});

describe("assign — 단일 항목", () => {
  it("항목을 눌린 칸 주소에 놓고 나머지 항목은 그대로 둔다", () => {
    const next = assign(BASE, { kind: "field", key: "formula_name" }, 4, 2);

    expect(next.fields).toEqual({ date: "B1", chart_no: "B2", name: "B3", formula_name: "B4" });
    expect(next.items).toEqual(BASE.items);
  });

  it("다른 항목이 있던 칸에 놓으면 앞의 항목이 빠진다", () => {
    // B2는 차트번호 칸이다 — 이름을 거기에 놓는다.
    const next = assign(BASE, { kind: "field", key: "name" }, 2, 2);

    expect(next.fields).toEqual({ date: "B1", name: "B2" });
    expect(next.fields).not.toHaveProperty("chart_no");
  });

  it("이미 칸이 있는 항목을 다른 칸으로 옮기면 옛 칸을 버린다", () => {
    const next = assign(BASE, { kind: "field", key: "date" }, 1, 3);

    expect(next.fields.date).toBe("C1");
    expect(Object.values(next.fields)).not.toContain("B1");
  });

  it("받은 대응 객체를 고치지 않는다", () => {
    const before = structuredClone(BASE);

    assign(BASE, { kind: "field", key: "name" }, 2, 2);
    assign(BASE, { kind: "column", column: "herb_name" }, 12, 4);

    expect(BASE).toEqual(before);
  });
});

describe("assign — 약재 표", () => {
  it("약재 이름 열을 누르면 그 행이 시작 행이 되고 나머지 열은 비어 있다", () => {
    const next = assign({ fields: {}, items: null }, { kind: "column", column: "herb_name" }, 5, 2);

    expect(next.items).toEqual({
      start_row: 5,
      end_row: 5,
      herb_name: "B",
      processing: null,
      don: null,
      gram: null,
    });
  });

  it("끝 행이 새 시작 행보다 위면 끝 행을 시작 행으로 끌어온다", () => {
    // 기존 5~9행. 12행에서 다시 시작한다.
    const next = assign(BASE, { kind: "column", column: "herb_name" }, 12, 4);

    expect(next.items?.start_row).toBe(12);
    expect(next.items?.end_row).toBe(12);
    expect(next.items?.herb_name).toBe("D");
    // 다른 열은 그대로 남는다.
    expect(next.items?.processing).toBe("B");
    expect(next.items?.don).toBe("C");
  });

  it("끝 행이 새 시작 행과 같거나 아래면 끝 행을 그대로 둔다", () => {
    expect(assign(BASE, { kind: "column", column: "herb_name" }, 9, 1).items?.end_row).toBe(9);
    expect(assign(BASE, { kind: "column", column: "herb_name" }, 7, 1).items?.end_row).toBe(9);
  });

  it("약재 표가 있으면 포제·돈수·그램 열과 끝 줄을 지정한다", () => {
    const processing = assign(BASE, { kind: "column", column: "processing" }, 5, 5);
    const gram = assign(BASE, { kind: "column", column: "gram" }, 5, 4);
    const end = assign(BASE, { kind: "end" }, 20, 1);

    expect(processing.items?.processing).toBe("E");
    expect(gram.items?.gram).toBe("D");
    expect(end.items?.end_row).toBe(20);
    expect(end.items?.start_row).toBe(5);
  });

  it("약재 표가 없으면 포제 열·끝 줄 지정은 무시한다", () => {
    const empty: Mapping = { fields: { date: "B1" }, items: null };

    expect(assign(empty, { kind: "column", column: "processing" }, 5, 2)).toBe(empty);
    expect(assign(empty, { kind: "column", column: "don" }, 5, 2)).toBe(empty);
    expect(assign(empty, { kind: "end" }, 9, 1)).toBe(empty);
  });
});

describe("clear", () => {
  it("약재 이름을 비우면 약재 표 전체가 빠진다", () => {
    const next = clear(BASE, { kind: "column", column: "herb_name" });

    expect(next.items).toBeNull();
    expect(next.fields).toEqual(BASE.fields);
  });

  it("단일 항목을 비우면 그 항목만 빠진다", () => {
    const next = clear(BASE, { kind: "field", key: "chart_no" });

    expect(next.fields).toEqual({ date: "B1", name: "B3" });
  });

  it("포제 열을 비우면 그 열만 null이 되고 표는 남는다", () => {
    const next = clear(BASE, { kind: "column", column: "processing" });

    expect(next.items).toEqual({ ...BASE.items, processing: null });
  });
});
