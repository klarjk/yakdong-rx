// 정보판 — 처방전 화면 3열 환자 카드 아래 목록 자리(ADR-005 결정 5·6, 사양서 6절).
//
// 표시 전용이다. 숫자·순위·막대 길이·머리의 작은 글자는 서버가 계산해 준 문자열·정수를 그대로 그린다 — 화면은 세지 않는다.
// 환자 이름·차트번호를 싣지 않는다. 열쇠 `["prescription", "info-board"]`는 저장·발행·삭제·복구 뒤의 `["prescription"]` 무효화가
// 그대로 다시 받게 한 것이다(결정 5-4). 주기 조회는 없다.
import { useQuery } from "@tanstack/react-query";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { Badge } from "@/components/ui";

type Board = components["schemas"]["InfoBoardOut"];

export const INFO_BOARD_KEY = ["prescription", "info-board"] as const;

export function InfoBoard() {
  const { data, isError } = useQuery({
    queryKey: INFO_BOARD_KEY,
    queryFn: async () => {
      const { data } = await api.GET("/api/prescription/info-board");
      if (!data) throw new Error("info-board");
      return data;
    },
  });
  if (isError) return <p className="m-0 px-3 py-4 text-body text-muted">정보를 불러오지 못했습니다</p>;
  if (!data) return null;
  return <BoardBody board={data} />;
}

const NUMBERS: ReadonlyArray<["patients" | "prescriptions" | "user_formulas" | "this_month", string]> = [
  ["patients", "환자"],
  ["prescriptions", "처방"],
  ["user_formulas", "내 서식"],
  ["this_month", "이번 달 처방"],
];

function BoardBody({ board }: { board: Board }) {
  const empty = board.herbs.length === 0 && board.formulas.length === 0;
  return (
    <div className="ib">
      <div className="ib-nums">
        {NUMBERS.map(([key, label]) => (
          <div key={key}>
            <span className="ib-n">{board[key]}</span>
            <span className="ib-l">{label}</span>
          </div>
        ))}
      </div>
      {empty ? (
        <p className="m-0 text-body text-muted">아직 집계할 처방이 없습니다</p>
      ) : (
        <div className="ib-two">
          <section aria-labelledby="ib-herbs" className="ib-sec">
            <div className="ib-h">
              <h3 id="ib-herbs" className="m-0">
                자주 쓰는 약재
              </h3>
              <span className="ib-sub">{board.herbs_caption}</span>
            </div>
            <ol role="list" className="m-0 list-none p-0">
              {board.herbs.map((herb, i) => (
                <li key={herb.name} className="ib-row">
                  <span className="ib-rk">{i + 1}</span>
                  <span className="ib-nm">{herb.name}</span>
                  <span className="ib-bar" aria-hidden="true">
                    <i style={{ width: `${herb.bar}%` }} />
                  </span>
                  <span className="ib-ct">{herb.count}</span>
                </li>
              ))}
            </ol>
          </section>
          <section aria-labelledby="ib-formulas" className="ib-sec">
            <div className="ib-h">
              <h3 id="ib-formulas" className="m-0">
                자주 쓰는 서식
              </h3>
              <span className="ib-sub">{board.formulas_caption}</span>
            </div>
            <ol role="list" className="m-0 list-none p-0">
              {board.formulas.map((formula, i) => (
                <li key={formula.name} className="ib-row">
                  <span className="ib-rk">{i + 1}</span>
                  <span className="ib-nm">{formula.name}</span>
                  {formula.badge ? <Badge>{formula.badge}</Badge> : null}
                  <span className="ib-ct">{formula.count}</span>
                </li>
              ))}
            </ol>
          </section>
        </div>
      )}
    </div>
  );
}
