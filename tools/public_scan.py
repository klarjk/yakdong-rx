"""공개 일반 패턴 검사(ADR-004 7-3).

이름 목록 없이 모양만으로 잡히는 것을 추적 파일에서 찾는다 — 사설망 IPv4 주소, 루프백이 아닌
``ws://``·``wss://`` 주소, 주민등록번호 모양. ``http://``는 보지 않는다(엑셀·SVG 이름공간 문자열이
정상으로 있다). 빌드 화면은 대상이 아니다 — 추적 파일이 아니다.

정당한 예외는 ``public_scan_allow.txt``에 ``<파일 경로><탭><일치 문자열>``로 적는다. 줄 번호에 묶지 않는다.

실행: ``python -I tools/public_scan.py`` (저장소 루트). 걸리면 종료 코드 1.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOW = Path(__file__).with_name("public_scan_allow.txt")

_OCTET = r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
PATTERNS: dict[str, re.Pattern[str]] = {
    "사설망 IPv4": re.compile(
        rf"(?<![\d.])(?:10\.{_OCTET}\.{_OCTET}\.{_OCTET}"
        rf"|172\.(?:1[6-9]|2\d|3[01])\.{_OCTET}\.{_OCTET}"
        rf"|192\.168\.{_OCTET}\.{_OCTET})(?![\d.]*\d)"
    ),
    "루프백 아닌 ws 주소": re.compile(r"wss?://(?!(?:127\.0\.0\.1|localhost|\[::1\])(?:[:/]|$))[^\s\"'`<>)]+"),
    "주민등록번호 모양": re.compile(r"(?<!\d)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])-[1-8]\d{6}(?!\d)"),
}


def load_allow(path: Path = ALLOW) -> set[tuple[str, str]]:
    allowed: set[tuple[str, str]] = set()
    if not path.exists():
        return allowed
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        file, _, match = line.partition("\t")
        allowed.add((file.strip(), match.strip()))
    return allowed


def scan_text(text: str) -> list[tuple[str, str]]:
    """``(종류, 일치 문자열)`` 목록."""
    return [(kind, m.group(0)) for kind, m in _matches(text)]


def _matches(text: str) -> list[tuple[str, re.Match[str]]]:
    return [(kind, m) for kind, pattern in PATTERNS.items() for m in pattern.finditer(text)]


def tracked_files(root: Path = ROOT) -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"], check=True, capture_output=True
    ).stdout.decode("utf-8")
    return [name for name in out.split("\0") if name]


def scan(root: Path = ROOT, allowed: set[tuple[str, str]] | None = None) -> list[str]:
    allowed = load_allow() if allowed is None else allowed
    hits: list[str] = []
    for name in tracked_files(root):
        path = root / name
        if not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" in data:
            continue  # 바이너리
        text = data.decode("utf-8", errors="replace")
        for kind, match in _matches(text):
            if (name, match.group(0)) not in allowed:
                # 일치 문자열은 싣지 않는다 — 공개 CI 로그에 그 값을 한 번 더 남기지 않는다.
                line = text.count("\n", 0, match.start()) + 1
                hits.append(f"{name}:{line}: {kind}")
    return hits


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # 윈도우 빌드 기계 표준 출력은 cp1252 — 한글 문구가 죽인다
    hits = scan()
    if hits:
        print("공개 일반 패턴 검사 실패 — 고치거나 tools/public_scan_allow.txt에 사유와 함께 적으세요:")
        for hit in hits:
            print("  " + hit)
        return 1
    print("공개 일반 패턴 검사 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
