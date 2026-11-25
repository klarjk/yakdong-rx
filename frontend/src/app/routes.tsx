// 화면 경로표 — 해시 라우터(ADR-002 2-5). 001-N18 단독 소유, 이후 아무도 고치지 않는다.
// 서버는 `/` 하나만 안다. 각 경로는 화면 폴더의 진입 파일을 지연 불러오기로 가리킨다 —
// 노드는 자기 진입 파일 안만 고치고, 파일 이름과 기본 내보내기를 바꾸지 않는다.
// 예외: `/settings/import` 한 줄은 002-N5가 더했다(ADR-003 §10이 허락).
// 예외: `/compare` 한 줄은 006-N4가 더했다(ADR-005 결정 7이 허락).
import { lazy } from "react";
import { createHashRouter, Navigate } from "react-router";

import { AppLayout } from "./AppLayout";

const PrescriptionPage = lazy(() => import("@/features/prescription/PrescriptionPage"));
const DeletedPage = lazy(() => import("@/features/prescription/DeletedPage"));
const ComparePage = lazy(() => import("@/features/compare/ComparePage"));
const PatientsPage = lazy(() => import("@/features/patients/PatientsPage"));
const SettingsPage = lazy(() => import("@/features/settings/SettingsPage"));
const ImportPage = lazy(() => import("@/features/import/ImportPage"));

export const routes = [
  {
    element: <AppLayout />,
    children: [
      { path: "/", element: <Navigate to="/prescription" replace /> },
      { path: "/prescription", element: <PrescriptionPage /> },
      { path: "/prescription/deleted", element: <DeletedPage /> },
      { path: "/compare", element: <ComparePage /> },
      { path: "/patients", element: <PatientsPage /> },
      { path: "/settings", element: <SettingsPage /> },
      { path: "/settings/import", element: <ImportPage /> },
      { path: "*", element: <Navigate to="/prescription" replace /> },
    ],
  },
];

export function createAppRouter() {
  return createHashRouter(routes);
}
