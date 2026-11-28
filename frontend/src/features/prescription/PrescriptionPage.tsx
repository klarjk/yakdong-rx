// 처방전 화면(`#/prescription`) — 진입 파일. 파일 이름·기본 내보내기를 바꾸지 않는다.
//
// console-look 사양서 3절의 3열 배치: ① 지면(엑셀 서식 그대로) ② 서식 찾기·과거 처방·결과 자리·단추 ③ 환자 카드·목록 자리.
// 창 폭과 무관하게 언제나 3열이다(3-6). 화면은 계산하지 않는다 — 숫자는 사람이 친 문자열이거나
// 서버가 준 문자열이다(ADR-002 3). 저장·발행·지우기는 서버 응답이 오기 전에 결과를 보이지 않는다(3-7).
//
// - 저장·발행·삭제·서식 저장의 확인과 결과는 대화상자가 아니라 단추 **위** 결과 자리에 줄글로 낸다. 단추는 열 맨 아래에
//   붙어 있고 줄글이 뜨고 사라져도 움직이지 않는다(P19·P20).
// - 과거 처방 줄을 누르면 복사한 새 처방이다(ADR-004 결정 17-1). 저장된 처방을 여는 길은 `?id=`다.
// - 처방일·금액은 칸을 벗어나면 서버의 정리 문자열로 바뀐다 — 칸의 글자가 요청 때와 같을 때만이고 편집으로 세지 않는다(17-3).
//
// `#/prescription?id=<처방 번호>`는 저장된 처방을, `?patient=<환자 번호>`는 그 환자의 새 처방을 연다
// (되돌리기·환자 화면이 쓴다). 열고 나면 질의를 지운다.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { useBoot, useEditStatus, useExtTarget } from "@/app/session";
import { Button, ConfirmDialog, Notice } from "@/components/ui";
import { ExtActions } from "@/features/ext/ExtActions";
import { useListRows, type PanelNotice } from "@/features/ext/ListSlot";
import { useSlots, type ExtRow } from "@/features/ext/slots";
import { requestApplied, type FormulaSource } from "@/features/formula/applyRequest";
import FormulaPanel, { MEMO_CHANGED, type PanelResult } from "@/features/formula/FormulaPanel";
import { useCompare, type PendingApply } from "@/features/compare/state";

import {
  initialState,
  isDirty,
  keepState,
  keptState,
  reducer,
  toServer,
  type PatientRef,
  type PendingPatient,
  type TidyField,
} from "./draft";
import { HistoryPanel, type HistoryEntry, type HistoryList } from "./HistoryPanel";
import { ListSlotArea } from "./ListSlotArea";
import { Paper } from "./Paper";
import { PatientCard } from "./PatientCard";
import { PatientDialog, type PatientPreset } from "./PatientDialog";
import { usePreview } from "./usePreview";

type Options = components["schemas"]["Options"];

const SAVE_FAILED = "저장하지 못했습니다. 넣은 내용은 그대로 있습니다.";
const EXPORT_FAILED = "발행하지 못했습니다. 처방은 저장되어 있습니다.";
const LIQUID_BLANK = "지금 입력으로는 총물량을 계산할 수 없어 빈 칸으로 바꿨습니다.";
const UNREACHABLE = "서버에 닿지 못했습니다. 잠시 뒤 다시 해 주세요.";
const NEED_SAVE = "저장한 뒤 발행할 수 있습니다.";
const EDIT_MOVED = "기다리는 사이에 편집이 바뀌었습니다 — 다시 골라 주세요.";

