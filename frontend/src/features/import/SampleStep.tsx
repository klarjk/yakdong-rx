// ①② 샘플 넣기 → 칸 확인·옮기기 → 샘플 템플릿 저장(여정 J1~J3).
// 칸을 옮기면 그 칸의 글자를 곧바로 보이고, 서버 해석 값은 응답이 오면 보인다. 응답은 요청 때의 판 번호가
// 지금과 같을 때만 반영한다(ADR-003 7-1 · 처방 미리보기와 같은 규칙).
import { useEffect, useRef, useState } from "react";

import { canChooseImport } from "@/api/bridge";
import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { Button, Card, Notice } from "@/components/ui";

import {
  FIELDS,
  ITEM_COLUMNS,
  assign,
  cellName,
  clear,
  sameTarget,
  type Mapping,
  type Target,
} from "./fields";
import { SampleGrid } from "./SampleGrid";
import { ShownError, errorMessage, errorProblems, pick, shown, upload } from "./upload";

type SampleOut = components["schemas"]["SampleOut"];
type ResolveOut = components["schemas"]["ResolveOut"];
export type TemplateOut = components["schemas"]["TemplateOut"];

const GUESS_NOTE: Record<SampleOut["guess_source"], string> = {
  app: "이 앱의 처방전 서식으로 알아봤습니다. 칸이 맞는지 확인해 주세요.",
  labels: "칸 옆의 항목 이름으로 짐작했습니다. 칸이 맞는지 확인하고, 틀린 항목은 옮겨 주세요.",
  none: "칸을 자동으로 찾지 못했습니다. 왼쪽에서 항목을 고르고 샘플의 칸을 눌러 주세요.",
};

type Message = { tone: "error" | "success"; title: string; items?: string[] };

