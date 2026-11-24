// 확장 대화상자 — 서버가 준 서술을 그린다(사양서 5절, ADR-004 §4-3·§4-3-1).
//
// - 화면은 값을 검증·변환하지 않는다. 칸 값은 문자열 그대로 `inputs`에 싣는다.
// - `change`·`lookup`은 편집 판 번호(`revision`)를 실어 보내고, 응답의 판 번호가 지금과 같을 때만 반영한다.
//   한글 조합 중에는 보내지 않고 250ms 늦춘다.
// - `confirm`은 화면이 다시 보내지 않는다. 결과를 모르면(unknown·요청 실패·60초) 확인 단추를 잠근 채 남긴다.
// - 제목·칸 이름·단추 글자는 전부 서술에서 온다. 본체가 쥔 글자는 틀의 문구뿐이다.
import { Dialog } from "@base-ui/react/dialog";
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { useExtConfirming, type ExtTarget } from "@/app/session";
import {
  Button,
  CheckboxField,
  ConfirmDialog,
  RadioField,
  SelectField,
  SuggestField,
  Textarea,
  TextField,
} from "@/components/ui";

import type { ExtAction, StepIn, StepOut } from "./slots";

type Form = components["schemas"]["Form"];
type Confirm = components["schemas"]["Confirm"];
type Result = components["schemas"]["Result"];
type FormField = components["schemas"]["Field"];
type Intent = StepIn["intent"];
type Today = components["schemas"]["TodayOut"];
type TableValue = components["schemas"]["TableValueIn"];
type Tables = Record<string, TableValue[]>;

/** 날짜 칸이 받는 값(ADR-004 결정 14-1). 다른 모양은 칸을 빈 채로 그리고 값은 건드리지 않는다. */
const DATE_VALUE = /^\d{4}-\d{2}-\d{2}$/;
/** 폼 안 단추의 기본 확인 문구(ADR-004 결정 14-2). */
const PRESS_CONFIRM = "이 단추는 여러 칸의 내용을 바꿉니다. 계속할까요?";

/** 늦춤 — 한글 조합이 끝나기를 기다리는 짧은 간격(ADR-004 §4-3). */
const DEFER_MS = 250;
/** `confirm` 상한(ADR-004 3-4-1). 서버도 같은 상한에서 결과 모름을 돌려준다. */
const CONFIRM_LIMIT_MS = 60_000;

const NO_REACH = "서버에 닿지 못했습니다. 잠시 뒤 다시 해 주세요.";
const NO_REACH_RESULT: View = {
  kind: "result",
  screen: { kind: "result", tone: "error", title: "", message: NO_REACH, locked: false },
  lockedLabel: null,
};
const UNKNOWN: Result = {
  kind: "result",
  tone: "unknown",
  title: "결과를 알 수 없습니다",
  message: "다시 누르지 말고 원래 프로그램에서 들어갔는지 확인하세요.",
  locked: true,
};

type View =
  | { kind: "loading" }
  | { kind: "prior"; prior: "running" | "unknown" }
  | { kind: "form"; screen: Form }
  | { kind: "confirm"; screen: Confirm }
  | { kind: "result"; screen: Result; lockedLabel: string | null };

function valuesOf(form: Form): Record<string, string> {
  const out: Record<string, string> = {};
  for (const field of form.fields ?? []) out[field.name] = field.value ?? "";
  return out;
}

/** 값을 싣지 않는 칸 — 읽기 전용·단추·표(표 값은 `tables`로 간다). */
const NO_INPUT = new Set<FormField["kind"]>(["readonly", "button", "table"]);

function inputsOf(form: Form | null, values: Record<string, string>): Record<string, string> {
  if (form === null) return {};
  const out: Record<string, string> = {};
  for (const field of form.fields ?? []) {
    if (!NO_INPUT.has(field.kind)) out[field.name] = values[field.name] ?? "";
  }
  return out;
}

