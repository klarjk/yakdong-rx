"""설치 스크립트 검사(ADR-002) — 제거해도 처방 자료가 남아야 한다.

설치 스크립트에 삭제 절과 자료 폴더 상수가 없는지 본다. 윈도우 빌드와 푸시 전 훅(`.githooks/pre-push`)이
함께 부른다.

실행: ``python -I tools/installer_scan.py`` (어디서든). 걸리면 종료 코드 1.
"""
import sys
from pathlib import Path

ISS = Path(__file__).resolve().parent.parent / "packaging" / "yakdong-rx.iss"
BANNED = ("[uninstalldelete]", "[installdelete]", "[dirs]", "{localappdata}", "{userappdata}")

bad = []
with open(ISS, encoding="utf-8-sig") as f:
    for number, line in enumerate(f, 1):
        text = line.strip().lower()
        if text.startswith(";") or text.startswith("//"):
            continue
        bad += [f"{number}: {word}" for word in BANNED if word in text]
if bad:
    sys.exit("installer script must not contain: " + ", ".join(bad))
