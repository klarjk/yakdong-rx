// 처방전 화면(`#/prescription`) — 진입 파일. 001-N7이 채운다. 파일 이름·기본 내보내기를 바꾸지 않는다.
//
// 사양서 3-1의 배치. 화면은 계산하지 않는다 — 숫자는 사람이 친 문자열이거나 서버가 준 문자열이다
// (ADR-002 3). 저장·발행·지우기는 서버 응답이 오기 전에 결과를 보이지 않는다(3-7).
//
// `#/prescription?id=<처방 번호>`는 저장된 처방을, `?patient=<환자 번호>`는 그 환자의 새 처방을 연다
// (되돌리기·환자 화면이 쓴다). 열고 나면 질의를 지운다.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { useBoot, useEditStatus, useExtTarget } from "@/app/session";
import { Button, Card, ConfirmDialog, Notice, TextField, type NoticeTone } from "@/components/ui";
import { ListButton, ListPanel, useListRows, type PanelNotice } from "@/features/ext/ListSlot";
import { useSlots, type ExtRow } from "@/features/ext/slots";
import FormulaPanel from "@/features/formula/FormulaPanel";

import {
  initialState,
  isDirty,
  keepState,
  keptState,
  reducer,
  toServer,
  type PatientRef,
  type PendingPatient,
} from "./draft";
import { HerbTable } from "./HerbTable";
import { PatientDialog, type PatientPreset } from "./PatientDialog";
import { KindCard, LiquidCard, MemoRow, PaymentRow, TagsCard } from "./SideCards";
import { usePreview } from "./usePreview";

type Options = components["schemas"]["Options"];

type Shown = {
  tone: NoticeTone;
  title: string;
  items?: ReadonlyArray<string>;
  /** 「발행 폴더 열기」 단추를 붙인다. */
  folder?: boolean;
};

const SAVE_FAILED = "저장하지 못했습니다. 넣은 내용은 그대로 있습니다.";
const EXPORT_FAILED = "발행하지 못했습니다. 처방은 저장되어 있습니다.";
const LIQUID_BLANK = "지금 입력으로는 총물량을 계산할 수 없어 빈 칸으로 바꿨습니다.";

// 새 자료 폴더 알림을 닫으면 그 실행 동안 다시 안 나온다(사양서 2-13).
let bootNoticeClosed = false;

export default function PrescriptionPage() {
  const { data: options, isError } = useQuery({
    queryKey: ["prescription", "options"],
    queryFn: async () => {
      const { data } = await api.GET("/api/prescription/options");
      if (!data) throw new Error("options");
      return data;
    },
  });
  return (
    <section aria-labelledby="prescription-title" className="flex h-full flex-col">
      <h1 id="prescription-title" className="sr-only">
        처방전
      </h1>
      {options ? (
        <Editor options={options} />
      ) : isError ? (
        <div className="p-7">
          <Notice tone="error" title="처방전 화면을 열지 못했습니다. 앱을 다시 시작해 주세요." />
        </div>
      ) : null}
    </section>
  );
}

