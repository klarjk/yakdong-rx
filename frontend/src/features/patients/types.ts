// 환자 화면이 쓰는 서버 모양. 생성 타입에서 꺼내 쓴다 — 손으로 다시 적지 않는다(ADR-002 2-6 #3·#14).
import type { components } from "@/api/schema";

export type PatientRef = components["schemas"]["PatientRef"];
export type PatientListItem = components["schemas"]["PatientListItem"];
export type FoundRow = components["schemas"]["FoundRowOut"];
export type PrescriptionFound = components["schemas"]["PrescriptionFoundOut"];
