// 설정 화면(`#/settings`) — 진입 파일. 001-N9가 채운다. 파일 이름·기본 내보내기를 바꾸지 않는다.
//
// 왼쪽 목차에서 묶음을 고르면 오른쪽에 그 묶음 하나만 보인다(2026-11-27 원장님 — 좌우 카드 나열이 한눈에
// 들어오지 않았다). 편집 값은 묶음을 오가도 그대로이고 「설정 저장」이 전부를 한 번에 보낸다. 검증은 서버 하나다(ADR-002 3-8) — 화면은 친 문자열을 그대로 보내고, 422가 준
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
import { DataCard, ImportCard, KindsCard, LiquidCard, PrintCard, UpdateCard } from "./SettingsCards";

type SectionId = "kinds" | "liquid" | "print" | "data" | "update" | "import" | "report";

/** 목차 — 이름은 그 묶음 카드의 제목과 같다. 「도구」의 둘은 「설정 저장」과 무관하게 바로 동작한다. */
const GROUPS: ReadonlyArray<{ title: string; items: ReadonlyArray<{ id: SectionId; label: string }> }> = [
  {
    title: "처방 기본값",
    items: [
      { id: "kinds", label: "약종" },
      { id: "liquid", label: "환산과 총물량" },
    ],
  },
  { title: "인쇄·발행", items: [{ id: "print", label: "인쇄와 발행 파일" }] },
  {
    title: "자료",
    items: [
      { id: "data", label: "자료 위치와 백업" },
      { id: "update", label: "자동 업데이트" },
    ],
  },
  {
    title: "도구",
    items: [
      { id: "import", label: "엑셀 처방전 가져오기" },
      { id: "report", label: "오류 보고" },
    ],
  },
];

/** 칸이 놓인 묶음 — 저장이 거절되면 사유가 붙은 묶음을 목차에 표시한다. 여기 없는 이름(`kinds`·`kind_<슬롯>_<칸>`)은 약종이다. */
const FIELD_SECTION: Record<Exclude<keyof SettingsForm, "kinds">, SectionId> = {
  don_to_gram: "liquid",
  liquid1_coef: "liquid",
  liquid1_const: "liquid",
  liquid2_coef: "liquid",
  liquid2_const: "liquid",
  liquid2_enabled: "liquid",
  auto_calc_default: "liquid",
  payment_print: "print",
  mono_print: "print",
  export_dir: "print",
  template_path: "print",
  name_format: "print",
  backup_dir: "data",
  backup_keep: "data",
  auto_update: "update",
};

function sectionsWithErrors(errors: Readonly<Record<string, string>>): Set<SectionId> {
  return new Set(
    Object.keys(errors).map((field) =>
      field in FIELD_SECTION ? FIELD_SECTION[field as keyof typeof FIELD_SECTION] : "kinds",
    ),
  );
}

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
        <h1 id="settings-title" className="m-0 text-title font-bold">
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
  const [active, setActive] = useState<SectionId>("kinds");
  const [notice, setNotice] = useState<{ tone: NoticeTone; title: string; items?: string[] } | null>(
    null,
  );
  const nameExample = useNameExample(form.name_format, saved);
  const slots = useSlots();
  // 자동 업데이트는 업데이트를 하는 기계에서만 목차에 나온다.
  const groups = GROUPS.map((group) => ({
    ...group,
    items: group.items.filter((item) => item.id !== "update" || saved.boot.update_supported),
  }));
  const flagged = sectionsWithErrors(errors);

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
        const found = errorsByField(error.errors);
        setErrors(found);
        // 보고 있는 묶음에 고칠 칸이 없으면 고칠 칸이 있는 첫 묶음으로 옮긴다 — 빨간 칸이 안 보이는 채로 두지 않는다.
        const bad = sectionsWithErrors(found);
        const first = groups.flatMap((group) => group.items).find((item) => bad.has(item.id));
        if (!bad.has(active) && first) setActive(first.id);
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
          <Button variant="primary" disabled={saving} onClick={() => void save()}>
            {saving ? "저장 중…" : "설정 저장"}
          </Button>
        }
      />
      {notice ? (
        <div className="mb-4">
          <Notice tone={notice.tone} title={notice.title} items={notice.items} />
        </div>
      ) : null}
      <div className="grid grid-cols-[220px_minmax(0,760px)] items-start gap-5">
        <nav aria-label="설정 묶음" className="flex flex-col gap-4">
          {groups.map((group) => (
            <div key={group.title}>
              <p className="m-0 mb-1 px-3 text-caption text-muted">{group.title}</p>
              <ul className="m-0 flex list-none flex-col gap-0.5 p-0">
                {group.items.map((item) => {
                  const current = item.id === active;
                  const bad = flagged.has(item.id);
                  return (
                    <li key={item.id}>
                      <button
                        type="button"
                        aria-current={current ? "true" : undefined}
                        aria-label={bad ? `${item.label}, 고칠 칸 있음` : undefined}
                        onClick={() => setActive(item.id)}
                        className={
                          "flex h-10 w-full cursor-pointer items-center justify-between gap-2 rounded-chip px-3 text-left text-body " +
                          (current ? "bg-surface-soft font-bold text-ink" : "text-muted hover:bg-surface")
                        }
                      >
                        {item.label}
                        {bad ? <span aria-hidden="true" className="size-2 shrink-0 rounded-[4px] bg-danger-dot" /> : null}
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </nav>
        {active === "kinds" ? (
          <KindsCard kinds={form.kinds} errors={errors} onChange={updateKind} />
        ) : active === "liquid" ? (
          <LiquidCard form={form} errors={errors} update={update} />
        ) : active === "print" ? (
          <PrintCard
            form={form}
            errors={errors}
            update={update}
            defaultExportDir={saved.default_export_dir}
            nameExample={nameExample}
            placeTitle={slots.place?.title ?? null}
          />
        ) : active === "data" ? (
          <DataCard form={form} errors={errors} update={update} boot={saved.boot} />
        ) : active === "update" ? (
          <UpdateCard form={form} update={update} boot={saved.boot} />
        ) : active === "import" ? (
          <ImportCard onOpen={() => void navigate("/settings/import")} />
        ) : (
          <ErrorReportCard />
        )}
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
