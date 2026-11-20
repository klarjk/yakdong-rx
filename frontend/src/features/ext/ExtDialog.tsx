// 확장 대화상자 — 서버가 준 서술을 그린다(사양서 5절, ADR-004 §4-3·§4-3-1).
//
// - 화면은 값을 검증·변환하지 않는다. 칸 값은 문자열 그대로 `inputs`에 싣는다.
// - `change`·`lookup`은 편집 판 번호(`revision`)를 실어 보내고, 응답의 판 번호가 지금과 같을 때만 반영한다.
//   한글 조합 중에는 보내지 않고 250ms 늦춘다.
// - `confirm`은 화면이 다시 보내지 않는다. 결과를 모르면(unknown·요청 실패·60초) 확인 단추를 잠근 채 남긴다.
// - 제목·칸 이름·단추 글자는 전부 서술에서 온다. 본체가 쥔 글자는 틀의 문구뿐이다.
import { Dialog } from "@base-ui/react/dialog";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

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

function inputsOf(form: Form | null, values: Record<string, string>): Record<string, string> {
  if (form === null) return {};
  const out: Record<string, string> = {};
  for (const field of form.fields ?? []) {
    if (field.kind !== "readonly") out[field.name] = values[field.name] ?? "";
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
    revision.current += 1;
    setRequestError(null);
    if (out.prior) {
      setView({ kind: "prior", prior: out.prior });
    } else if (out.screen?.kind === "form") {
      lastForm.current = out.screen;
      setValues(valuesOf(out.screen));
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
      const out = await post({ intent, inputs: inputsOf(lastForm.current, valuesRef.current) });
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

  /** Esc·바깥 누름·「그만두기」. */
  const dismiss = () => {
    if (pending === "confirm") return; // 실행 중에는 닫을 수 없다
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
              suggestions={suggestions}
              pending={pending}
              requestError={requestError}
              composing={composing}
              onValue={setValue}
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
    </Dialog.Root>
  );
}

function Body({
  view,
  values,
  suggestions,
  pending,
  requestError,
  composing,
  onValue,
  onNext,
  onBack,
  onCancel,
  onConfirm,
  onAcknowledge,
  onClose,
}: {
  view: View;
  values: Record<string, string>;
  suggestions: Record<string, string[]>;
  pending: Intent | null;
  requestError: string | null;
  composing: React.RefObject<boolean>;
  onValue: (field: FormField, value: string) => void;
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
          <Button data-autofocus variant="outline" onClick={onClose} disabled={pending !== null}>
            닫기
          </Button>
          <Button variant="primary" className="h-11.5" onClick={onAcknowledge} disabled={pending !== null}>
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
                  <li key={index}>{reason}</li>
                ))}
              </ul>
            </div>
          ) : null}
          {screen.intro ? <p className="m-0 mb-3 text-small text-muted">{screen.intro}</p> : null}
          <div className="grid grid-cols-2 gap-3">
            {(screen.fields ?? []).map((field) => (
              <div key={field.name} data-field={field.name} className={field.width === "half" ? "" : "col-span-2"}>
                <FieldControl
                  field={field}
                  value={values[field.name] ?? ""}
                  suggestions={suggestions[field.name]}
                  onChange={(next) => onValue(field, next)}
                />
                {field.help ? <p className="m-0 mt-1 text-caption text-muted">{field.help}</p> : null}
              </div>
            ))}
          </div>
        </div>
        {errorLine}
        <div data-actions className="mt-4.5 flex justify-end gap-2.5">
          <Button variant="round" className="h-11.5" onClick={onCancel}>
            {buttons?.cancel || "그만두기"}
          </Button>
          {buttons?.back ? (
            <Button variant="outline" onClick={onBack} disabled={pending === "back" || pending === "next"}>
              {buttons.back_label || "이전"}
            </Button>
          ) : null}
          <Button
            variant="primary"
            className="h-11.5"
            onClick={onNext}
            disabled={pending === "next" || pending === "back"}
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
                  <dd className="m-0 text-body font-bold break-words">{pair.value}</dd>
                </div>
              ))}
            </dl>
          ) : null}
          {screen.warning ? (
            <p className="m-0 mt-4 rounded-field bg-manual-soft px-4 py-3 font-bold text-manual-ink">{screen.warning}</p>
          ) : null}
        </div>
        {errorLine}
        <div data-actions className="mt-4.5 flex justify-end gap-2.5">
          <Button data-autofocus variant="outline" onClick={onBack} disabled={running || pending === "back"}>
            돌아가 고치기
          </Button>
          <Button variant="primary" className="h-11.5" onClick={onConfirm} disabled={running || pending === "back"}>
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
          <p className="m-0 mt-1 text-small">{screen.message || UNKNOWN.message}</p>
        </div>
        <div data-actions className="mt-4.5 flex justify-end gap-2.5">
          {lockedLabel ? (
            <Button
              variant="primary"
              className="h-11.5 opacity-45"
              aria-disabled="true"
              tabIndex={-1}
              onClick={() => undefined}
            >
              {lockedLabel}
            </Button>
          ) : null}
          <Button data-autofocus variant="round" className="h-11.5" onClick={onClose}>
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
          <p className={`m-0 text-small ${screen.title ? "mt-1" : `font-bold ${ok ? "text-primary" : "text-danger"}`}`}>
            {screen.message}
          </p>
        ) : null}
      </div>
      <div data-actions className="mt-4.5 flex justify-end">
        <Button data-autofocus variant="primary" className="h-11.5" onClick={onClose}>
          닫기
        </Button>
      </div>
    </>
  );
}

function FieldControl({
  field,
  value,
  suggestions,
  onChange,
}: {
  field: FormField;
  value: string;
  suggestions: string[] | undefined;
  onChange: (value: string) => void;
}) {
  const error = field.error || null;
  const options = field.options ?? [];
  switch (field.kind) {
    case "textarea":
      return <Textarea label={field.label} value={value} onChange={onChange} error={error} />;
    case "date":
      return <TextField label={field.label} value={value} onChange={onChange} error={error} calendar />;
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
