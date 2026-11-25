// 과거 처방 — 가운데 열의 목록(console-look 사양서 3-3, P27·P28·P29).
//
// 줄을 누르면 그 처방을 **복사한 새 처방**이 된다(처방일 오늘, ADR-004 결정 17-1). 저장된 처방을 열어 고치는 길은
// 「불러오기」 화면이다. 지우기는 줄 오른쪽 「삭제」(Tab 순서 밖)이고 확인은 결과 자리에서 한다.
// 날짜·건수·미발행 표시는 서버가 준 값 그대로다.
import { Link } from "react-router";

import type { components } from "@/api/schema";
import { Badge, ListRow, RowAction } from "@/components/ui";
import { CompareToggle } from "@/features/compare/CompareToggle";

export type HistoryList = components["schemas"]["PatientListOut"];
export type HistoryEntry = components["schemas"]["PatientEntryOut"];

export const EMPTY_NO_PATIENT = "환자를 지정하면 이력이 나타납니다";
export const EMPTY_FIRST = "이 환자의 과거 처방이 없습니다 — 지금 쓰는 것이 첫 처방입니다";

export function HistoryPanel({
  hasPatient,
  list,
  failed,
  disabled,
  onCopy,
  onDelete,
}: {
  /** 환자가 정해졌는가(「등록 전」 포함). */
  hasPatient: boolean;
  /** 서버가 준 목록. 아직 못 받았으면 undefined — 줄을 비워 두고 머리의 글자만 바꾼다. */
  list: HistoryList | undefined;
  failed: boolean;
  disabled: boolean;
  onCopy: (entry: HistoryEntry) => void;
  onDelete: (entry: HistoryEntry) => void;
}) {
  const entries = hasPatient ? (list?.entries ?? []) : [];
  const status = !hasPatient ? null : failed ? "불러오지 못했습니다" : list === undefined ? "불러오는 중" : `${list.total}건`;
  const empty = !hasPatient ? EMPTY_NO_PATIENT : list !== undefined && entries.length === 0 ? EMPTY_FIRST : null;
  return (
    <section aria-labelledby="history-title" className="flex min-h-0 flex-1 flex-col gap-2">
      <div className="flex items-baseline gap-2.5 px-1">
        <h2 id="history-title" className="m-0 text-strong font-semibold text-ink">
          과거 처방
        </h2>
        {status ? <span className="font-mono text-body text-muted">{status}</span> : null}
        <span className="flex-1" />
        <Link
          to="/prescription/deleted"
          tabIndex={-1}
          className="rounded-chip bg-surface-soft px-3.5 py-2 text-body whitespace-nowrap text-muted no-underline hover:bg-line-strong"
        >
          삭제한 처방
        </Link>
      </div>
      <p className="m-0 px-1 text-caption text-faint">
        클릭하면 왼쪽 처방전에 <span className="text-primary">복사</span>됩니다. 과거 처방 자체는 수정되지 않습니다. 지우려면
        행 오른쪽의 <span className="text-primary">삭제</span> 버튼을 쓰세요.
      </p>
      {empty ? (
        <div className="flex min-h-0 flex-1 items-center justify-center rounded-field bg-surface px-4 text-center">
          <p className="m-0 text-strong text-muted">{empty}</p>
        </div>
      ) : (
        <ul
          aria-label="과거 처방 목록"
          className="m-0 flex min-h-0 flex-1 list-none flex-col gap-0.5 overflow-x-hidden overflow-y-auto rounded-field bg-surface p-1.5"
        >
          {entries.map((entry) => (
            <li key={entry.id}>
              <ListRow
                lead={entry.date}
                disabled={disabled}
                onClick={() => onCopy(entry)}
                aria-label={`${entry.date} ${entry.formula_name} 복사해 새 처방 쓰기`}
                trailing={entry.unexported ? <Badge tone="warn">미발행</Badge> : undefined}
                action={
                  <>
                    <CompareToggle
                      pick={{ kind: "prescription", id: entry.id }}
                      name={`${entry.date} ${entry.formula_name}`}
                    />
                    <RowAction
                      disabled={disabled}
                      aria-label={`${entry.date} ${entry.formula_name} 삭제`}
                      onClick={() => onDelete(entry)}
                    >
                      삭제
                    </RowAction>
                  </>
                }
              >
                {entry.formula_name}
              </ListRow>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