function tablesInit(form: Form): Tables {
  const out: Tables = {};
  for (const field of form.fields ?? []) {
    if (field.kind !== "table") continue;
    const columns = field.columns ?? [];
    out[field.name] = (field.rows ?? []).map((row) => ({
      key: row.key,
      cells: Object.fromEntries(columns.map((column, index) => [column.name, row.cells[index] ?? ""])),
      removed: row.removed ?? false,
    }));
  }
  return out;
}

function tablesOf(form: Form | null, tables: Tables): Tables {
  if (form === null) return {};
  const out: Tables = {};
  for (const field of form.fields ?? []) {
    if (field.kind === "table") out[field.name] = tables[field.name] ?? [];
  }
  return out;
}

export function ExtDialog({
  action,
  target,
  onClose,
}: {
  action: ExtAction;
  /** 연 순간의 대상. 세션이 시작 때의 대상을 고정해 쥔다(ADR-004 §4-3). */
  target: ExtTarget;
  onClose: () => void;
}) {
  const setConfirming = useExtConfirming();
  const [view, setView] = useState<View>({ kind: "loading" });
  const [subject, setSubject] = useState<{ name: string; chart_no: string } | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [tables, setTables] = useState<Tables>({});
  const [today, setToday] = useState<Today | null>(null);
  /** 확인을 기다리는 폼 안 단추, 요청이 떠 있는 폼 안 단추. */
  const [askPress, setAskPress] = useState<FormField | null>(null);
  const [pressing, setPressing] = useState<string | null>(null);
  const [touched, setTouched] = useState(false);
  const [suggestions, setSuggestions] = useState<Record<string, string[]>>({});
  const [pending, setPending] = useState<Intent | null>(null);
  const [requestError, setRequestError] = useState<string | null>(null);
  const [askDiscard, setAskDiscard] = useState(false);
  /** 거쳐 온 단계 — 한 단계 기능(start에 곧바로 result)에는 단계 표시가 없다. */
  const [sawForm, setSawForm] = useState(false);

  const session = useRef("");
  const stepTitle = useRef("");
  const revision = useRef(0);
  const composing = useRef(false);
  const deferred = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const lastForm = useRef<Form | null>(null);
  const lastConfirmLabel = useRef("");
  const popup = useRef<HTMLDivElement>(null);
  /** 다시 그린 뒤 포커스를 되돌릴 칸 이름(change 응답) 또는 단계가 바뀌었다는 표시. */
  const refocus = useRef<{ field: string | null } | null>(null);
  const closed = useRef(false);
  const valuesRef = useRef(values);
  valuesRef.current = values;
  const tablesRef = useRef(tables);
  tablesRef.current = tables;

  const base = useCallback(
    (): Pick<StepIn, "patient_id" | "pick_id" | "prescription_id"> => ({
      patient_id: target.patientId,
      pick_id: target.pickId,
      prescription_id: target.prescriptionId,
    }),
    [target.patientId, target.pickId, target.prescriptionId],
  );

  const show = useCallback((out: StepOut, keepField: string | null = null) => {
    session.current = out.session;
    if (out.subject) setSubject(out.subject);
    if (out.today) setToday(out.today);
    revision.current += 1;
    setRequestError(null);
    if (out.prior) {
      setView({ kind: "prior", prior: out.prior });
    } else if (out.screen?.kind === "form") {
      lastForm.current = out.screen;
      setValues(valuesOf(out.screen));
      const nextTables = tablesInit(out.screen);
      setTables(nextTables);
      tablesRef.current = nextTables;
      setSuggestions({});
      setSawForm(true);
      setView({ kind: "form", screen: out.screen });
    } else if (out.screen?.kind === "confirm") {
      lastConfirmLabel.current = out.screen.confirm_label;
      setView({ kind: "confirm", screen: out.screen });
    } else if (out.screen?.kind === "result") {
      setView({ kind: "result", screen: out.screen, lockedLabel: null });
    }
    refocus.current = { field: keepField };
  }, []);

  const post = useCallback(
    async (body: Omit<StepIn, "revision" | "session" | "acknowledge"> & Partial<StepIn>): Promise<StepOut | null> => {
      const { data } = await api.POST("/api/ext/{ext_id}/actions/{action_id}/step", {
        params: { path: { ext_id: action.ext_id, action_id: action.action_id } },
        body: { session: session.current, revision: revision.current, acknowledge: false, ...body },
      });
      return data ?? null;
    },
    [action.ext_id, action.action_id],
  );

  const start = useCallback(
    async (acknowledge: boolean) => {
      setPending("start");
      try {
        const out = await post({ intent: "start", acknowledge, ...base(), session: "" });
        if (closed.current) return;
        if (out) show(out);
        else setView(NO_REACH_RESULT);
      } catch {
        if (!closed.current) setView(NO_REACH_RESULT);
      } finally {
        if (!closed.current) setPending(null);
      }
    },
    [base, post, show],
  );

  useEffect(() => {
    closed.current = false;
    void start(false);
    return () => {
      closed.current = true;
      clearTimeout(deferred.current);
    };
    // 연 순간 한 번만 시작한다 — 대상은 세션이 고정해 쥔다.
  }, []);

  // 단계가 바뀌면 첫 칸(없으면 처음 포커스 단추)으로, change 응답이면 그 칸으로 포커스를 옮긴다.
  useLayoutEffect(() => {
    const want = refocus.current;
    const root = popup.current;
    if (want === null || root === null) return;
    refocus.current = null;
    const control = (scope: Element | null) =>
      scope?.querySelector<HTMLElement>("input:not([type=hidden]):not([aria-hidden]),textarea,button,[role=combobox]");
    const blocking = root.querySelector<HTMLElement>("[data-blocking]");
    const target =
      (want.field ? control(root.querySelector(`[data-field="${CSS.escape(want.field)}"]`)) : null) ??
      blocking ??
      root.querySelector<HTMLElement>("[data-autofocus]") ??
      control(root.querySelector("[data-field]")) ??
      root.querySelector<HTMLElement>("[data-actions] button");
    target?.focus();
  }, [view]);

  /** 쓰기 없는 다섯 의도 중 단계 이동(next·back). */
  const move = async (intent: "next" | "back") => {
    clearTimeout(deferred.current);
    setPending(intent);
    try {
      const out = await post({
        intent,
        inputs: inputsOf(lastForm.current, valuesRef.current),
        tables: tablesOf(lastForm.current, tablesRef.current),
      });
      if (closed.current) return;
      if (out) show(out);
      else setRequestError(NO_REACH);
    } catch {
      if (!closed.current) setRequestError(NO_REACH);
    } finally {
      if (!closed.current) setPending(null);
    }
  };

  /** 되돌릴 수 없는 실행. 다시 보내지 않는다. */
  const confirm = async () => {
    setPending("confirm");
    setConfirming(true);
    let settled = false;
    const locked = lastConfirmLabel.current;
    const lock = () => {
      settled = true;
      session.current = "";
      setView({ kind: "result", screen: UNKNOWN, lockedLabel: locked });
    };
    const limit = setTimeout(() => {
      if (!settled && !closed.current) lock();
      setConfirming(false);
      setPending(null);
    }, CONFIRM_LIMIT_MS);
    try {
      const out = await post({ intent: "confirm" });
      if (settled || closed.current) return;
      settled = true;
      if (out === null) lock();
      else if (out.screen?.kind === "result" && out.screen.tone === "unknown") {
        session.current = out.session;
        setView({ kind: "result", screen: out.screen, lockedLabel: locked });
      } else show(out);
    } catch {
      if (!settled && !closed.current) lock();
    } finally {
      clearTimeout(limit);
      setConfirming(false);
      if (!closed.current) setPending(null);
    }
  };

  /** change·lookup — 판 번호를 싣고, 응답의 판 번호가 지금과 같을 때만 반영한다. */
  const sendLive = useCallback(
    (intent: "change" | "lookup", field: FormField, query: string | null) => {
      const fire = async () => {
        if (composing.current) {
          deferred.current = setTimeout(() => void fire(), DEFER_MS);
          return;
        }
        const sent = revision.current;
        try {
          const out = await post({
            intent,
            field: field.name,
            query,
            inputs: inputsOf(lastForm.current, valuesRef.current),
            tables: tablesOf(lastForm.current, tablesRef.current),
          });
          if (closed.current || out === null || out.revision !== revision.current || sent !== revision.current) return;
          if (intent === "lookup") {
            if (out.screen?.kind !== "form") return;
            const found = (out.screen.fields ?? []).find((f) => f.name === field.name);
            setSuggestions((prev) => ({ ...prev, [field.name]: (found?.options ?? []).map((o) => o.value) }));
            return;
          }
          // change의 응답이 폼이 아니면(결과 등) 다른 단계처럼 보인다.
          const focused = (document.activeElement?.closest("[data-field]") as HTMLElement | null)?.dataset.field ?? null;
          show(out, focused);
        } catch {
          // 미리보기와 같다 — 다음 입력에서 다시 묻는다.
        }
      };
      clearTimeout(deferred.current);
      deferred.current = setTimeout(() => void fire(), DEFER_MS);
    },
    [post, show],
  );

  const setValue = (field: FormField, next: string) => {
    revision.current += 1;
    setTouched(true);
    setValues((prev) => ({ ...prev, [field.name]: next }));
    valuesRef.current = { ...valuesRef.current, [field.name]: next };
    if (field.kind === "select" && field.lookup) sendLive("lookup", field, next);
    else if (field.live) sendLive("change", field, null);
  };

  const setTable = (field: FormField, next: TableValue[]) => {
    revision.current += 1;
    setTouched(true);
    setTables((prev) => ({ ...prev, [field.name]: next }));
    tablesRef.current = { ...tablesRef.current, [field.name]: next };
    if (field.live) sendLive("change", field, null);
  };

  /** 폼 안 단추 — 확인을 거친 뒤 `change`(field = 단추 이름). 요청이 떠 있는 동안 칸을 막는다(ADR-004 결정 14-2). */
  const press = async (field: FormField) => {
    clearTimeout(deferred.current);
    revision.current += 1; // 떠 있던 change 응답이 단추 응답 사이에 끼지 않게
    setPending("change");
    setPressing(field.name);
    try {
      const out = await post({
        intent: "change",
        field: field.name,
        inputs: inputsOf(lastForm.current, valuesRef.current),
        tables: tablesOf(lastForm.current, tablesRef.current),
      });
      if (closed.current) return;
      if (out) show(out, field.name);
      else setRequestError(NO_REACH);
    } catch {
      if (!closed.current) setRequestError(NO_REACH);
    } finally {
      if (!closed.current) {
        setPending(null);
        setPressing(null);
      }
    }
  };

  /** Esc·바깥 누름·「그만두기」. */
  const dismiss = () => {
    if (pending === "confirm" || pending === "change") return; // 실행 중·단추 요청 중에는 닫지 않는다
    if (view.kind === "confirm") {
      void move("back"); // Esc는 「돌아가 고치기」
      return;
    }
    if (view.kind === "form" && touched) {
      setAskDiscard(true);
      return;
    }
    onClose();
  };

  // 결과 화면의 머리 제목은 앞 단계 제목을 잇는다 — 결과 제목은 상자 안에만 쓴다(사양서 5).
  if (view.kind === "form" || view.kind === "confirm") stepTitle.current = view.screen.title;
  const title =
    view.kind === "form" || view.kind === "confirm" ? view.screen.title : stepTitle.current || action.label;

  return (
    <Dialog.Root
      open
      onOpenChange={(next) => {
        if (!next) dismiss();
      }}
    >
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 bg-scrim" />
        <Dialog.Viewport className="fixed inset-0 flex items-center justify-center">
          <Dialog.Popup
            ref={popup}
            initialFocus={false}
            aria-busy={pending !== null ? true : undefined}
            className="flex max-h-[86vh] w-[640px] flex-col rounded-card bg-surface p-6 shadow-dialog outline-none"
          >
            <div className="mb-4">
              <Dialog.Title className="m-0 text-strong font-extrabold">{title}</Dialog.Title>
              {subject ? (
                <p className="m-0 mt-0.5 text-small text-muted">
                  {subject.name} · 차트번호 {subject.chart_no}
                </p>
              ) : null}
              {sawForm && (view.kind === "form" || view.kind === "confirm") ? (
                <p className="m-0 mt-2 text-caption text-muted">
                  <span className={view.kind === "form" ? "font-bold text-ink" : ""}>내용 넣기</span>
                  {" › "}
                  <span className={view.kind === "confirm" ? "font-bold text-ink" : ""}>확인</span>
                </p>
              ) : null}
            </div>
            <Body
              view={view}
              values={values}
              tables={tables}
              today={today}
              pressing={pressing}
              suggestions={suggestions}
              pending={pending}
              requestError={requestError}
              composing={composing}
              onValue={setValue}
              onTable={setTable}
              onPress={setAskPress}
              onNext={() => void move("next")}
              onBack={() => void move("back")}
              onCancel={dismiss}
              onConfirm={() => void confirm()}
              onAcknowledge={() => void start(true)}
              onClose={onClose}
            />
          </Dialog.Popup>
        </Dialog.Viewport>
      </Dialog.Portal>
      <ConfirmDialog
        open={askDiscard}
        title="넣은 내용이 사라집니다. 그만둘까요?"
        cancelLabel="계속 쓰기"
        confirmLabel="그만두기"
        onCancel={() => setAskDiscard(false)}
        onConfirm={() => {
          setAskDiscard(false);
          onClose();
        }}
      >
        {null}
      </ConfirmDialog>
      <ConfirmDialog
        open={askPress !== null}
        title={askPress?.confirm_text || PRESS_CONFIRM}
        cancelLabel="그만두기"
        confirmLabel="계속"
        onCancel={() => setAskPress(null)}
        onConfirm={() => {
          const field = askPress;
          setAskPress(null);
          if (field) void press(field);
        }}
      >
        {null}
      </ConfirmDialog>
    </Dialog.Root>
  );
}

