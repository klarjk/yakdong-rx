// 설정 화면의 묶음별 카드 — 사양서 3-4. 약종 · 환산과 총물량 · 인쇄와 발행 파일 · 자료 위치와 백업 · 자동 업데이트.
// 값은 전부 편집 상태의 문자열이고, 칸 아래 오류 문장은 서버가 준 사유다(사양서 2-1).
import { canChooseFolder, chooseFolder } from "@/api/bridge";
import { Button, Card, CheckboxField, Inset, TextField } from "@/components/ui";

import { kindField, type KindForm, type SettingsForm, type SettingsOut } from "./form";

type Errors = Readonly<Record<string, string>>;
type Update = <K extends keyof SettingsForm>(key: K, value: SettingsForm[K]) => void;

const KIND_COLUMNS = [
  { key: "chub_count", label: "첩수" },
  { key: "dose_cc", label: "용량 cc" },
  { key: "po_count", label: "포수" },
] as const;

export function KindsCard({
  kinds,
  errors,
  onChange,
}: {
  kinds: ReadonlyArray<KindForm>;
  errors: Errors;
  onChange: (slot: number, patch: Partial<KindForm>) => void;
}) {
  return (
    <Card title="약종">
      <p className="m-0 mb-4 text-small text-muted">
        약종을 고르면 첩수·용량·포수가 이 값으로 채워집니다. 약재 목록은 바뀌지 않습니다. 이름을 비운 칸은
        처방전에 나오지 않습니다. 줄 끝의 ✕는 그 칸을 통째로 비우고, 저장해야 반영됩니다.
      </p>
      {errors.kinds ? <p className="m-0 mb-3 text-small font-bold text-danger">{errors.kinds}</p> : null}
      <div className="flex flex-col gap-4">
        {kinds.map((kind) => {
          // 숫자 칸(84px)은 사유 문장이 들어가기에 좁다 — 칸은 빨간 테두리만, 문장은 줄 아래 한 줄로 모은다.
          const messageId = `kind-${kind.slot}-errors`;
          const numberErrors = KIND_COLUMNS.flatMap((column) => {
            const message = errors[kindField(kind.slot, column.key)];
            return message ? [`${column.label} — ${message}`] : [];
          });
          return (
            <div key={kind.slot} className="flex flex-col gap-1.5">
              <div className="flex items-start gap-3">
                <TextField
                  label={`약종 ${kind.slot}`}
                  value={kind.name}
                  placeholder="비어 있음"
                  maxLength={20}
                  error={errors[kindField(kind.slot, "name")]}
                  onChange={(value) => onChange(kind.slot, { name: value })}
                  className="min-w-0 flex-1"
                  inputClassName="text-strong font-bold"
                />
                {KIND_COLUMNS.map((column) => {
                  const invalid = Boolean(errors[kindField(kind.slot, column.key)]);
                  return (
                    <TextField
                      key={column.key}
                      label={column.label}
                      aria-label={`약종 ${kind.slot} ${column.label}`}
                      aria-invalid={invalid || undefined}
                      aria-describedby={invalid ? messageId : undefined}
                      numeric
                      value={kind[column.key]}
                      onChange={(value) => onChange(kind.slot, { [column.key]: value })}
                      className="w-21 shrink-0"
                      inputClassName={invalid ? "border-2! border-danger-dot!" : ""}
                    />
                  );
                })}
                {/* 지우기는 이 칸만 처음 상태로 비운다 — 칸 번호는 당기지 않는다(저장된 처방이 번호로 약종을 가리킨다). 저장해야 반영된다. */}
                <div className="flex shrink-0 flex-col gap-1.5">
                  {/* 머리글 자리만 비워 둔다 — ✕가 옆 입력칸과 같은 높이에 선다. */}
                  <span className="text-caption" aria-hidden="true">
                    &nbsp;
                  </span>
                  <div className="flex h-12 items-center">
                    <Button
                      variant="icon"
                      aria-label={`약종 ${kind.slot} 지우기`}
                      disabled={![kind.name, ...KIND_COLUMNS.map((column) => kind[column.key])].some((v) => v !== "")}
                      onClick={() => onChange(kind.slot, { name: "", chub_count: "", dose_cc: "", po_count: "" })}
                    >
                      <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
                        <path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" strokeWidth="1.75" fill="none" />
                      </svg>
                    </Button>
                  </div>
                </div>
              </div>
              {numberErrors.length > 0 ? (
                <p id={messageId} className="m-0 text-small font-bold text-danger">
                  {numberErrors.join(" · ")}
                </p>
              ) : null}
            </div>
          );
        })}
      </div>
    </Card>
  );
}

