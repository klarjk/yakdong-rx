# PyInstaller 명세 — 설치본 묶음(ADR-002 1-1·6-3). GitHub 윈도우 빌드에서만 돈다.
#
#   pyinstaller packaging/yakdong-rx.spec --noconfirm --distpath packaging/dist --workpath packaging/build
#
# - onedir·windowed(콘솔 창 없음). onefile은 오탐·느린 시작이 많다.
# - 패키지 안의 .py 아닌 파일(resources/schema.sql·처방전.xlsx, web/ 빌드 화면)은 collect_data_files로 싣는다.
#   코드는 `__file__` 기준 경로만 쓴다 — `sys._MEIPASS`를 직접 쓰지 않는다.
# - 화면 빌드(`npm run build`)가 이보다 먼저 돌아야 한다. 빌드 워크플로가 산출 폴더에서 web/index.html을 확인한다.
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent  # noqa: F821 - PyInstaller가 넣는 이름

a = Analysis(  # noqa: F821
    [str(ROOT / "src" / "yakdong_rx" / "desktop.py")],
    pathex=[str(ROOT / "src")],
    datas=collect_data_files("yakdong_rx"),
    # uvicorn은 루프·프로토콜 구현을 문자열 이름으로 불러온다 — 정적 분석이 못 찾는다.
    hiddenimports=collect_submodules("uvicorn"),
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="yakdong-rx",
    console=False,
    icon=str(ROOT / "packaging" / "yakdong-rx.ico"),
)
coll = COLLECT(exe, a.binaries, a.datas, name="yakdong-rx")  # noqa: F821

# 라이선스 고지 생성기(tools/make_notices.py)가 묶음에 실제로 든 부품을 잠금 파일 닫힘과 대조하는 목록.
# 맨 앞 이름만 적는다 — 경로는 싣지 않는다. 자리는 --workpath와 무관하게 packaging/build/로 못 박는다(빌드가 그 자리에서 읽는다).
_names = {entry[0].split(".")[0] for entry in a.pure}
_names |= {Path(entry[0]).parts[0].split(".")[0] for entry in [*a.binaries, *a.datas]}
_listing = ROOT / "packaging" / "build" / "bundled-modules.txt"
_listing.parent.mkdir(parents=True, exist_ok=True)
_listing.write_text("\n".join(sorted(_names)) + "\n", encoding="utf-8")