function Editor({ options }: { options: Options }) {
  const [state, dispatch] = useReducer(reducer, options.new_draft, (draft) => keptState() ?? initialState(draft));
  const dirty = isDirty(state);
  const dirtyRef = useRef(dirty);
  dirtyRef.current = dirty;
  useEffect(() => keepState(state), [state]);

  const { set: setEditStatus } = useEditStatus();
  useEffect(() => {
    setEditStatus(
      dirty ? { kind: "dirty" } : state.savedAt ? { kind: "saved", at: state.savedAt } : { kind: "none" },
    );
  }, [dirty, state.savedAt, setEditStatus]);

  const [composing, setComposing] = useState(false);
  const preview = usePreview(state.draft, state.revision, composing);
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const boot = useBoot();

  const [notice, setNotice] = useState<Shown | null>(null);
  const [liquidNotice, setLiquidNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<"save" | "export" | "delete" | null>(null);
  const [switching, setSwitching] = useState(false);
  const [warnings, setWarnings] = useState<ReadonlyArray<string> | null>(null);
  const [patientOpen, setPatientOpen] = useState(false);
  const [formulaOpen, setFormulaOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [discard, setDiscard] = useState<{ run: () => void } | null>(null);
  const [bootClosed, setBootClosed] = useState(bootNoticeClosed);
  /** 저장 거절이 가리킨 칸(등록 전 이름 칸의 오류 표현). */
  const [fieldError, setFieldError] = useState<{ field: "chart_no" | "name"; message: string } | null>(null);

  // ── 확장 목록 자리(ADR-004 §5-2, 사양서 2절) ─────────────────────────────────
  const slots = useSlots();
  const listSlot = slots.list;
  const listView = useListRows(listSlot?.ext_id ?? null, listSlot?.poll_seconds ?? 5);
  // auto: 환자가 없는 새 처방이면 열려 있다. 사람이 닫거나 연 뒤로는 그 처방 동안 그 뜻을 따른다.
  const [listChoice, setListChoice] = useState<"auto" | "open" | "closed">("auto");
  const [listNotice, setListNotice] = useState<PanelNotice | null>(null);
  const [pickingRef, setPickingRef] = useState<string | null>(null);
  const [preset, setPreset] = useState<PatientPreset | null>(null);
  const listOpen =
    listSlot !== null &&
    !formulaOpen &&
    (listChoice === "open" ||
      (listChoice === "auto" && state.patient === null && state.pending === null && state.prescriptionId === null));

  /** 저장 안 한 편집이 있으면 묻고 나서 한다. */
  const guard = useCallback((run: () => void) => {
    if (dirtyRef.current) setDiscard({ run });
    else run();
  }, []);

  const startFor = useCallback(
    (patient: PatientRef | null, pending: PendingPatient | null = null) => {
      dispatch({ type: "start", draft: options.new_draft, patient, pending });
      setNotice(null);
      setLiquidNotice(null);
      setFieldError(null);
      setListNotice(null);
      setListChoice("auto");
    },
    [options.new_draft],
  );

  // 커스텀 단추의 대상 — 번호만 알린다(ADR-004 §2).
  const { set: setExtTarget } = useExtTarget();
  useEffect(() => {
    setExtTarget({
      patientId: state.patient?.id ?? null,
      pickId: state.pending?.pickId ?? null,
      prescriptionId: state.prescriptionId,
      saved: state.prescriptionId !== null && !dirty,
    });
  }, [state.patient?.id, state.pending?.pickId, state.prescriptionId, dirty, setExtTarget]);
  useEffect(
    () => () => setExtTarget({ patientId: null, pickId: null, prescriptionId: null, saved: false }),
    [setExtTarget],
  );

  const pickSeq = useRef(0);
  const revisionRef = useRef(state.revision);
  revisionRef.current = state.revision;
  const pickRow = async (row: ExtRow) => {
    if (listSlot === null) return;
    // 마지막에 누른 줄만 반영한다. 기다리는 사이에 더 친 글자가 있으면 덮지 않는다.
    const mine = ++pickSeq.current;
    const atRevision = revisionRef.current;
    setPickingRef(row.ref);
    setListNotice(null);
    try {
      const { data } = await api.POST("/api/ext/{ext_id}/list/pick", {
        params: { path: { ext_id: listSlot.ext_id } },
        body: { ref: row.ref },
      });
      if (mine !== pickSeq.current) return;
      if (revisionRef.current !== atRevision) {
        setListNotice({ tone: "manual", title: "기다리는 사이에 편집이 바뀌었습니다 — 다시 골라 주세요." });
        return;
      }
      if (!data) {
        setListNotice({ tone: "error", title: "서버에 닿지 못했습니다. 잠시 뒤 다시 해 주세요." });
        return;
      }
      switch (data.status) {
        case "found":
          if (data.patient) startFor(data.patient);
          break;
        case "new":
          startFor(null, { pickId: data.pick_id, chartNo: data.chart_no, name: data.name });
          break;
        case "invalid":
          setListNotice({ tone: "manual", title: "이 줄에는 차트번호가 없습니다." });
          break;
        case "gone":
          setListNotice({ tone: "manual", title: "목록이 바뀌었습니다 — 다시 골라 주세요." });
          break;
        case "pending_cleanup":
          setListNotice({
            tone: "manual",
            title: "이 차트번호는 정리를 기다리는 환자와 겹칩니다 — 환자 화면에서 먼저 정리해 주세요.",
            action: (
              <Button variant="soft" onClick={() => void navigate("/patients")}>
                환자 화면으로
              </Button>
            ),
          });
          break;
        case "ambiguous":
          setPreset({ kind: "ambiguous", chartNo: data.chart_no, registered: data.patient ?? null });
          setPatientOpen(true);
          break;
        case "mismatch":
          if (data.patient) {
            setPreset({ kind: "mismatch", waitingName: data.name, registered: data.patient });
            setPatientOpen(true);
          }
          break;
        default:
          // busy·no_answer·broken — 확장이 답하지 못했다
          setListNotice({ tone: "error", title: data.message || "서버에 닿지 못했습니다. 잠시 뒤 다시 해 주세요." });
      }
    } catch {
      if (mine === pickSeq.current)
        setListNotice({ tone: "error", title: "서버에 닿지 못했습니다. 잠시 뒤 다시 해 주세요." });
    } finally {
      if (mine === pickSeq.current) setPickingRef(null);
    }
  };

  // ── 질의로 열기 ───────────────────────────────────────────────────────────
  const [params, setParams] = useSearchParams();
  useEffect(() => {
    const id = Number(params.get("id"));
    const patientId = Number(params.get("patient"));
    if (!id && !patientId) return;
    setParams({}, { replace: true });
    guard(async () => {
      try {
        if (id) {
          const { data } = await api.GET("/api/prescription/{prescription_id}", {
            params: { path: { prescription_id: id } },
          });
          if (data) {
            dispatch({ type: "open", prescription: data });
            setNotice(null);
            setLiquidNotice(null);
          } else setNotice({ tone: "error", title: "처방을 찾지 못했습니다." });
        } else {
          const { data } = await api.GET("/api/patients/{patient_id}", {
            params: { path: { patient_id: patientId } },
          });
          if (data) startFor(data);
          else setNotice({ tone: "error", title: "환자를 찾지 못했습니다." });
        }
      } catch {
        setNotice({ tone: "error", title: "서버에 닿지 못했습니다. 잠시 뒤 다시 해 주세요." });
      }
    });
  }, [params, setParams, guard, startFor]);

  useEffect(() => {
    if (state.draft.liquid_source === "auto") setLiquidNotice(null);
  }, [state.draft.liquid_source]);

  // ── 자동 → 직접 입력 ──────────────────────────────────────────────────────
  const switchToManual = async () => {
    setSwitching(true);
    try {
      // 지금 판의 미리보기 응답만 쓴다. 기다리는 사이에 판이 바뀌면 다시 묻는다(ADR-002 3-3).
      for (let attempt = 0; attempt < 3; attempt += 1) {
        const result = await preview.current();
        if (result === "stale") continue;
        const exact = result?.liquid_exact;
        if (exact) {
          dispatch({ type: "toManual", values: [exact[0] ?? "", exact[1] ?? ""] });
          setLiquidNotice(null);
          return;
        }
        break;
      }
      dispatch({ type: "toManual", values: ["", ""] });
      setLiquidNotice(LIQUID_BLANK);
    } finally {
      setSwitching(false);
    }
  };

  // ── 저장 ──────────────────────────────────────────────────────────────────
  const save = async (confirmWarnings: boolean) => {
    if (state.patient === null && state.pending === null) return;
    const atRevision = state.revision;
    setBusy("save");
    setNotice(null);
    setFieldError(null);
    try {
      const { data, error, response } = await api.POST("/api/prescription", {
        body: {
          prescription_id: state.prescriptionId,
          ...(state.patient
            ? { patient_id: state.patient.id }
            : { new_patient: { pick_id: state.pending!.pickId, name: state.pending!.name } }),
          confirm_warnings: confirmWarnings,
          draft: toServer(state.draft),
        },
      });
      if (data) {
        setWarnings(null);
        dispatch({ type: "saved", prescription: data.prescription, savedAt: data.saved_at, atRevision });
        void queryClient.invalidateQueries({ queryKey: ["prescription"] });
      } else if (response.status === 409 && error && "warnings" in error) {
        setWarnings(error.warnings);
      } else if (response.status === 422 && error && "blocking" in error) {
        setWarnings(null);
        setNotice({ tone: "error", title: "저장할 수 없습니다", items: error.blocking });
        if ("field" in error && error.field)
          setFieldError({ field: error.field, message: error.blocking[0] ?? "" });
      } else {
        setWarnings(null);
        setNotice({ tone: "error", title: SAVE_FAILED });
      }
    } catch {
      setWarnings(null);
      setNotice({ tone: "error", title: SAVE_FAILED, items: ["서버에 닿지 못했습니다."] });
    } finally {
      setBusy(null);
    }
  };

  // ── 발행 ──────────────────────────────────────────────────────────────────
  const publish = async () => {
    if (state.prescriptionId === null) return;
    setBusy("export");
    setNotice(null);
    try {
      const { data, error } = await api.POST("/api/prescription/{prescription_id}/export", {
        params: { path: { prescription_id: state.prescriptionId } },
      });
      if (data) {
        setNotice(
          data.opened
            ? { tone: "success", title: `발행했습니다 — ${data.file_name}`, items: data.warnings }
            : {
                tone: "manual",
                title: "파일은 만들었지만 열지 못했습니다.",
                items: [data.file_name, ...data.warnings],
                folder: true,
              },
        );
      } else {
        setNotice({
          tone: "error",
          title: EXPORT_FAILED,
          items: error && "message" in error ? [error.message] : [],
        });
      }
    } catch {
      setNotice({ tone: "error", title: EXPORT_FAILED, items: ["서버에 닿지 못했습니다."] });
    } finally {
      setBusy(null);
    }
  };

  const openFolder = async () => {
    try {
      const { data } = await api.POST("/api/prescription/export-folder/open");
      if (data?.opened) return;
    } catch {
      // 아래 알림으로 알린다
    }
    setNotice({ tone: "error", title: "발행 폴더를 열지 못했습니다. 설정의 저장 폴더를 확인해 주세요." });
  };

  // ── 지우기 ────────────────────────────────────────────────────────────────
  const remove = async () => {
    if (state.prescriptionId === null || state.patient === null) return;
    setBusy("delete");
    try {
      const { data, error } = await api.POST("/api/prescription/{prescription_id}/delete", {
        params: { path: { prescription_id: state.prescriptionId } },
        body: { patient_id: state.patient.id },
      });
      setDeleteOpen(false);
      if (data) {
        startFor(state.patient);
        setNotice({ tone: "success", title: data.message });
        void queryClient.invalidateQueries({ queryKey: ["prescription"] });
      } else {
        setNotice({
          tone: "error",
          title: "지우지 못했습니다.",
          items: error && "message" in error ? [error.message] : [],
        });
      }
    } catch {
      setDeleteOpen(false);
      setNotice({ tone: "error", title: "지우지 못했습니다.", items: ["서버에 닿지 못했습니다."] });
    } finally {
      setBusy(null);
    }
  };

  const pickPatient = (patient: PatientRef) => {
    setPatientOpen(false);
    setFieldError(null);
    if (preset !== null) {
      // 목록 줄에서 온 열기 — 편집 확인은 줄을 누를 때 이미 지났다. 그 환자의 새 처방이다.
      setPreset(null);
      startFor(patient);
      return;
    }
    // 저장된 처방에서 환자를 바꾸면 그 환자의 새 처방으로 시작한다 — 남의 처방을 덮지 않는다.
    if (state.prescriptionId === null) dispatch({ type: "patient", patient });
    else guard(() => startFor(patient));
  };

  const { draft } = state;
  const showBootNotice =
    !bootClosed && (boot?.notices.some((n) => n.code === "db_created") ?? false);
  const exportBlocked = state.prescriptionId === null || dirty || state.deleted;

  return (
    <div
      className="flex min-h-0 flex-1 flex-col"
      onCompositionStart={() => setComposing(true)}
      onCompositionEnd={() => setComposing(false)}
    >
      {showBootNotice ? (
        <div className="flex items-center gap-3 bg-surface-soft px-7 py-2.5">
          <span className="text-body">
            처음 실행했습니다. 설정에서 우리 한의원 기준(환산 1돈·약종·계산식)을 먼저 맞춰 주세요.
          </span>
          <Button variant="soft" onClick={() => void navigate("/settings")}>
            설정으로
          </Button>
          <Button
            variant="icon"
            aria-label="알림 닫기"
            className="ml-auto"
            onClick={() => {
              bootNoticeClosed = true;
              setBootClosed(true);
            }}
          >
            <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
              <path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" strokeWidth="1.75" fill="none" />
            </svg>
          </Button>
        </div>
      ) : null}

      {/* 가져온 처방 경고 띠(ADR-003 6-7) — 막지 않고 알리기만 한다. 다시 저장하면 서버가 거짓으로 돌려준다. */}
      {state.importedOriginal ? (
        <div role="status" className="bg-manual-soft px-7 py-2.5 text-body text-manual-ink">
          엑셀에서 가져온 처방입니다. 화면의 그램·약재총량은 지금 설정으로 다시 계산한 값이라 원본과 다를 수 있습니다.
          저장된 값과 발행되는 값은 원본 파일 값이고, 다시 저장하면 계산한 값으로 바뀝니다(이전 값은 이력에 남습니다).
          원본에 총물량이 없던 처방은 총물량을 넣어야 다시 저장할 수 있습니다.
        </div>
      ) : null}

      {/* 등록 전 띠(ADR-004 §5-3) */}
      {state.pending && listSlot ? (
        <div role="status" className="bg-surface-soft px-7 py-2.5 text-body">
          <b className="text-primary">등록 전</b> 저장하면 이 환자가 새로 등록됩니다. 차트번호는 {listSlot.title}에서
          온 값이라 여기서 고칠 수 없습니다.
        </div>
      ) : null}

      {/* 환자·처방 줄 */}
      <div className="flex items-end gap-4 border-b border-line-strong bg-surface px-7 py-3">
        {state.pending ? (
          <>
            <TextField
              label="차트번호"
              value={state.pending.chartNo}
              onChange={() => undefined}
              readOnly
              className="w-35"
              inputClassName="bg-bg! text-muted!"
            />
            <TextField
              label="이름"
              value={state.pending.name}
              onChange={(name) => dispatch({ type: "pendingName", name })}
              error={fieldError?.field === "name" ? fieldError.message : null}
              className="w-45"
            />
            <Button variant="round" disabled={busy !== null} onClick={() => setPatientOpen(true)}>
              환자 바꾸기
            </Button>
          </>
        ) : state.patient ? (
          <div className="flex items-center gap-3 rounded-pill bg-surface-soft py-1.5 pr-2 pl-1.5">
            <span
              aria-hidden="true"
              className="flex size-12 items-center justify-center rounded-pill bg-primary text-title font-extrabold text-white"
            >
              {state.patient.name.slice(0, 1)}
            </span>
            <span className="flex flex-col">
              <span className="text-title font-extrabold">{state.patient.name}</span>
              <span className="text-small text-muted">
                차트번호 {state.patient.chart_no}
                {state.recorded?.name_changed
                  ? ` · 처방 당시 ${state.recorded.patient_no} ${state.recorded.patient_name}`
                  : null}
              </span>
            </span>
            <Button variant="round" disabled={busy !== null} onClick={() => setPatientOpen(true)}>
              환자 바꾸기
            </Button>
          </div>
        ) : (
          // 오른쪽 「서식 불러오기」와 같은 모양. 기존 환자 목록은 메뉴 「불러오기」 화면이다.
          <Button variant="outline" disabled={busy !== null} onClick={() => setPatientOpen(true)}>
            새로 입력
          </Button>
        )}
        {listSlot ? (
          <ListButton
            title={listSlot.title}
            view={listView}
            expanded={listOpen}
            disabled={busy !== null}
            onClick={() => {
              if (listOpen) setListChoice("closed");
              else {
                setFormulaOpen(false);
                setListChoice("open");
              }
            }}
          />
        ) : null}
        <TextField
          label="처방일"
          calendar
          value={draft.pres_date}
          onChange={(value) => dispatch({ type: "field", field: "pres_date", value })}
          className="w-44"
        />
        <TextField
          label="처방명"
          value={draft.formula_name}
          onChange={(value) => dispatch({ type: "field", field: "formula_name", value })}
          className="min-w-0 flex-1"
          inputClassName="text-title font-extrabold"
        />
        <TextField
          label="출전"
          value={draft.formula_source}
          onChange={(value) => dispatch({ type: "field", field: "formula_source", value })}
          className="w-30"
        />
        <Button
          variant="outline"
          disabled={busy !== null}
          onClick={() => {
            if (listOpen) setListChoice("closed");
            setFormulaOpen(true);
          }}
          aria-expanded={formulaOpen}
        >
          서식 불러오기
        </Button>
      </div>

      {/* 본문 두 칸 */}
      <div className="flex min-h-0 flex-1 gap-5 px-7 py-4.5">
        <div className="relative flex min-h-0 min-w-0 flex-1 flex-col">
          <HerbTable
            draft={draft}
            preview={preview.data}
            pending={preview.pending}
            dispatch={dispatch}
            fill={listSlot === null}
          />
          {listOpen ? (
            <ListPanel
              view={listView}
              notice={listNotice}
              pendingRef={pickingRef}
              onPick={(row) => guard(() => void pickRow(row))}
              onClose={() => setListChoice("closed")}
            />
          ) : null}
          {formulaOpen ? (
            <Card
              className="absolute inset-0 flex flex-col"
              title="처방 서식"
              aside={
                <Button
                  variant="icon"
                  aria-label="처방 서식 닫기"
                  className="size-12! text-muted!"
                  onClick={() => setFormulaOpen(false)}
                >
                  <svg viewBox="0 0 16 16" width="24" height="24" aria-hidden="true">
                    <path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" strokeWidth="2" fill="none" />
                  </svg>
                </Button>
              }
            >
              <FormulaPanel
                draft={draft}
                onApply={(formula, memo) => {
                  dispatch({ type: "apply", formula, memo });
                  setFormulaOpen(false);
                }}
              />
            </Card>
          ) : null}
        </div>

        <div className="flex w-125 shrink-0 flex-col gap-3.5 overflow-auto">
          <KindCard draft={draft} kinds={options.kinds} dispatch={dispatch} />
          <LiquidCard
            draft={draft}
            preview={preview.data}
            pending={preview.pending}
            switching={switching}
            notice={liquidNotice}
            liquid2Enabled={options.liquid2_enabled}
            onManual={() => void switchToManual()}
            dispatch={dispatch}
          />
          <TagsCard
            draft={draft}
            cautionItems={options.caution_items}
            referenceItems={options.reference_items}
            dispatch={dispatch}
          />
          <MemoRow key={`memo-${state.baseRevision}`} draft={draft} dispatch={dispatch} />
          <PaymentRow draft={draft} dispatch={dispatch} />

          <div className="mt-auto flex flex-col gap-2">
            {state.deleted ? (
              <Notice tone="info" title="지운 처방입니다. 되돌리기 화면에서 되살린 뒤 고칠 수 있습니다." />
            ) : null}
            {notice ? (
              <Notice
                tone={notice.tone}
                title={notice.title}
                items={notice.items}
                action={
                  notice.folder ? (
                    <Button variant="soft" onClick={() => void openFolder()}>
                      발행 폴더 열기
                    </Button>
                  ) : undefined
                }
              />
            ) : null}
            {state.changedAfterSave && dirty ? (
              <p className="m-0 text-small text-muted">저장 후 바뀐 내용이 있습니다.</p>
            ) : null}
            <div className="flex gap-3">
              <Button
                variant="primary"
                className="flex-1"
                disabled={busy !== null || (state.patient === null && state.pending === null)}
                onClick={() => void save(false)}
              >
                {busy === "save" ? "저장 중…" : "저장"}
              </Button>
              <Button
                variant="ink"
                className="flex-1"
                disabled={busy !== null || exportBlocked}
                onClick={() => void publish()}
              >
                {busy === "export" ? "발행 중…" : "발행"}
              </Button>
            </div>
            {state.patient === null && state.pending === null ? (
              <p className="m-0 text-small text-muted">환자를 고른 뒤 저장할 수 있습니다.</p>
            ) : exportBlocked && !state.deleted ? (
              <p className="m-0 text-small text-muted">저장한 뒤 발행할 수 있습니다.</p>
            ) : null}
            {state.prescriptionId !== null && !state.deleted ? (
              <Button
                variant="soft"
                className="self-end"
                disabled={busy !== null}
                onClick={() => guard(() => setDeleteOpen(true))}
              >
                이 처방 지우기
              </Button>
            ) : null}
          </div>
        </div>
      </div>

      <PatientDialog
        open={patientOpen}
        preset={preset}
        onCancel={() => {
          setPatientOpen(false);
          setPreset(null);
        }}
        onPick={pickPatient}
      />
      <ConfirmDialog
        open={warnings !== null}
        title="확인해 주세요"
        cancelLabel="돌아가 고치기"
        confirmLabel="이대로 저장"
        onCancel={() => setWarnings(null)}
        onConfirm={() => void save(true)}
        busy={busy === "save"}
      >
        <ul className="m-0 list-disc pl-5">
          {(warnings ?? []).map((warning, index) => (
            <li key={index}>{warning}</li>
          ))}
        </ul>
      </ConfirmDialog>
      <ConfirmDialog
        open={deleteOpen}
        title="이 처방을 지울까요?"
        cancelLabel="그만두기"
        confirmLabel="지우기"
        onCancel={() => setDeleteOpen(false)}
        onConfirm={() => void remove()}
        busy={busy === "delete"}
      >
        지운 처방은 되돌리기 화면에서 되살릴 수 있습니다.
      </ConfirmDialog>
      <ConfirmDialog
        open={discard !== null}
        title="저장하지 않은 편집이 있습니다"
        cancelLabel="돌아가기"
        confirmLabel="버리고 진행"
        onCancel={() => setDiscard(null)}
        onConfirm={() => {
          const next = discard;
          setDiscard(null);
          next?.run();
        }}
      >
        지금 넣은 내용은 사라집니다.
      </ConfirmDialog>
    </div>
  );
}
