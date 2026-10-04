import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { TextField } from "./TextField";

describe("TextField", () => {
  it("이름표만 주면 그 이름표가 칸 이름이 된다", () => {
    render(<TextField label="처방명" value="" onChange={() => {}} />);

    expect(screen.getByRole("textbox", { name: "처방명" })).toBeInTheDocument();
  });

  it("aria-label을 주면 보이는 짧은 이름표 대신 그 이름이 칸 이름이 된다", () => {
    // 설정 화면의 첫째·둘째 줄 「계수」, 약종 다섯 칸의 「첩수」처럼 보이는 이름표가 겹치는 칸
    render(
      <>
        <TextField label="계수" aria-label="첫째 줄 계수" value="" onChange={() => {}} />
        <TextField label="계수" aria-label="둘째 줄 계수" value="" onChange={() => {}} />
      </>,
    );

    expect(screen.getByRole("textbox", { name: "첫째 줄 계수" })).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "둘째 줄 계수" })).toBeInTheDocument();
  });
});