const NO_HISTORY: HistoryList = { entries: [], total: 0, latest_date: null };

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
        <div className="p-6">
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
  // 확인 단추·단축키는 나중에 눌린다 — 그때의 편집 상태를 읽는다.
  const stateRef = useRef(state);
  stateRef.current = state;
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

  /** 결과 자리(단추 위)의 줄글 — 저장·발행·삭제·서식 저장의 확인과 결과. */
  const [result, setResult] = useState<PanelResult | null>(null);
  /** 막힌 확장 단추를 누르려 할 때 — 까닭을 결과 자리 한 줄로(사양서 3-5). */
  const blockedExt = useCallback((reason: string) => setResult({ tone: "info", title: reason }), []);
  const [liquidNotice, setLiquidNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<"save" | "export" | "delete" | null>(null);
  const busyRef = useRef(busy);
  busyRef.current = busy;
  const [switching, setSwitching] = useState(false);
  const [patientOpen, setPatientOpen] = useState(false);
  const [discard, setDiscard] = useState<{ run: () => void } | null>(null);
  const [bootClosed, setBootClosed] = useState(bootNoticeClosed);
  /** 저장 거절이 가리킨 칸(등록 전 이름 칸의 오류 표현). */
  const [fieldError, setFieldError] = useState<{ field: "chart_no" | "name"; message: string } | null>(null);
  const [finding, setFinding] = useState(false);
  const [findError, setFindError] = useState<string | null>(null);

  // ── 과거 처방(가운데 열)·환자 카드의 이력 건수 ─────────────────────────────
  const patientId = state.patient?.id ?? null;
  const history = useQuery({
    queryKey: ["prescription", "patient", patientId],
    enabled: patientId !== null,
    queryFn: async () => {
      const { data } = await api.GET("/api/prescription/patient/{patient_id}", {
        params: { path: { patient_id: patientId! } },
      });
      if (!data) throw new Error("history");
      return data;
    },
  });
  // 「등록 전」 환자는 등록부에 없으니 이력도 없다.
  const historyList = state.pending ? NO_HISTORY : patientId === null ? undefined : history.data;

  // ── 확장 목록 자리(ADR-004 §5-2) — 3열 환자 카드 아래. 목록 부품은 그대로 가져다 놓는다 ──
  const slots = useSlots();
  const listSlot = slots.list;
  const listView = useListRows(listSlot?.ext_id ?? null, listSlot?.poll_seconds ?? 5);
  const [listNotice, setListNotice] = useState<PanelNotice | null>(null);
  const [pickingRef, setPickingRef] = useState<string | null>(null);
  const [preset, setPreset] = useState<PatientPreset | null>(null);

  /** 저장 안 한 편집이 있으면 묻고 나서 한다. */
  const guard = useCallback((run: () => void) => {
    if (dirtyRef.current) setDiscard({ run });
    else run();
  }, []);

  /** 처방이나 환자가 바뀌면 앞 처방에 대한 안내·확인을 거둔다. */
  const clearNotices = useCallback(() => {
    setResult(null);
    setLiquidNotice(null);
    setFieldError(null);
    setListNotice(null);
    setFindError(null);
  }, []);

  const startFor = useCallback(
    (patient: PatientRef | null, pending: PendingPatient | null = null) => {
      dispatch({ type: "start", draft: options.new_draft, patient, pending });
      clearNotices();
    },
    [options.new_draft, clearNotices],
  );

  /**
   * 오늘 처방을 복사한 초안의 원본 번호와 그 초안의 판 번호(ADR-004 결정 17-1). 그 판에서 고치지 않았으면 처방이 필요한
   * 확장 단추의 대상은 원본이다 — 처방일까지 원본과 같아 확장이 읽는 저장값과 화면이 같다. 판이 바뀌면 쓰지 않는다.
   */
  const [copiedToday, setCopiedToday] = useState<{ id: number; revision: number } | null>(null);
  const todayCopy =
    state.prescriptionId === null && copiedToday !== null && copiedToday.revision === state.revision && !dirty
      ? copiedToday.id
      : null;

  // 커스텀 단추의 대상 — 번호만 알린다(ADR-004 §2).
  const { set: setExtTarget } = useExtTarget();
  useEffect(() => {
    setExtTarget({
      patientId: state.patient?.id ?? null,
      pickId: state.pending?.pickId ?? null,
      prescriptionId: state.prescriptionId ?? todayCopy,
      saved: (state.prescriptionId !== null && !dirty) || todayCopy !== null,
    });
  }, [state.patient?.id, state.pending?.pickId, state.prescriptionId, dirty, todayCopy, setExtTarget]);
  useEffect(
    () => () => setExtTarget({ patientId: null, pickId: null, prescriptionId: null, saved: false }),
    [setExtTarget],
  );

  const pickSeq = useRef(0);
  const pickRow = async (row: ExtRow) => {
    if (listSlot === null) return;
    // 마지막에 누른 줄만 반영한다. 기다리는 사이에 더 친 글자가 있으면 덮지 않는다.
    const mine = ++pickSeq.current;
    const atRevision = stateRef.current.revision;
    setPickingRef(row.ref);
    setListNotice(null);
    try {
      const { data } = await api.POST("/api/ext/{ext_id}/list/pick", {
        params: { path: { ext_id: listSlot.ext_id } },
        body: { ref: row.ref },
      });
      if (mine !== pickSeq.current) return;
      if (stateRef.current.revision !== atRevision) {
        setListNotice({ tone: "manual", title: EDIT_MOVED });
        return;
      }
      if (!data) {
        setListNotice({ tone: "error", title: UNREACHABLE });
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
          setListNotice({ tone: "error", title: data.message || UNREACHABLE });
      }
    } catch {
      if (mine === pickSeq.current) setListNotice({ tone: "error", title: UNREACHABLE });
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
            setResult(null);
            setLiquidNotice(null);
          } else setResult({ tone: "error", title: "처방을 찾지 못했습니다." });
        } else {
          const { data } = await api.GET("/api/patients/{patient_id}", {
            params: { path: { patient_id: patientId } },
          });
          if (data) startFor(data);
          else setResult({ tone: "error", title: "환자를 찾지 못했습니다." });
        }
      } catch {
        setResult({ tone: "error", title: UNREACHABLE });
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
        const current = await preview.current();
        if (current === "stale") continue;
        const exact = current?.liquid_exact;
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

  // ── 처방일·금액 정리(ADR-004 결정 17-3) ───────────────────────────────────
  // 칸이 포커스를 잃은 뒤, 그 칸의 지금 글자로 만든 미리보기 응답이 오면 그 칸만 서버의 정리 문자열로 바꾼다.
  // 대조는 판 번호가 아니라 그 칸의 글자다. 교체는 편집으로 세지 않는다(리듀서 `tidy`).
  const tidy = async (field: TidyField) => {
    const sent = stateRef.current.draft[field];
    const settled = await preview.settled();
    const value = settled.data?.tidy[field];
    if (value == null || settled.draft?.[field] !== sent) return;
    if (document.activeElement?.getAttribute("data-field") === field) return; // 다시 들어와 치는 중
    dispatch({ type: "tidy", field, from: sent, value });
  };

  // ── 저장 ──────────────────────────────────────────────────────────────────
  const save = async (confirmWarnings: boolean, confirmed?: ReadonlyArray<string>) => {
    const now = stateRef.current;
    if (busyRef.current !== null || (now.patient === null && now.pending === null)) return;
    const atRevision = now.revision;
    setBusy("save");
    setResult(null);
    setFieldError(null);
    try {
      const { data, error, response } = await api.POST("/api/prescription", {
        body: {
          prescription_id: now.prescriptionId,
          ...(now.patient
            ? { patient_id: now.patient.id }
            : { new_patient: { pick_id: now.pending!.pickId, name: now.pending!.name } }),
          confirm_warnings: confirmWarnings,
          draft: toServer(now.draft),
        },
      });
      if (data) {
        dispatch({ type: "saved", prescription: data.prescription, savedAt: data.saved_at, atRevision });
        setResult({ tone: "success", title: "저장했습니다", items: confirmWarnings ? confirmed : undefined });
        void queryClient.invalidateQueries({ queryKey: ["prescription"] });
      } else if (response.status === 409 && error && "warnings" in error) {
        const warnings = error.warnings;
        setResult({
          tone: "manual",
          title: "확인이 필요합니다 — 아직 저장하지 않았습니다",
          items: warnings,
          // 확인은 이 경고를 본 그 판에만 유효하다. 그 뒤에 고쳤으면 확인 없이 다시 보내 서버가 지금 내용으로 다시 본다.
          action: {
            label: "확인하고 저장",
            run: () => void save(stateRef.current.revision === atRevision, warnings),
          },
        });
      } else if (response.status === 422 && error && "blocking" in error) {
        setResult({ tone: "error", title: "저장하지 않았습니다", items: error.blocking });
        if ("field" in error && error.field)
          setFieldError({ field: error.field, message: error.blocking[0] ?? "" });
      } else {
        setResult({ tone: "error", title: SAVE_FAILED });
      }
    } catch {
      setResult({ tone: "error", title: SAVE_FAILED, items: ["서버에 닿지 못했습니다."] });
    } finally {
      setBusy(null);
    }
  };

  // Ctrl/⌘+S가 [저장]을 대신 누른다(P17). 대화상자가 떠 있으면 받지 않는다.
  const saveRef = useRef(save);
  saveRef.current = save;
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey) || event.altKey || event.shiftKey || event.code !== "KeyS") return;
      event.preventDefault();
      if (document.querySelector('[role="dialog"]') === null) void saveRef.current(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // ── 인쇄(console-look 사양서 7절) ─────────────────────────────────────────
  // 화면이 지금 그린 지면(저장 안 한 편집 포함)을 찍는다. 그램·합계는 서버 미리보기 글자라, 미리보기가 지금 판에
  // 닿기 전에는 찍지 않고 기다렸다가 찍는다 — 옛 숫자가 종이에 나가지 않게. 글꼴이 다 실린 뒤에 부른다.
  const [printQueued, setPrintQueued] = useState(false);
  const askPrint = useCallback(() => {
    if (busyRef.current !== null) return;
    setResult(null);
    setPrintQueued(true);
  }, []);
  useEffect(() => {
    // 저장·발행이 도는 중이면 그것이 끝난 화면을 찍는다.
    if (!printQueued || preview.pending || busy !== null) return;
    let gone = false;
    void (async () => {
      await document.fonts?.ready;
      if (gone) return;
      setPrintQueued(false);
      if (preview.data === null) {
        setResult({ tone: "error", title: "계산 값을 받지 못해 인쇄하지 않았습니다. 잠시 뒤 다시 해 주세요." });
        return;
      }
      window.print();
    })();
    return () => {
      gone = true;
    };
  }, [printQueued, preview.pending, preview.data, busy]);

  // Ctrl/⌘+P가 [인쇄]를 대신 누른다(P17). 대화상자가 떠 있으면 받지 않는다.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey) || event.altKey || event.shiftKey || event.code !== "KeyP") return;
      event.preventDefault();
      if (document.querySelector('[role="dialog"]') === null) askPrint();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [askPrint]);

  // ── 발행 ──────────────────────────────────────────────────────────────────
  const publish = async () => {
    const now = stateRef.current;
    // 확인을 띄운 뒤에 고쳤으면 저장된 값과 화면이 다르다 — 발행하지 않는다.
    if (now.prescriptionId === null || isDirty(now) || now.deleted) {
      setResult({ tone: "manual", title: NEED_SAVE });
      return;
    }
    const id = now.prescriptionId;
    const done = now.unexported ? "발행했습니다" : "다시 발행했습니다";
    setBusy("export");
    setResult(null);
    try {
      const { data, error } = await api.POST("/api/prescription/{prescription_id}/export", {
        params: { path: { prescription_id: id } },
      });
      if (data) {
        setResult({ tone: "success", title: `${done} — ${data.file_name}`, items: data.warnings });
        // 미발행 표시는 서버가 다시 준 값으로만 끈다(낙관적 갱신 없음). 목록도 다시 받는다.
        void queryClient.invalidateQueries({ queryKey: ["prescription"] });
        void api
          .GET("/api/prescription/{prescription_id}", { params: { path: { prescription_id: id } } })
          .then(({ data: fresh }) => {
            if (fresh && stateRef.current.prescriptionId === id)
              dispatch({ type: "exported", unexported: fresh.unexported });
          })
          .catch(() => undefined);
      } else {
        setResult({
          tone: "error",
          title: EXPORT_FAILED,
          items: error && "message" in error ? [error.message] : [],
        });
      }
    } catch {
      setResult({ tone: "error", title: EXPORT_FAILED, items: ["서버에 닿지 못했습니다."] });
    } finally {
      setBusy(null);
    }
  };

  const askPublish = () => {
    const { draft } = stateRef.current;
    setResult({
      tone: "manual",
      title: "이 처방을 발행할까요? — 아직 발행하지 않았습니다",
      items: [`${draft.pres_date} ${draft.formula_name}`],
      action: { label: "발행합니다", run: () => void publish() },
    });
  };

  // ── 과거 처방: 복사해 새 처방 쓰기(ADR-004 결정 17-1) ─────────────────────
  const copySeq = useRef(0);
  const copyFrom = async (entry: Pick<HistoryEntry, "id"> & Partial<Pick<HistoryEntry, "date">>) => {
    const patient = stateRef.current.patient;
    if (patient === null) return;
    // 마지막에 누른 줄만 반영한다. 기다리는 사이에 더 친 글자가 있으면 덮지 않는다.
    const mine = ++copySeq.current;
    const atRevision = stateRef.current.revision;
    try {
      const { data, error } = await api.GET("/api/prescription/{prescription_id}/copy", {
        params: { path: { prescription_id: entry.id }, query: { patient_id: patient.id } },
      });
      if (mine !== copySeq.current) return;
      if (stateRef.current.revision !== atRevision) {
        setResult({ tone: "manual", title: EDIT_MOVED });
      } else if (data) {
        // 처방 번호가 없는 새 처방이다 — 저장하면 새 행이 생기고 원본은 바뀌지 않는다.
        dispatch({ type: "start", draft: data.draft, patient: data.patient });
        clearNotices();
        // 오늘 판정은 서버 문자열끼리 — 원본 줄의 처방일과 복사 초안의 처방일(서버가 준 오늘). "start"가 판을 하나 올린다.
        // 날짜가 없는 부름(비교 탭에서 온 복사)은 오늘이 아닌 것으로 본다.
        setCopiedToday(entry.date === data.draft.pres_date ? { id: entry.id, revision: atRevision + 1 } : null);
      } else {
        setResult({
          tone: "error",
          title: error && "message" in error ? error.message : "그 처방을 찾지 못했습니다.",
        });
      }
    } catch {
      if (mine === copySeq.current) setResult({ tone: "error", title: UNREACHABLE });
    }
  };

  // ── 비교 탭에서 온 얹기(ADR-005 결정 4) ───────────────────────────────────
  // 비교 탭의 [얹기]는 참조를 맡기고 이 화면으로 온다. 화면이 열릴 때 한 번만 꺼내고(먼저 비운 뒤 실행 — 다시 그리기로
  // 두 번 얹히지 않게), 출처와 무관하게 저장 안 한 편집 확인(guard)을 지난다(4-3). 길은 출처별 기존 경로 그대로이고,
  // 다른 환자의 과거 처방만 처방명·출전·약재 줄을 얹는 읽기 경로를 쓴다(4-4). 안내는 결과 자리에 한 줄이다.
  const { takePending } = useCompare();
  const applyPicked = async ({ pick, applyAs }: PendingApply) => {
    setResult(null);
    if (pick.kind === "prescription") {
      if (applyAs === "copy") {
        await copyFrom({ id: pick.id });
        return;
      }
      try {
        const { data, error } = await api.GET("/api/prescription/{prescription_id}/applied", {
          params: { path: { prescription_id: pick.id } },
        });
        if (data) {
          dispatch({ type: "apply", formula: data });
          setResult({ tone: "success", title: `${data.formula_name} 처방을 얹었습니다` });
        } else {
          setResult({
            tone: "error",
            title: error && "message" in error ? error.message : "그 처방을 찾지 못했습니다.",
          });
        }
      } catch {
        setResult({ tone: "error", title: UNREACHABLE });
      }
      return;
    }
    const source: FormulaSource =
      pick.kind === "ext" ? { origin: "ext", ext_id: pick.ext_id, ref: pick.ref } : { origin: pick.kind, id: pick.id };
    const sent = stateRef.current.draft.memo;
    const applied = await requestApplied(source, sent);
    if (!applied.ok) {
      setResult({ tone: "error", title: applied.title });
      return;
    }
    // 확장 서식의 합친 메모는 응답 순간의 메모 칸이 보낸 값과 같을 때만 넣는다(ADR-004 11-6).
    const memoKept = applied.memo !== null && stateRef.current.draft.memo === sent;
    dispatch({ type: "apply", formula: applied.formula, memo: memoKept ? (applied.memo ?? undefined) : undefined });
    const notes = [
      applied.unfamiliar.length > 0 ? `평소 쓰지 않는 약재: ${applied.unfamiliar.join("·")}` : null,
      applied.memo !== null && !memoKept ? MEMO_CHANGED : null,
    ].filter((note) => note !== null);
    setResult({
      tone: applied.unfamiliar.length > 0 ? "manual" : notes.length > 0 ? "info" : "success",
      title: [`${applied.formula.formula_name} 처방을 얹었습니다`, ...notes].join(" — "),
    });
  };
  const applyPickedRef = useRef(applyPicked);
  applyPickedRef.current = applyPicked;
  useEffect(() => {
    const pending = takePending();
    if (pending !== null) guard(() => void applyPickedRef.current(pending));
  }, [takePending, guard]);

  // ── 과거 처방: 지우기(P29) ────────────────────────────────────────────────
  const remove = async (entry: HistoryEntry) => {
    const patient = stateRef.current.patient;
    if (patient === null) return;
    setBusy("delete");
    setResult(null);
    try {
      const { data, error } = await api.POST("/api/prescription/{prescription_id}/delete", {
        params: { path: { prescription_id: entry.id } },
        body: { patient_id: patient.id },
      });
      if (data) {
        // 지금 열어 둔 처방을 지웠으면 그 환자의 새 처방으로 바꾼다 — 지운 처방을 고치고 있지 않게.
        if (stateRef.current.prescriptionId === entry.id) startFor(patient);
        setResult({ tone: "success", title: "삭제했습니다" });
        void queryClient.invalidateQueries({ queryKey: ["prescription"] });
      } else {
        setResult({
          tone: "error",
          title: "지우지 못했습니다.",
          items: error && "message" in error ? [error.message] : [],
        });
      }
    } catch {
      setResult({ tone: "error", title: "지우지 못했습니다.", items: ["서버에 닿지 못했습니다."] });
    } finally {
      setBusy(null);
    }
  };

  const askRemove = (entry: HistoryEntry) => {
    const ask = () =>
      setResult({
        tone: "manual",
        title: "이 처방을 삭제할까요? — 아직 지우지 않았습니다",
        items: [`${entry.date} ${entry.formula_name}`, "「삭제한 처방」에서 다시 살릴 수 있습니다."],
        action: { label: "삭제합니다", run: () => void remove(entry) },
      });
    // 열어 둔 처방을 지우면 저장 안 한 편집도 함께 사라진다 — 먼저 묻는다.
    if (stateRef.current.prescriptionId === entry.id) guard(ask);
    else ask();
  };

  // ── 환자 찾기(환자 카드) ──────────────────────────────────────────────────
  // 차트번호가 그대로 맞거나 이름으로 한 명만 걸리면 바로 확정하고, 그 밖은 대화상자가 받는다. 질의어는 다듬지 않고 보낸다.
  // 서버의 찾기는 차트번호 일부만 겹쳐도 걸린다 — 번호 일부가 겹친 한 명을 확정하면 남의 처방전이 열린다. 그 한 명은 후보로만 보인다.
  const findPatient = async (term: string) => {
    setFindError(null);
    if (term === "") {
      setPatientOpen(true);
      return;
    }
    const settle = (patient: PatientRef) => {
      const now = stateRef.current;
      if (now.patient === null && now.pending === null) {
        dispatch({ type: "patient", patient });
        setResult(null);
      }
    };
    setFinding(true);
    try {
      const { data: hit } = await api.GET("/api/patients/lookup", { params: { query: { chart_no: term } } });
      if (hit?.status === "found" && hit.patient) {
        settle(hit.patient);
        return;
      }
      const { data } = await api.GET("/api/patients", { params: { query: { q: term } } });
      if (!data) {
        setFindError("환자를 찾지 못했습니다. 잠시 뒤 다시 해 주세요.");
      } else if (data.patients.length === 1 && !data.more && data.patients[0]!.patient.name.includes(term)) {
        settle(data.patients[0]!.patient);
      } else {
        setPreset(
          data.patients.length === 0
            ? { kind: "none", term }
            : { kind: "choose", patients: data.patients.map((row) => row.patient), more: data.more },
        );
        setPatientOpen(true);
      }
    } catch {
      setFindError(UNREACHABLE);
    } finally {
      setFinding(false);
    }
  };

  const pickPatient = (patient: PatientRef) => {
    const fromList = preset?.kind === "ambiguous" || preset?.kind === "mismatch";
    setPatientOpen(false);
    setPreset(null);
    setFieldError(null);
    if (fromList) {
      // 목록 줄에서 온 열기 — 편집 확인은 줄을 누를 때 이미 지났다. 그 환자의 새 처방이다.
      startFor(patient);
      return;
    }
    // 저장된 처방에서 환자를 바꾸면 그 환자의 새 처방으로 시작한다 — 남의 처방을 덮지 않는다.
    if (state.prescriptionId === null) {
      dispatch({ type: "patient", patient });
      setResult(null); // 앞 환자의 과거 처방에 대한 확인이 남지 않게
    } else guard(() => startFor(patient));
  };

  const { draft } = state;
  const showBootNotice =
    !bootClosed && (boot?.notices.some((n) => n.code === "db_created") ?? false);
  const noPatient = state.patient === null && state.pending === null;
  const exportBlocked = state.prescriptionId === null || dirty || state.deleted;

  return (
    <div
      className="flex min-h-0 flex-1 flex-col"
      onCompositionStart={() => setComposing(true)}
      onCompositionEnd={() => setComposing(false)}
    >
      {showBootNotice ? (
        <div className="flex flex-none items-center gap-3 bg-info-soft px-5 py-2 text-info">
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
        <div role="status" className="flex-none bg-warn-soft px-5 py-2 text-body text-warn">
          엑셀에서 가져온 처방입니다. 화면의 그램·약재총량은 지금 설정으로 다시 계산한 값이라 원본과 다를 수 있습니다.
          저장된 값과 발행되는 값은 원본 파일 값이고, 다시 저장하면 계산한 값으로 바뀝니다(이전 값은 이력에 남습니다).
          원본에 총물량이 없던 처방은 총물량을 넣어야 다시 저장할 수 있습니다.
        </div>
      ) : null}

      {/* 등록 전 띠(ADR-004 §5-3) */}
      {state.pending && listSlot ? (
        <div role="status" className="flex-none bg-info-soft px-5 py-2 text-body text-info">
          <b>등록 전</b> 저장하면 이 환자가 새로 등록됩니다. 차트번호는 {listSlot.title}에서 온 값이라 여기서 고칠 수
          없습니다.
        </div>
      ) : null}

      <div className="rx-main flex min-h-0 flex-1 gap-3 p-3">
        {/* 1열 — 지면 */}
        <div className="rx-paper-col">
          <Paper
            draft={draft}
            patient={state.patient}
            pending={state.pending}
            nameError={fieldError?.field === "name" ? fieldError.message : null}
            preview={preview.data}
            previewPending={preview.pending}
            kinds={options.kinds}
            cautionItems={options.caution_items}
            referenceItems={options.reference_items}
            liquid2Enabled={options.liquid2_enabled}
            paymentPrint={options.payment_print}
            monoPrint={options.mono_print}
            switching={switching}
            hint={liquidNotice}
            unexported={state.prescriptionId !== null && state.unexported && !state.deleted}
            dispatch={dispatch}
            onManual={() => void switchToManual()}
            onLeave={(field) => void tidy(field)}
          />
        </div>

        {/* 2·3열 — 창 폭과 무관하게 나란히 둔다. 2열 폭·3열 최소 폭은 paper.css의 --rx-mid·--rx-right */}
        <div className="flex min-h-0 min-w-0 flex-1 gap-3">
          {/* 2열 */}
          <div className="flex min-h-0 w-(--rx-mid) flex-none flex-col gap-2">
            <div className="flex-none">
              <FormulaPanel
                draft={draft}
                onApply={(formula, memo) => dispatch({ type: "apply", formula, memo })}
                onResult={setResult}
              />
            </div>
            <div className="flex min-h-0 flex-1 flex-col">
              <HistoryPanel
                hasPatient={!noPatient}
                list={historyList}
                failed={history.isError}
                disabled={busy !== null}
                onCopy={(entry) => guard(() => void copyFrom(entry))}
                onDelete={askRemove}
              />
            </div>
            {/* 결과 자리 — 평소에는 자리를 차지하지 않고, 나타나면 그만큼 과거 처방 목록이 줄어든다 */}
            <div
              data-testid="result-area"
              className="flex max-h-[45%] flex-none flex-col gap-2 overflow-y-auto empty:hidden"
            >
              {state.deleted ? (
                <Notice tone="info" title="지운 처방입니다. 「삭제한 처방」에서 되살린 뒤 고칠 수 있습니다." />
              ) : null}
              {result ? (
                <Notice
                  tone={result.tone}
                  title={result.title}
                  items={result.items}
                  action={
                    result.action ? (
                      <Button variant="outline" disabled={busy !== null} onClick={result.action.run}>
                        {result.action.label}
                      </Button>
                    ) : undefined
                  }
                />
              ) : null}
              {state.changedAfterSave && dirty ? (
                <p className="m-0 text-small text-muted">저장 후 바뀐 내용이 있습니다.</p>
              ) : null}
              {noPatient ? (
                <p className="m-0 text-small text-muted">환자를 고른 뒤 저장할 수 있습니다.</p>
              ) : exportBlocked && !state.deleted ? (
                <p className="m-0 text-small text-muted">{NEED_SAVE}</p>
              ) : null}
            </div>
            {/* 단추 — 열 맨 아래. 첫 줄 [저장][인쇄], 둘째 줄 [발행](처방이 필요한 확장 단추는 그 옆, 005-N9) */}
            <div className="flex flex-none flex-col gap-2.5">
              <div className="flex gap-2.5">
                <Button
                  variant="primary"
                  className="flex-1"
                  disabled={busy !== null || noPatient}
                  onClick={() => void save(false)}
                >
                  {busy === "save" ? "저장 중…" : "저장"}
                </Button>
                <Button variant="ink" className="flex-1" disabled={busy !== null || printQueued} onClick={askPrint}>
                  {printQueued ? "인쇄 준비 중…" : "인쇄"}
                </Button>
              </div>
              <div className="flex gap-2.5">
                <Button
                  variant="ink"
                  className="flex-1"
                  disabled={busy !== null || exportBlocked}
                  onClick={askPublish}
                >
                  {busy === "export" ? "발행 중…" : "발행"}
                </Button>
                <ExtActions needs="prescription" big onBlocked={blockedExt} />
              </div>
            </div>
          </div>

          {/* 3열 */}
          <div className="flex min-h-0 min-w-(--rx-right) flex-1 flex-col gap-3">
            <div className="flex-none">
              <PatientCard
                patient={state.patient}
                pending={state.pending}
                recorded={
                  state.recorded?.name_changed ? `${state.recorded.patient_no} ${state.recorded.patient_name}` : null
                }
                presDate={draft.pres_date}
                history={historyList}
                disabled={busy !== null}
                finding={finding}
                findError={findError}
                onFind={(term) => void findPatient(term)}
                onChange={() => setPatientOpen(true)}
                patientActions={<ExtActions needs="patient" onBlocked={blockedExt} />}
                endActions={<ExtActions needs="none" onBlocked={blockedExt} />}
              />
            </div>
            {/* 목록 자리 — 목록 확장이 없으면 정보판만, 있으면 [목록 | 정보판] 전환(ADR-005 결정 6) */}
            <ListSlotArea
              list={
                listSlot
                  ? {
                      title: listSlot.title,
                      view: listView,
                      notice: listNotice,
                      pendingRef: pickingRef,
                      disabled: busy !== null,
                      onPick: (row) => guard(() => void pickRow(row)),
                    }
                  : null
              }
            />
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