function Body({
  view,
  values,
  tables,
  today,
  pressing,
  suggestions,
  pending,
  requestError,
  composing,
  onValue,
  onTable,
  onPress,
  onNext,
  onBack,
  onCancel,
  onConfirm,
  onAcknowledge,
  onClose,
}: {
  view: View;
  values: Record<string, string>;
  tables: Tables;
  today: Today | null;
  pressing: string | null;
  suggestions: Record<string, string[]>;
  pending: Intent | null;
  requestError: string | null;
  composing: React.RefObject<boolean>;
  onValue: (field: FormField, value: string) => void;
  onTable: (field: FormField, rows: TableValue[]) => void;
  onPress: (field: FormField) => void;
  onNext: () => void;
  onBack: () => void;
  onCancel: () => void;
  onConfirm: () => void;
  onAcknowledge: () => void;
  onClose: () => void;
}) {
  const errorLine = requestError ? (
    <p role="alert" className="m-0 mt-3 rounded-field bg-danger-soft px-4 py-3 text-small font-bold text-danger">
      {requestError}
    </p>
  ) : null;

  if (view.kind === "loading") {
    return <p className="m-0 py-6 text-small text-muted">불러오는 중입니다.</p>;
  }

  if (view.kind === "prior") {
    return (
      <>
        <p className="m-0 rounded-field bg-manual-soft px-4 py-3 text-body font-bold text-manual-ink">
          이 환자의 앞선 요청이 {view.prior === "running" ? "진행 중입니다" : "결과를 알 수 없습니다"}. 원래
          프로그램에서 들어갔는지 확인했나요?
        </p>
        <div data-actions className="mt-4.5 flex justify-end gap-2.5">
          <Button data-autofocus variant="outline" dialog onClick={onClose} disabled={pending !== null}>
            닫기
          </Button>
          <Button variant="primary" dialog onClick={onAcknowledge} disabled={pending !== null}>
            확인했습니다, 계속
          </Button>
        </div>
      </>
    );
  }

  if (view.kind === "form") {
    const { screen } = view;
    const buttons = screen.buttons;
    return (
      <>
        <div
          className="min-h-0 flex-1 overflow-y-auto"
          onCompositionStartCapture={() => {
            composing.current = true;
          }}
          onCompositionEndCapture={() => {
            composing.current = false;
          }}
        >
          {(screen.blocking ?? []).length > 0 ? (
            <div data-blocking tabIndex={-1} className="mb-3 rounded-field bg-danger-soft px-4 py-3 outline-none">
              <p className="m-0 font-bold text-danger">아직 진행할 수 없습니다</p>
              <ul className="m-0 mt-1 pl-5 text-small">
                {(screen.blocking ?? []).map((reason, index) => (
                  <li key={index} className="whitespace-pre-wrap">
                    {reason}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {screen.intro ? <p className="m-0 mb-3 text-small whitespace-pre-wrap text-muted">{screen.intro}</p> : null}
          {/* 폼 안 단추 요청이 떠 있는 동안 칸을 막는다 — 그 사이 친 글자가 판 번호를 올려 응답이 버려진다(결정 14-2) */}
          <fieldset disabled={pressing !== null} className="m-0 grid min-w-0 grid-cols-2 gap-3 border-0 p-0">
            {(screen.fields ?? []).map((field) => (
              <div key={field.name} data-field={field.name} className={field.width === "half" ? "" : "col-span-2"}>
                <FieldControl
                  field={field}
                  value={values[field.name] ?? ""}
                  rows={tables[field.name] ?? []}
                  today={today}
                  pressing={pressing === field.name}
                  suggestions={suggestions[field.name]}
                  onChange={(next) => onValue(field, next)}
                  onRows={(next) => onTable(field, next)}
                  onPress={() => onPress(field)}
                />
                {field.help ? <p className="m-0 mt-1 text-caption whitespace-pre-wrap text-muted">{field.help}</p> : null}
              </div>
            ))}
          </fieldset>
        </div>
        {errorLine}
        <div data-actions className="mt-4.5 flex justify-end gap-2.5">
          <Button variant="round" dialog onClick={onCancel}>
            {buttons?.cancel || "그만두기"}
          </Button>
          {buttons?.back ? (
            <Button
              variant="outline"
              dialog
              onClick={onBack}
              disabled={pending === "back" || pending === "next" || pending === "change"}
            >
              {buttons.back_label || "이전"}
            </Button>
          ) : null}
          <Button
            variant="primary"
            dialog
            onClick={onNext}
            disabled={pending === "next" || pending === "back" || pending === "change"}
          >
            {buttons?.next || "다음"}
          </Button>
        </div>
      </>
    );
  }

  if (view.kind === "confirm") {
    const { screen } = view;
    const running = pending === "confirm";
    return (
      <>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {(screen.summary ?? []).length > 0 ? (
            <dl className="m-0 grid grid-cols-[110px_1fr] gap-x-3 gap-y-2">
              {(screen.summary ?? []).map((pair, index) => (
                <div key={index} className="contents">
                  <dt className="text-small text-muted">{pair.name}</dt>
                  <dd className="m-0 text-body font-bold break-words whitespace-pre-wrap">{pair.value}</dd>
                </div>
              ))}
            </dl>
          ) : null}
          {screen.warning ? (
            <p className="m-0 mt-4 rounded-field bg-manual-soft px-4 py-3 font-bold whitespace-pre-wrap text-manual-ink">
              {screen.warning}
            </p>
          ) : null}
        </div>
        {errorLine}
        <div data-actions className="mt-4.5 flex justify-end gap-2.5">
          <Button data-autofocus variant="outline" dialog onClick={onBack} disabled={running || pending === "back"}>
            돌아가 고치기
          </Button>
          <Button variant="primary" dialog onClick={onConfirm} disabled={running || pending === "back"}>
            {running ? `${screen.confirm_label}…` : screen.confirm_label}
          </Button>
        </div>
      </>
    );
  }

  const { screen, lockedLabel } = view;
  if (screen.tone === "unknown") {
    return (
      <>
        <div role="alert" className="rounded-field bg-manual-soft px-4 py-3 text-manual-ink">
          <p className="m-0 text-strong font-bold">{screen.title || UNKNOWN.title}</p>
          <p className="m-0 mt-1 text-small whitespace-pre-wrap">{screen.message || UNKNOWN.message}</p>
        </div>
        <div data-actions className="mt-4.5 flex justify-end gap-2.5">
          {lockedLabel ? (
            <Button
              variant="primary"
              dialog
              className="opacity-45"
              aria-disabled="true"
              tabIndex={-1}
              onClick={() => undefined}
            >
              {lockedLabel}
            </Button>
          ) : null}
          <Button data-autofocus variant="round" dialog onClick={onClose}>
            닫기
          </Button>
        </div>
      </>
    );
  }
  const ok = screen.tone === "ok";
  return (
    <>
      <div className={`rounded-field px-4 py-3 ${ok ? "bg-surface-soft" : "bg-danger-soft"}`}>
        {screen.title || !screen.message ? (
          <p className={`m-0 font-bold ${ok ? "text-primary" : "text-danger"}`}>{screen.title}</p>
        ) : null}
        {screen.message ? (
          <p
            className={`m-0 text-small whitespace-pre-wrap ${screen.title ? "mt-1" : `font-bold ${ok ? "text-primary" : "text-danger"}`}`}
          >
            {screen.message}
          </p>
        ) : null}
      </div>
      <div data-actions className="mt-4.5 flex justify-end">
        <Button data-autofocus variant="primary" dialog onClick={onClose}>
          닫기
        </Button>
      </div>
    </>
  );
}

function FieldControl({
  field,
  value,
  rows,
  today,
  pressing,
  suggestions,
  onChange,
  onRows,
  onPress,
}: {
  field: FormField;
  value: string;
  rows: TableValue[];
  today: Today | null;
  pressing: boolean;
  suggestions: string[] | undefined;
  onChange: (value: string) => void;
  onRows: (rows: TableValue[]) => void;
  onPress: () => void;
}) {
  const error = field.error || null;
  const options = field.options ?? [];
  switch (field.kind) {
    case "textarea":
      return <Textarea label={field.label} value={value} onChange={onChange} error={error} rows={12} />;
    case "date":
      return <DateControl field={field} value={value} today={today} onChange={onChange} />;
    case "button":
      return (
        <div className="flex min-h-11 items-center">
          <Button variant="outline" onClick={onPress} disabled={pressing}>
            {pressing ? "불러오는 중…" : field.label}
          </Button>
        </div>
      );
    case "table":
      return <TableControl field={field} rows={rows} onRows={onRows} />;
    case "select":
      return field.lookup ? (
        <SuggestField
          label={field.label}
          value={value}
          onChange={onChange}
          suggestions={suggestions ?? options.map((o) => o.value)}
          emptyText="찾는 것이 없습니다"
        />
      ) : (
        <SelectField label={field.label} value={value} options={options} onChange={onChange} error={error} />
      );
    case "radio":
      return <RadioField label={field.label} value={value} options={options} onChange={onChange} error={error} />;
    case "checkbox":
      return (
        <div className="flex min-h-11 items-center">
          <CheckboxField
            label={field.label}
            checked={value === "true"}
            onChange={(checked) => onChange(checked ? "true" : "")}
          />
        </div>
      );
    case "readonly":
      return (
        <div className="flex flex-col gap-1.5">
          <span className="text-caption text-muted">{field.label}</span>
          <span className="text-body text-ink break-words">{value}</span>
        </div>
      );
    default:
      return <TextField label={field.label} value={value} onChange={onChange} error={error} />;
  }
}

/** 날짜 칸 — 브라우저 날짜 칸이라 완성된 yyyy-mm-dd만 나간다(P1). 「오늘」 값·글자는 서버가 준다(결정 14-1). */
function DateControl({
  field,
  value,
  today,
  onChange,
}: {
  field: FormField;
  value: string;
  today: Today | null;
  onChange: (value: string) => void;
}) {
  const id = useId();
  const error = field.error || null;
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-caption text-muted">
        {field.label}
      </label>
      <div className="flex items-center gap-2">
        <input
          id={id}
          type="date"
          value={DATE_VALUE.test(value) ? value : ""}
          onChange={(event) => onChange(event.target.value)}
          aria-invalid={error ? true : undefined}
          className={
            "block h-12 min-w-0 flex-1 rounded-chip bg-sunken px-4 text-strong text-ink " +
            (error ? "border-2 border-danger-dot" : "border-0")
          }
        />
        {field.today && today ? (
          <Button variant="round" onClick={() => onChange(today.value)}>
            {today.label}
          </Button>
        ) : null}
      </div>
      {error ? <p className="m-0 text-small font-bold text-danger">{error}</p> : null}
    </div>
  );
}

/** 표 칸 — 열마다 글자 칸(읽기 전용 열은 글자만) + 줄 끝 「빼기」. 줄은 확장이 낸다(결정 14-3). */
function TableControl({
  field,
  rows,
  onRows,
}: {
  field: FormField;
  rows: TableValue[];
  onRows: (rows: TableValue[]) => void;
}) {
  const labelId = useId();
  const columns = field.columns ?? [];
  const update = (index: number, next: TableValue) => onRows(rows.map((row, i) => (i === index ? next : row)));
  return (
    <div className="flex flex-col gap-1.5">
      <span id={labelId} className="text-caption text-muted">
        {field.label}
      </span>
      {rows.length === 0 ? (
        <p className="m-0 text-small text-muted">줄이 없습니다</p>
      ) : (
        <table aria-labelledby={labelId} className="w-full border-collapse text-body">
          <thead>
            <tr>
              {columns.map((column) => (
                <th key={column.name} scope="col" className="px-1 pb-1 text-left text-caption font-normal text-muted">
                  {column.label}
                </th>
              ))}
              <th scope="col" className="w-12 px-1 pb-1 text-center text-caption font-normal text-muted">
                빼기
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={row.key} className={row.removed ? "opacity-45" : ""}>
                {columns.map((column) => (
                  <td key={column.name} className="px-1 py-0.5">
                    {column.readonly ? (
                      <span className="break-words whitespace-pre-wrap">{row.cells?.[column.name] ?? ""}</span>
                    ) : (
                      <input
                        aria-label={column.label + " " + (index + 1)}
                        value={row.cells?.[column.name] ?? ""}
                        onChange={(event) =>
                          update(index, { ...row, cells: { ...row.cells, [column.name]: event.target.value } })
                        }
                        className="block h-10 w-full rounded-chip border-0 bg-sunken px-3 text-body text-ink"
                      />
                    )}
                  </td>
                ))}
                <td className="px-1 py-0.5 text-center">
                  <input
                    type="checkbox"
                    aria-label={index + 1 + "번째 줄 빼기"}
                    checked={row.removed ?? false}
                    onChange={(event) => update(index, { ...row, removed: event.target.checked })}
                    className="size-5 accent-primary"
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
