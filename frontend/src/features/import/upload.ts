// 가져오기 화면의 서버 부르기 도우미 — 파일 넣기 두 길(창 다리 고르기 · 개발 실행 올리기)과 오류 문장.
import { chooseImport, type ImportKind } from "@/api/bridge";
import { api } from "@/api/client";

/** 올리기 머리글. 서버가 마지막 경로 성분만 표시 이름으로 쓴다(ADR-003 3-2). */
const FILENAME_HEADER = "X-Yakdong-Filename";

export const NETWORK_FAILED = "서버에 닿지 못했습니다. 잠시 뒤 다시 해 주세요.";
const PICK_FAILED = "파일을 넣지 못했습니다. 다시 해 주세요.";

/** 서버 오류 본문(`{message, problems}`)에서 보일 문장. 모양이 다르면 대체 문장. */
export function errorMessage(error: unknown, fallback: string): string {
  if (error && typeof error === "object" && "message" in error && typeof error.message === "string") {
    return error.message || fallback;
  }
  return fallback;
}

/** 화면에 그대로 보일 문장을 실은 실패. 그 밖의 예외(서버에 닿지 못함 등)와 가른다. */
export class ShownError extends Error {}

/** 잡은 예외에서 보일 문장. */
export function shown(error: unknown): string {
  return error instanceof ShownError ? error.message : NETWORK_FAILED;
}

export function errorProblems(error: unknown): string[] {
  if (error && typeof error === "object" && "problems" in error && Array.isArray(error.problems)) {
    return error.problems.filter((p): p is string => typeof p === "string");
  }
  return [];
}

/**
 * 창 다리로 고른다. 넣은 개수를 돌려주고, 고르지 않았으면 0. 문제가 있으면 보일 문장을 던진다.
 * 다리의 `error`는 정해진 표식(`origin`·`unknown`·`failed`)이거나 목록 상한 안내 문장이다.
 */
export async function pick(kind: ImportKind): Promise<number> {
  let chosen;
  try {
    chosen = await chooseImport(kind);
  } catch {
    throw new ShownError(PICK_FAILED);
  }
  if (!chosen) return 0;
  if (chosen.error === "") return chosen.added;
  if (["origin", "unknown", "failed"].includes(chosen.error)) throw new ShownError(PICK_FAILED);
  throw new ShownError(chosen.error);
}

/**
 * 원본 바이트 하나를 올린다(다리 없는 개발 실행). 실패하면 보일 문장을 던진다.
 * `kind="formula"`면 서식 갈래로 넣는다 — 올린 파일은 폴더 이름이 없어 자동 분류가 없다(ADR-007 2-2).
 */
export async function upload(
  where: "sample" | "sources",
  file: File,
  kind: "patient" | "formula" = "patient",
): Promise<void> {
  let filename: string;
  try {
    filename = encodeURIComponent(file.name);
  } catch {
    // 짝 없는 서로게이트 문자가 낀 이름은 인코딩할 수 없다.
    throw new ShownError(PICK_FAILED);
  }
  const options = {
    // 생성 타입은 본문을 문자열로 적지만, 실제로는 파일 바이트를 그대로 보낸다.
    body: file as unknown as string,
    bodySerializer: (body: unknown) => body as BodyInit,
    headers: {
      "Content-Type": "application/octet-stream",
      [FILENAME_HEADER]: filename,
    },
  };
  const { error } =
    where === "sample"
      ? await api.POST("/api/import/sample/upload", options)
      : await api.POST("/api/import/sources/upload", {
          ...options,
          ...(kind === "formula" ? { params: { query: { kind } } } : {}),
        });
  if (error !== undefined) throw new ShownError(errorMessage(error, PICK_FAILED));
}
