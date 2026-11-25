// 목록 자리 — 처방전 화면 3열 환자 카드 아래(ADR-005 결정 6, 사양서 6절). ADR-004 16-1의 "목록 자리가 없으면 장식"을 대체한다.
//
// - 목록 확장이 없으면 제목 `정보판`과 정보판만.
// - 있으면 [<목록 이름> <줄 수> | 정보판] 전환. 처음은 언제나 목록이고, 고른 쪽은 이 모듈 변수에 둔다 — 같은 실행 중 탭을 오가도
//   지키고 앱을 켜면 목록으로 돌아간다. 디스크에 쓰지 않는다.
// - 숨은 쪽도 떼지 않는다(keepMounted). 목록 조회 상태는 처방전 화면이 쥐고 있어 정보판을 보는 동안에도 주기 조회가 돈다.
// - 전환 이름표·순서·기본 쪽을 확장이 고르는 칸은 없다(ADR-004 18-1).
import { Tabs } from "@base-ui/react/tabs";
import { useState } from "react";

import { Freshness, ListPanel, type ListView, type PanelNotice } from "@/features/ext/ListSlot";
import type { ExtRow } from "@/features/ext/slots";

import { InfoBoard } from "./InfoBoard";
import "./infoboard.css";

type Face = "list" | "info";

let chosenFace: Face = "list";

const CARD = "flex min-h-0 flex-1 flex-col rounded-field bg-surface";
const TAB =
  "flex h-8 cursor-pointer items-center gap-2 rounded-chip border-0 bg-transparent px-3.5 text-body text-muted " +
  "aria-selected:bg-surface aria-selected:font-bold aria-selected:text-ink";

function InfoCard() {
  return (
    // 넘치면 안에서 스크롤한다 — 키보드로도 스크롤하게 초점을 받는다.
    <div role="region" aria-label="정보판 내용" tabIndex={0} className={`${CARD} ib-wrap overflow-y-auto`}>
      <InfoBoard />
    </div>
  );
}

export function ListSlotArea({
  list,
}: {
  /** 목록 확장이 없으면 null. */
  list: {
    title: string;
    view: ListView;
    notice: PanelNotice | null;
    pendingRef: string | null;
    disabled: boolean;
    onPick: (row: ExtRow) => void;
  } | null;
}) {
  const [face, setFace] = useState<Face>(chosenFace);

  if (list === null) {
    return (
      <section aria-labelledby="info-board-title" className="flex min-h-0 flex-1 flex-col gap-3">
        <h2 id="info-board-title" className="m-0 px-1 text-strong font-bold">
          정보판
        </h2>
        <InfoCard />
      </section>
    );
  }

  return (
    <Tabs.Root
      value={face}
      onValueChange={(value) => {
        const next = value as Face;
        chosenFace = next;
        setFace(next);
      }}
      className="flex min-h-0 flex-1 flex-col gap-3"
    >
      <div className="flex items-center gap-3 px-1">
        <Tabs.List aria-label="목록 자리 보기" className="flex min-w-0 gap-1">
          <Tabs.Tab value="list" className={TAB}>
            <span className="min-w-0 truncate">{list.title}</span>
            {list.view.state === "ok" ? <span className="tabular">{list.view.rows.length}</span> : null}
          </Tabs.Tab>
          <Tabs.Tab value="info" className={TAB}>
            정보판
          </Tabs.Tab>
        </Tabs.List>
        {face === "list" ? (
          <span className="ml-auto">
            <Freshness view={list.view} />
          </span>
        ) : null}
      </div>
      <Tabs.Panel value="list" keepMounted className="flex min-h-0 flex-1 flex-col [&[hidden]]:hidden">
        <ListPanel
          view={list.view}
          notice={list.notice}
          pendingRef={list.pendingRef}
          disabled={list.disabled}
          onPick={list.onPick}
        />
      </Tabs.Panel>
      <Tabs.Panel value="info" keepMounted className="flex min-h-0 flex-1 flex-col [&[hidden]]:hidden">
        <InfoCard />
      </Tabs.Panel>
    </Tabs.Root>
  );
}