export function LiquidCard({ form, errors, update }: { form: SettingsForm; errors: Errors; update: Update }) {
  return (
    <Card title="환산과 총물량">
      <div className="flex flex-col gap-4">
        <TextField
          label="환산 1돈 (g)"
          numeric
          value={form.don_to_gram}
          error={errors.don_to_gram}
          onChange={(value) => update("don_to_gram", value)}
          className="w-40"
        />
        <p className="m-0 text-small text-muted">
          총물량은 서식에 두 줄로 찍힙니다. 식의 모양은 그대로이고 계수와 상수만 바꿀 수 있습니다.
        </p>
        <Formula
          title="첫째 줄"
          coef={["liquid1_coef", form.liquid1_coef]}
          constant={["liquid1_const", form.liquid1_const]}
          errors={errors}
          update={update}
        />
        <Formula
          title="둘째 줄"
          coef={["liquid2_coef", form.liquid2_coef]}
          constant={["liquid2_const", form.liquid2_const]}
          errors={errors}
          update={update}
          disabled={!form.liquid2_enabled}
        />
        <CheckboxField
          label="둘째 줄도 쓰기"
          description="끄면 서식의 둘째 줄에 0이 찍힙니다."
          checked={form.liquid2_enabled}
          onChange={(checked) => update("liquid2_enabled", checked)}
        />
        <CheckboxField
          label="총물량 자동 계산"
          description="끄면 새 처방의 총물량을 직접 넣습니다."
          checked={form.auto_calc_default}
          onChange={(checked) => update("auto_calc_default", checked)}
        />
      </div>
    </Card>
  );
}

type NumberKey = "liquid1_coef" | "liquid1_const" | "liquid2_coef" | "liquid2_const";

function Formula({
  title,
  coef,
  constant,
  errors,
  update,
  disabled = false,
}: {
  title: string;
  coef: [NumberKey, string];
  constant: [NumberKey, string];
  errors: Errors;
  update: Update;
  disabled?: boolean;
}) {
  return (
    <Inset className={disabled ? "opacity-45" : ""} aria-label={`${title} 식`} role="group">
      <div className="flex flex-wrap items-start gap-x-2 gap-y-1 text-body">
        <span className="pt-8.5 font-bold">{title} =</span>
        <span className="pt-8.5">약재총량 ×</span>
        <TextField
          label="계수"
          aria-label={`${title} 계수`}
          numeric
          value={coef[1]}
          error={errors[coef[0]]}
          onChange={(value) => update(coef[0], value)}
          className="w-24"
        />
        <span className="pt-8.5">+ 용량×포수 +</span>
        <TextField
          label="상수"
          aria-label={`${title} 상수`}
          numeric
          value={constant[1]}
          error={errors[constant[0]]}
          onChange={(value) => update(constant[0], value)}
          className="w-28"
        />
      </div>
    </Inset>
  );
}

/**
 * 경로 칸 — 비었을 때(`null`)는 앱 기본값을 자리표시로 보이고, 「기본값으로」가 `null`로 되돌린다.
 * `folder`면 「찾아보기」(폴더 고르기 창)를 둔다 — 창 다리가 없는 개발 실행에서는 숨긴다.
 */
function PathField({
  label,
  value,
  defaultLabel,
  error,
  folder = false,
  onChange,
}: {
  label: string;
  value: string | null;
  defaultLabel: string;
  error?: string;
  folder?: boolean;
  onChange: (value: string | null) => void;
}) {
  const browse = () => {
    // 다리 호출이 실패하면 칸을 그대로 둔다 — 직접 적는 길이 남아 있다.
    chooseFolder()
      .then((path) => {
        if (path) onChange(path);
      })
      .catch(() => {});
  };
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-start gap-2">
        <TextField
          label={label}
          value={value ?? ""}
          placeholder={defaultLabel}
          error={error}
          onChange={(next) => onChange(next)}
          className="min-w-0 flex-1"
        />
        {folder && canChooseFolder() ? (
          <Button variant="round" className="mt-7" aria-label={`${label} 찾아보기`} onClick={browse}>
            찾아보기
          </Button>
        ) : null}
        <Button
          variant="soft"
          className="mt-7"
          disabled={value === null}
          aria-label={`${label} 앱 기본값으로`}
          onClick={() => onChange(null)}
        >
          기본값으로
        </Button>
      </div>
      {value === null ? <p className="m-0 text-small text-muted">앱 기본값을 씁니다.</p> : null}
    </div>
  );
}

