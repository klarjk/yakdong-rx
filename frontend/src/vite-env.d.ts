/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** 개발 실행 전용 토큰. 운영 빌드에는 실리지 않는다(빌드 뒤 검사가 확인한다). */
  readonly VITE_YAKDONG_DEV_TOKEN?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
