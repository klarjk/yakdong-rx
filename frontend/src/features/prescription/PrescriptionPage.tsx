// 처방전 화면(`#/prescription`) — 진입 파일. 001-N7이 채운다. 파일 이름·기본 내보내기를 바꾸지 않는다.
export default function PrescriptionPage() {
  return (
    <section aria-labelledby="prescription-title" className="px-7 py-6">
      <h1 id="prescription-title" className="sr-only">
        처방전
      </h1>
    </section>
  );
}