export function PrintCard({
  form,
  errors,
  update,
  defaultExportDir,
  nameExample,
  placeTitle,
}: {
  form: SettingsForm;
  errors: Errors;
  update: Update;
  defaultExportDir: string;
  /** 서버가 만든 예시 파일 이름, 또는 형식의 사유. */
  nameExample: { example: string | null; error: string | null };
  /** 발행 위치를 정하는 확장의 이름(`slots.place.title`). 없으면 `null`(ADR-004 12-4·12-7). */
  placeTitle: string | null;
}) {
  const formatError = errors.name_format ?? nameExample.error;
  return (
    <Card title="인쇄와 발행 파일">
      <div className="flex flex-col gap-4">
        <CheckboxField
          label="결제일·결제수단 인쇄"
          description="꺼도 금액은 찍힙니다."
          checked={form.payment_print}
          onChange={(checked) => update("payment_print", checked)}
        />
        <CheckboxField
          label="흑백 인쇄 모드"
          description="복용주의 강조를 굵게·밑줄로 찍습니다."
          checked={form.mono_print}
          onChange={(checked) => update("mono_print", checked)}
        />
        <p className="m-0 text-small text-muted">
          복용주의 문구는 서식에 박혀 있어 바꿀 수 없습니다. 그 밖의 주의 사항은 처방전의 「기타주의」 칸에 적어
          주세요.
        </p>
        <PathField
          label="발행물 저장 폴더"
          value={form.export_dir}
          defaultLabel={defaultExportDir}
          error={errors.export_dir}
          folder
          onChange={(value) => update("export_dir", value)}
        />
        {placeTitle !== null && form.export_dir === null ? (
          <p className="m-0 text-small text-danger">
            발행물 저장 폴더가 지정되지 않아 앱 기본 자리에 놓습니다 — 저장 폴더를 지정해 주세요.
          </p>
        ) : null}
        <div className="flex flex-col gap-1.5">
          <TextField
            label="파일 이름 형식"
            value={form.name_format}
            maxLength={100}
            error={formatError}
            onChange={(value) => update("name_format", value)}
          />
          <p className="m-0 text-small text-muted">
            {"{날짜}·{차트번호}·{이름}을 넣을 수 있습니다."}
          </p>
          {placeTitle !== null ? (
            <p className="m-0 text-small">
              발행 위치와 이름은 {placeTitle}이 정합니다 — 이 형식은 쓰이지 않습니다.
            </p>
          ) : null}
          {nameExample.example && !formatError ? (
            <p className="m-0 text-small">
              이렇게 저장됩니다 → <span className="font-bold tabular">{nameExample.example}</span>
            </p>
          ) : null}
        </div>
      </div>
    </Card>
  );
}

export function DataCard({
  form,
  errors,
  update,
  boot,
}: {
  form: SettingsForm;
  errors: Errors;
  update: Update;
  boot: SettingsOut["boot"];
}) {
  return (
    <Card title="자료 위치와 백업">
      <div className="flex flex-col gap-4">
        <ReadOnly label="자료 폴더" value={boot.app_dir} />
        <ReadOnly label="처방 DB 파일" value={boot.db_path} note="옮기려면 앱을 끄고 파일을 직접 옮겨야 합니다." />
        <ReadOnly
          label="포트"
          value={boot.port === null ? "자동" : String(boot.port)}
          note={boot.port === null ? "앱을 켤 때마다 비어 있는 포트를 고릅니다." : undefined}
        />
        <PathField
          label="백업 폴더"
          value={form.backup_dir}
          defaultLabel="자료 폴더 안의 backups"
          error={errors.backup_dir}
          folder
          onChange={(value) => update("backup_dir", value)}
        />
        <p className="m-0 -mt-2 text-small text-muted">
          컴퓨터 고장에 대비해 다른 디스크(외장 디스크 등)의 폴더를 고르는 것이 좋습니다.
        </p>
        <TextField
          label="백업 보존 개수"
          numeric
          value={form.backup_keep}
          error={errors.backup_keep}
          onChange={(value) => update("backup_keep", value)}
          className="w-40"
        />
      </div>
    </Card>
  );
}

/** 자동 업데이트 — 업데이트를 하는 기계(윈도우 설치본)에서만 목차에 나온다(ADR-006 7-1). */
export function UpdateCard({
  form,
  update,
  boot,
}: {
  form: SettingsForm;
  update: Update;
  boot: SettingsOut["boot"];
}) {
  return (
    <Card title="자동 업데이트">
      <div className="flex flex-col gap-4">
        <CheckboxField
          label="자동 업데이트"
          description="새 판을 받아 두었다가 다음에 켤 때 바꿉니다. 끄면 새 판 확인 접속을 하지 않습니다."
          checked={form.auto_update}
          onChange={(checked) => update("auto_update", checked)}
        />
        {boot.auto_update_invalid && (
          <p className="m-0 -mt-2 text-small text-muted">값이 잘못되어 자동 업데이트를 꺼 두었습니다.</p>
        )}
        {boot.update_failed && (
          <p className="m-0 -mt-2 text-small text-muted">
            최근 업데이트를 설치하지 못했습니다 — 설치본을 직접 받아 설치하세요.
          </p>
        )}
      </div>
    </Card>
  );
}

/** 엑셀 처방전 가져오기 진입(ADR-003 §10). 설정 값이 아니라 저장 단추와 무관하다. */
export function ImportCard({ onOpen }: { onOpen: () => void }) {
  return (
    <Card title="엑셀 처방전 가져오기">
      <div className="flex flex-col items-start gap-3">
        <p className="m-0 text-small text-muted">
          처방마다 엑셀 파일 하나로 보관하던 옛 처방을 이 앱으로 옮깁니다. 샘플 처방전 한 장으로 칸 위치를 맞춘 뒤
          폴더째 가져옵니다.
        </p>
        <Button variant="outline" onClick={onOpen}>
          가져오기 시작
        </Button>
      </div>
    </Card>
  );
}

function ReadOnly({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="flex flex-col gap-1">
      <span className="text-caption text-muted">{label}</span>
      <span className="break-all font-mono text-body">{value}</span>
      {note ? <span className="text-small text-muted">{note}</span> : null}
    </div>
  );
}