export function SampleStep({ onSaved }: { onSaved: (template: TemplateOut) => void }) {
  const [sample, setSample] = useState<SampleOut | null>(null);
  const [mapping, setMapping] = useState<Mapping>({ fields: {}, items: null });
  const [resolved, setResolved] = useState<ResolveOut | null>(null);
  const [target, setTarget] = useState<Target | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<Message | null>(null);
  const revision = useRef(0);
  const fileInput = useRef<HTMLInputElement>(null);
  const bridge = canChooseImport();

  // 대응이 바뀔 때마다 서버에 해석을 묻는다. 늦게 온 옛 응답은 버린다.
  useEffect(() => {
    if (!sample || sample.problem) return;
    const mine = ++revision.current;
    void api
      .POST("/api/import/sample/resolve", { body: { mapping, revision: mine } })
      .then(({ data }) => {
        if (data && data.revision === revision.current) setResolved(data);
      })
      .catch(() => undefined);
  }, [sample, mapping]);

  const loadSample = async () => {
    const { data, error } = await api.GET("/api/import/sample");
    if (!data) throw new ShownError(errorMessage(error, "샘플을 읽지 못했습니다."));
    setSample(data);
    setMapping(data.guess);
    setResolved(null);
    setTarget(null);
  };

  const put = async (run: () => Promise<boolean>) => {
    setBusy(true);
    setMessage(null);
    try {
      if (await run()) await loadSample();
    } catch (error) {
      setMessage({ tone: "error", title: shown(error) });
    } finally {
      setBusy(false);
    }
  };

  const chooseSample = () => void put(async () => (await pick("sample")) > 0);
  const uploadSample = (file: File) =>
    void put(async () => {
      await upload("sample", file);
      return true;
    });

  const save = async () => {
    setBusy(true);
    setMessage(null);
    try {
      const { data, error } = await api.PUT("/api/import/template", { body: { mapping } });
      if (data) {
        setMessage({ tone: "success", title: "샘플 템플릿을 저장했습니다. 이제 나머지 파일을 넣어 주세요." });
        onSaved(data);
      } else {
        setMessage({
          tone: "error",
          title: errorMessage(error, "샘플 템플릿을 저장하지 못했습니다."),
          items: errorProblems(error),
        });
      }
    } catch {
      setMessage({ tone: "error", title: "샘플 템플릿을 저장하지 못했습니다.", items: ["서버에 닿지 못했습니다."] });
    } finally {
      setBusy(false);
    }
  };

  const texts = new Map(sample?.grid.cells.map((cell) => [cellName(cell.r, cell.c), cell.text]) ?? []);
  const labels = resolved?.labels ?? [];

  return (
    <Card title="1. 샘플 처방전으로 칸 맞추기">
      <div className="flex flex-col gap-4">
        <p className="m-0 text-small text-muted">
          옛 처방 파일 하나를 샘플로 넣으면, 날짜·차트번호·이름·처방명 같은 항목이 어느 칸에 있는지 알아봅니다. 칸 위치만
          저장하고 샘플의 값은 저장하지 않습니다.
        </p>
        <div className="flex flex-wrap items-center gap-3">
          {bridge ? (
            <Button variant="outline" disabled={busy} onClick={chooseSample}>
              샘플 고르기
            </Button>
          ) : (
            <>
              <Button variant="outline" disabled={busy} onClick={() => fileInput.current?.click()}>
                샘플 올리기
              </Button>
              <input
                ref={fileInput}
                type="file"
                accept=".xlsx"
                aria-label="샘플 파일"
                className="hidden"
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  event.target.value = "";
                  if (file) uploadSample(file);
                }}
              />
            </>
          )}
          {sample ? <span className="text-body font-bold">{sample.display}</span> : null}
        </div>

        {message ? <Notice tone={message.tone} title={message.title} items={message.items} /> : null}

        {sample?.problem ? (
          <Notice tone="error" title={sample.problem} items={["다른 파일을 샘플로 넣어 주세요."]} />
        ) : sample ? (
          <>
            <Notice tone="info" title={GUESS_NOTE[sample.guess_source]} />
            {sample.grid.truncated ? (
              <p className="m-0 text-small text-muted">시트가 커서 앞부분만 그렸습니다.</p>
            ) : null}
            <div className="grid grid-cols-[340px_minmax(0,1fr)] items-start gap-4">
              <FieldList
                mapping={mapping}
                resolved={resolved}
                texts={texts}
                target={target}
                onTarget={setTarget}
                onClear={(t) => setMapping((m) => clear(m, t))}
              />
              <div className="flex min-w-0 flex-col gap-2">
                <p className="m-0 text-small text-muted" aria-live="polite">
                  {target
                    ? `「${targetLabel(target)}」을(를) 놓을 칸을 누르세요.`
                    : "왼쪽에서 항목을 고른 뒤 칸을 누르면 그 칸으로 옮깁니다. 점선 칸은 서식 확인에 쓰는 이름표입니다."}
                </p>
                <SampleGrid
                  grid={sample.grid}
                  mapping={mapping}
                  labels={labels}
                  onPick={(r, c) => {
                    if (target) setMapping((m) => assign(m, target, r, c));
                  }}
                />
              </div>
            </div>
            {labels.length > 0 ? (
              <div className="flex flex-col gap-1">
                <span className="text-small font-bold">서식 확인에 쓸 이름표</span>
                <p className="m-0 text-small text-muted">
                  다른 파일도 이 칸에 같은 글자가 있어야 가져옵니다. 환자마다 달라지는 글자(메모·주소 등)가 섞여 있으면 그
                  항목의 칸을 다시 확인해 주세요.
                </p>
                <ul className="m-0 flex list-none flex-wrap gap-2 p-0 text-small">
                  {labels.map((label) => (
                    <li key={`${label.for}-${label.cell}`} className="rounded-pill bg-surface-soft px-3 py-1">
                      {label.cell} 「{label.text}」
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
            <div>
              <Button variant="primary" disabled={busy} onClick={() => void save()}>
                {busy ? "저장 중…" : "샘플 템플릿 저장"}
              </Button>
            </div>
          </>
        ) : null}
      </div>
    </Card>
  );
}

function targetLabel(target: Target): string {
  if (target.kind === "field") return FIELDS.find((f) => f.key === target.key)?.label ?? "";
  if (target.kind === "end") return "약재 표 끝 줄";
  return ITEM_COLUMNS.find((c) => c.column === target.column)?.label ?? "";
}

function FieldList({
  mapping,
  resolved,
  texts,
  target,
  onTarget,
  onClear,
}: {
  mapping: Mapping;
  resolved: ResolveOut | null;
  texts: ReadonlyMap<string, string>;
  target: Target | null;
  onTarget: (target: Target) => void;
  onClear: (target: Target) => void;
}) {
  const items = mapping.items ?? null;
  return (
    <ul aria-label="항목" className="m-0 flex list-none flex-col gap-1 p-0">
      {FIELDS.map((spec) => {
        const cell = mapping.fields[spec.key];
        // 서버 해석은 지금 칸과 같은 칸을 해석한 것일 때만 보인다 — 옮긴 직후에는 칸의 글자만.
        const r = resolved?.fields.find((f) => f.key === spec.key && f.cell === cell);
        const t: Target = { kind: "field", key: spec.key };
        return (
          <Row
            key={spec.key}
            label={spec.label + (spec.required ? " *" : "")}
            color={spec.color}
            cell={cell ?? null}
            text={cell ? (texts.get(cell) ?? "") : ""}
            value={r?.value ?? null}
            problem={r?.problem ?? null}
            selected={sameTarget(target, t)}
            onSelect={() => onTarget(t)}
            onClear={() => onClear(t)}
          />
        );
      })}
      {ITEM_COLUMNS.map((spec) => {
        const letter = items ? items[spec.column] : null;
        const t: Target = { kind: "column", column: spec.column };
        return (
          <Row
            key={spec.column}
            label={`${spec.label} 열`}
            color={spec.color}
            cell={letter && items ? `${letter}${items.start_row}~${letter}${items.end_row}` : null}
            text={letter && items ? (texts.get(`${letter}${items.start_row}`) ?? "") : ""}
            value={null}
            problem={null}
            disabled={spec.column !== "herb_name" && !items}
            selected={sameTarget(target, t)}
            onSelect={() => onTarget(t)}
            onClear={() => onClear(t)}
          />
        );
      })}
      <Row
        label="약재 표 끝 줄"
        color="var(--color-surface-soft)"
        cell={items ? `${items.end_row}행` : null}
        text=""
        value={null}
        problem={null}
        disabled={!items}
        selected={sameTarget(target, { kind: "end" })}
        onSelect={() => onTarget({ kind: "end" })}
      />
    </ul>
  );
}

function Row({
  label,
  color,
  cell,
  text,
  value,
  problem,
  selected,
  disabled = false,
  onSelect,
  onClear,
}: {
  label: string;
  color: string;
  cell: string | null;
  text: string;
  value: string | null;
  problem: string | null;
  selected: boolean;
  disabled?: boolean;
  onSelect: () => void;
  onClear?: () => void;
}) {
  return (
    <li className="flex items-center gap-2">
      <button
        type="button"
        aria-pressed={selected}
        disabled={disabled}
        onClick={onSelect}
        className={
          "flex min-w-0 flex-1 cursor-pointer items-center gap-2 rounded-option border-2 px-2 py-1 text-left " +
          "disabled:cursor-default disabled:opacity-45 " +
          (selected ? "border-primary bg-surface-soft" : "border-transparent")
        }
      >
        <span aria-hidden="true" className="size-4 shrink-0 rounded-sm border border-line-strong" style={{ background: color }} />
        <span className="w-28 shrink-0 text-small font-bold">{label}</span>
        <span className="flex min-w-0 flex-col text-small">
          {cell ? (
            <>
              <span className="truncate">
                <span className="text-muted tabular">{cell}</span> {text}
              </span>
              {problem ? (
                <span className="text-danger">{problem}</span>
              ) : value !== null && value !== text ? (
                <span className="text-primary">→ {value}</span>
              ) : null}
            </>
          ) : (
            <span className="text-faint">칸 없음</span>
          )}
        </span>
      </button>
      {onClear && cell ? (
        <Button variant="icon" aria-label={`${label.replace(" *", "")} 비우기`} className="size-8!" onClick={onClear}>
          <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
            <path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" strokeWidth="1.75" fill="none" />
          </svg>
        </Button>
      ) : null}
    </li>
  );
}
