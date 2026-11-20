// 설정 화면(`#/settings`) — 진입 파일. 001-N9가 채운다. 파일 이름·기본 내보내기를 바꾸지 않는다.
//
// 사양서 3-4의 배치. 검증은 서버 하나다(ADR-002 3-8) — 화면은 친 문자열을 그대로 보내고, 422가 준
// 칸별 사유를 그 칸 아래에 보인다. 저장 전에는 저장된 것처럼 보이지 않는다(3-7). 파일 이름 예시도
// 서버가 만든다.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router";

import { api } from "@/api/client";
import { Button, Notice, type NoticeTone } from "@/components/ui";
import { useSlots } from "@/features/ext/slots";

import {
  errorsByField,
  toBody,
  toForm,
  type KindForm,
  type SettingsForm,
  type SettingsOut,
} from "./form";
import { ErrorReportCard } from "./ErrorReportCard";
import { DataCard, ImportCard, KindsCard, LiquidCard, PrintCard } from "./SettingsCards";

/** 파일 이름 예시를 묻기 전에 기다리는 시간(ms) — 칠 때마다 묻지 않는다. */
const PREVIEW_DELAY = 250;

export default function SettingsPage() {
  const { data, isError } = useQuery({
    queryKey: ["settings"],
    queryFn: async () => {
      const { data } = await api.GET("/api/settings");
      if (!data) throw new Error("settings");
      return data;
    },
  });

  return (
    <section aria-labelledby="settings-title" className="px-7 py-6">
      {isError ? (
        <>
          <Title />
          <Notice tone="error" title="설정을 읽지 못했습니다." />
        </>
      ) : data ? (
        <SettingsEditor initial={data} />
      ) : (
        <Title />
      )}
    </section>
  );
}

function Title({ action }: { action?: ReactNode }) {
  return (
    <header className="mb-4 flex items-start justify-between gap-4">
      <div>
        <h1 id="settings-title" className="m-0 text-page font-extrabold">
          설정
        </h1>
        <p className="m-0 mt-1 text-body text-muted">
          새 처방에 처음 채워질 값입니다. 이미 저장한 처방은 그대로입니다.
        </p>
      </div>
      {action}
    </header>
  );
}

function SettingsEditor({ initial }: { initial: SettingsOut }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [saved, setSaved] = useState(initial);
  const [form, setForm] = useState<SettingsForm>(() => toForm(initial));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<{ tone: NoticeTone; title: string; items?: string[] } | null>(
    null,
  );
  const nameExample = useNameExample(form.name_format, saved);
  const slots = useSlots();

  const update = <K extends keyof SettingsForm>(key: K, value: SettingsForm[K]) =>
    setForm((current) => ({ ...current, [key]: value }));
  const updateKind = (slot: number, patch: Partial<KindForm>) =>
    setForm((current) => ({
      ...current,
      kinds: current.kinds.map((kind) => (kind.slot === slot ? { ...kind, ...patch } : kind)),
    }));

  const save = async () => {
    setSaving(true);
    setNotice(null);
    try {
      const { data: done, error, response } = await api.PUT("/api/settings", { body: toBody(form) });
      if (done) {
        // 서버가 저장한 값으로 다시 채운다(서버가 경로를 절대경로로 바꾸는 등 값이 달라질 수 있다).
        setSaved(done);
        setForm(toForm(done));
        setErrors({});
        queryClient.setQueryData(["settings"], done);
        // 처방전 화면의 약종·새 처방 기본값이 새 설정을 읽게 한다.
        await queryClient.invalidateQueries({ queryKey: ["prescription"] });
        setNotice({ tone: "success", title: "설정을 저장했습니다." });
      } else if (response.status === 422 && error && "errors" in error) {
        setErrors(errorsByField(error.errors));
        setNotice({
          tone: "error",
          title: "저장하지 못했습니다. 빨간 칸을 고쳐 주세요.",
        });
      } else {
        setNotice({ tone: "error", title: "저장하지 못했습니다. 넣은 내용은 그대로 있습니다." });
      }
    } catch {
      setNotice({
        tone: "error",
        title: "저장하지 못했습니다. 넣은 내용은 그대로 있습니다.",
        items: ["서버에 닿지 못했습니다."],
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <Title
        action={
          <Button variant="primary" className="h-13" disabled={saving} onClick={() => void save()}>
            {saving ? "저장 중…" : "설정 저장"}
          </Button>
        }
      />
      {notice ? (
        <div className="mb-4">
          <Notice tone={notice.tone} title={notice.title} items={notice.items} />
        </div>
      ) : null}
      <div className="grid grid-cols-[1.15fr_1fr] items-start gap-5">
        {/* 격자로 쌓는다 — 약종 카드의 self-start가 세로 정렬로만 읽혀 너비는 칸을 채운다. */}
        <div className="grid gap-3.5">
          <KindsCard kinds={form.kinds} errors={errors} onChange={updateKind} />
          <ErrorReportCard />
        </div>
        <div className="flex flex-col gap-3.5">
          <LiquidCard form={form} errors={errors} update={update} />
          <PrintCard
            form={form}
            errors={errors}
            update={update}
            defaultExportDir={saved.default_export_dir}
            nameExample={nameExample}
            placeTitle={slots.place?.title ?? null}
          />
          <DataCard form={form} errors={errors} update={update} boot={saved.boot} />
          <ImportCard onOpen={() => void navigate("/settings/import")} />
        </div>
      </div>
    </>
  );
}

/**
 * 파일 이름 형식의 예시를 서버에 묻는다. 늦게 온 옛 응답은 버린다 — 요청 때의 판 번호가 지금과 같을 때만
 * 반영한다(처방 미리보기의 `revision` 대조와 같은 규칙, ADR-002 3-2).
 */
function useNameExample(nameFormat: string, saved: SettingsOut) {
  const [shown, setShown] = useState<{ example: string | null; error: string | null }>({
    example: saved.name_example,
    error: null,
  });
  const revision = useRef(0);

  useEffect(() => {
    const mine = ++revision.current;
    if (nameFormat === saved.name_format) {
      setShown({ example: saved.name_example, error: null });
      return;
    }
    const timer = setTimeout(() => {
      void api
        .POST("/api/settings/name-preview", { body: { name_format: nameFormat } })
        .then(({ data }) => {
          if (!data || mine !== revision.current) return;
          setShown({ example: data.example, error: data.error?.message ?? null });
        })
        .catch(() => undefined);
    }, PREVIEW_DELAY);
    return () => clearTimeout(timer);
  }, [nameFormat, saved]);

  return shown;
}
