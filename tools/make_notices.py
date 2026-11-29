"""제3자 라이선스 고지 파일 만들기(DEV_PLAN-011 011-N7) — 윈도우 빌드가 PyInstaller 묶음 뒤에 부른다.

손으로 베끼지 않는다. 묶음에 든 부품과 원문은 모두 빌드 기계에서 읽는다.

- 파이썬 부품: ``uv export --locked --no-dev --extra desktop``의 목록(잠금 파일의 닫힘)을 이 기계의 표지
  (``sys_platform`` 등)로 걸러, 깔린 판이 잠금 판과 같은지 보고 각 부품의 ``dist-info`` 원문을 싣는다.
  맥에서 돌리면 윈도우 전용 부품(pythonnet·clr-loader·tzdata)이 빠진다 — 윈도우 러너에서만 만든다.
- 묶음 대조: PyInstaller 명세가 남긴 묶음 모듈 이름 목록을 깔린 부품에 대어, 닫힘 밖의 부품이 묶였으면
  그 부품도 싣는다(``third-party-licenses.md`` 미확인 ①).
- 화면 부품: ``frontend/package-lock.json``의 런타임 항목(``dev``·``devOptional`` 아님)을 ``node_modules``의
  원문으로 싣는다. 빌드 산출 JS에는 저작권 표시가 남지 않는다.
- 휠 밖에서 오는 것(WebView2 SDK·lxml 속 iconv·OpenSSL·Inno Setup·마이크로소프트 재배포 부품)과 원문이 없는
  부품(proxy-tools)은 ``packaging/licenses/``의 고정 조각을 잇는다. 파이썬 실행기 원문은 빌드 기계의 파이썬
  설치에 든 ``LICENSE.txt``다(표준 ``license()``가 찾는 자리와 같다).

원문을 찾지 못한 부품이 하나라도 있으면 파일을 쓰지 않고 실패한다.

실행(윈도우 빌드, 저장소 루트):
  uv export --locked --no-dev --extra desktop --no-emit-project --no-hashes --format requirements-txt -o packaging/build/runtime-requirements.txt
  uv run python -I -X utf8 tools/make_notices.py --requirements packaging/build/runtime-requirements.txt --bundle-modules packaging/build/bundled-modules.txt --out packaging/dist/yakdong-rx/THIRD_PARTY_NOTICES.txt
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parent.parent
FRAGMENTS = ROOT / "packaging" / "licenses"
FRONTEND = ROOT / "frontend"
APP_LICENSE = ROOT / "LICENSE"
PRETENDARD = ROOT / "frontend" / "public" / "licenses" / "Pretendard-OFL.txt"

#: 휠 안 원문에 더해 함께 실을 조각(third-party-licenses.md 3·4절).
SUPPLEMENTS: dict[str, tuple[str, ...]] = {
    "pywebview": ("webview2-sdk.txt",),
    "lxml": ("lxml-bundled.txt", "LGPL-2.1.txt"),
    "cryptography": ("openssl.txt",),
}
#: 휠에 원문 파일이 없는 부품 — 상류 저장소의 원문을 고정 조각으로 둔다.
REPLACEMENTS: dict[str, str] = {"proxy-tools": "proxy-tools.txt"}
#: 묶음에 실행 파일 틀(부트로더)만 남기는 빌드 도구 — 닫힘 밖이지만 원문을 이 기계의 설치에서 싣는다.
TOOL_DISTS: tuple[str, ...] = ("pyinstaller",)
#: 파이썬 부품 밖의 고정 조각. 순서대로 싣는다.
STANDALONE: tuple[str, ...] = ("inno-setup.txt", "microsoft-redistributables.txt")
#: 이 앱 자신 — 묶음 대조에서 뺀다. 묶음 목록에 이 모듈 이름이 없으면 목록 모양이 틀린 것이다.
SELF = "yakdong-rx"
SELF_MODULE = "yakdong_rx"

_LICENSE_NAME = re.compile(r"^(?:LICEN[CS]E|COPYING|NOTICE|AUTHORS)", re.IGNORECASE)
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_RULE = "=" * 78


class NoticeError(Exception):
    """고지 파일을 만들 수 없다. 메시지는 빌드 기록에 그대로 남는다(부품 이름·판만 싣는다)."""


@dataclass
class Entry:
    name: str
    version: str
    license: str
    texts: list[tuple[str, str]] = field(default_factory=list)
    note: str = ""


def runtime_requirements(text: str) -> list[tuple[str, str]]:
    """``uv export`` 글자에서 이 기계에 깔리는 ``(정규 이름, 잠금 판)``만."""
    found: list[tuple[str, str]] = []
    for line in text.splitlines():
        if not line.strip() or line[0] in "# \t-":
            continue
        req = Requirement(line)
        if req.marker is not None and not req.marker.evaluate():
            continue
        pins = [spec.version for spec in req.specifier if spec.operator == "=="]
        if len(pins) != 1:
            raise NoticeError(f"{req.name}: 잠금 판이 하나로 정해지지 않았습니다")
        found.append((canonicalize_name(req.name), pins[0]))
    if not found:
        raise NoticeError("부품 목록이 비었습니다")
    return found


def _distributions(path: list[str] | None) -> Iterable[metadata.Distribution]:
    return metadata.distributions(path=path) if path is not None else metadata.distributions()


def _find(name: str, path: list[str] | None) -> metadata.Distribution:
    for dist in _distributions(path):
        if canonicalize_name(dist.metadata["Name"] or "") == name:
            return dist
    raise NoticeError(f"{name}: 이 환경에 깔려 있지 않습니다")


def _license_label(dist: metadata.Distribution) -> str:
    meta = dist.metadata
    if meta.get("License-Expression"):
        return meta["License-Expression"]
    text = (meta.get("License") or "").strip()
    if text and "\n" not in text and len(text) <= 60:
        return text
    classifiers = [c.split(" :: ")[-1] for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
    return ", ".join(classifiers) or "(아래 원문)"


def _in_dist_info(item: metadata.PackagePath) -> bool:
    return bool(item.parts) and item.parts[0].endswith(".dist-info")


def license_texts(dist: metadata.Distribution) -> list[tuple[str, str]]:
    """부품이 ``dist-info``에 실은 원문 ``(파일 이름, 글자)``. ``License-File`` 칸이 먼저, 없으면 이름으로 찾는다."""
    texts: list[tuple[str, str]] = []
    for name in dist.metadata.get_all("License-File") or []:
        body = dist.read_text(f"licenses/{name}") or dist.read_text(name)
        if body:
            texts.append((name, body))
    if not texts:
        for item in dist.files or []:
            if _in_dist_info(item) and _LICENSE_NAME.match(item.name):
                texts.append((item.name, item.read_text(encoding="utf-8")))
    return texts


def _sbom_lines(dist: metadata.Distribution) -> list[str]:
    """휠이 실은 CycloneDX 목록(러스트 크레이트 등)의 이름·판·라이선스 — 크레이트별 원문은 휠에 다 있지 않다."""
    lines: list[str] = []
    for item in dist.files or []:
        if _in_dist_info(item) and "sboms" in item.parts and item.name.endswith(".json"):
            data = json.loads(item.read_text(encoding="utf-8"))
            for comp in data.get("components", []):
                exprs = [lic.get("expression") or (lic.get("license") or {}).get("id", "") for lic in comp.get("licenses", [])]
                label = " / ".join(e for e in exprs if e) or "(표기 없음)"
                lines.append(f"  {comp.get('name')} {comp.get('version')} — {label}")
    return lines


def _fragment(name: str, fragments: Path) -> tuple[str, str]:
    path = fragments / name
    if not path.is_file():
        raise NoticeError(f"고정 조각이 없습니다: {name}")
    return (name, path.read_text(encoding="utf-8"))


def _entry(dist: metadata.Distribution, name: str, fragments: Path, note: str = "") -> Entry:
    entry = Entry(name=name, version=dist.version, license=_license_label(dist), note=note)
    if name in REPLACEMENTS:
        entry.texts.append(_fragment(REPLACEMENTS[name], fragments))
    else:
        entry.texts.extend(license_texts(dist))
    if not entry.texts:
        raise NoticeError(f"{name} {dist.version}: 라이선스 원문을 찾지 못했습니다")
    for extra in SUPPLEMENTS.get(name, ()):
        entry.texts.append(_fragment(extra, fragments))
    sbom = _sbom_lines(dist)
    if sbom:
        entry.texts.append(("함께 묶인 구성 요소(휠의 SBOM 목록)", "\n".join(sbom)))
    return entry


def _top_levels(dist: metadata.Distribution) -> set[str]:
    names: set[str] = set()
    for item in dist.files or []:
        if not item.parts or _in_dist_info(item):
            continue
        head = item.parts[0].split(".")[0]
        if _IDENT.match(head):
            names.add(head)
    return names


def bundled_distributions(modules_text: str, path: list[str] | None = None) -> set[str]:
    """묶음 모듈 이름 목록을 깔린 부품의 정규 이름으로. 표준 라이브러리 등 부품에 닿지 않는 이름은 버린다."""
    wanted = {line.strip().split(".")[0] for line in modules_text.splitlines() if line.strip()}
    if SELF_MODULE not in wanted:
        # 명세가 목록을 잘못 뽑으면 대조가 말없이 무력해진다 — 앱 자신이 없는 목록은 받지 않는다.
        raise NoticeError(f"묶음 모듈 목록에 {SELF_MODULE}가 없습니다 — 명세의 목록 만들기를 확인하세요")
    found = {
        canonicalize_name(dist.metadata["Name"] or "")
        for dist in _distributions(path)
        if _top_levels(dist) & wanted
    }
    found.discard(SELF)
    return found


def python_entries(
    requirements_text: str, modules_text: str, fragments: Path = FRAGMENTS, path: list[str] | None = None
) -> list[Entry]:
    closure = runtime_requirements(requirements_text)
    entries: list[Entry] = []
    for name, version in closure:
        dist = _find(name, path)
        if dist.version != version:
            raise NoticeError(f"{name}: 잠금 판 {version}인데 깔린 판은 {dist.version}입니다")
        entries.append(_entry(dist, name, fragments))
    known = {name for name, _ in closure}
    for name in sorted(bundled_distributions(modules_text, path) - known - set(TOOL_DISTS)):
        entries.append(_entry(_find(name, path), name, fragments, note="잠금 파일 닫힘 밖이지만 묶음 분석에서 발견됨"))
    for name in TOOL_DISTS:
        entries.append(_entry(_find(name, path), name, fragments, note="빌드 도구 — 실행 파일의 부트로더만 묶임"))
    return entries


def frontend_entries(frontend: Path = FRONTEND) -> list[Entry]:
    """``package-lock.json``의 런타임 항목을 ``node_modules`` 원문으로."""
    lock = json.loads((frontend / "package-lock.json").read_text(encoding="utf-8"))
    entries: list[Entry] = []
    for key, info in sorted(lock.get("packages", {}).items()):
        if not key or info.get("dev") or info.get("devOptional"):
            continue
        folder = frontend / key
        name = key.rsplit("node_modules/", 1)[-1]
        try:
            installed = json.loads((folder / "package.json").read_text(encoding="utf-8"))["version"]
        except (OSError, KeyError, ValueError):
            raise NoticeError(f"{name}: node_modules에 깔려 있지 않습니다") from None
        if installed != info.get("version"):
            raise NoticeError(f"{name}: 잠금 판 {info.get('version')}인데 깔린 판은 {installed}입니다")
        texts = [
            (item.name, item.read_text(encoding="utf-8"))
            for item in sorted(folder.iterdir())
            if item.is_file() and _LICENSE_NAME.match(item.name)
        ]
        if not texts:
            raise NoticeError(f"{name} {installed}: 라이선스 원문을 찾지 못했습니다")
        entries.append(Entry(name=name, version=installed, license=info.get("license") or "(아래 원문)", texts=texts))
    if not entries:
        raise NoticeError("화면 부품 목록이 비었습니다")
    return entries


def other_entries(
    python_license: Path, fragments: Path = FRAGMENTS, app_license: Path = APP_LICENSE, pretendard: Path = PRETENDARD
) -> list[Entry]:
    if not python_license.is_file():
        raise NoticeError("파이썬 실행기의 LICENSE.txt를 찾지 못했습니다")
    version = ".".join(str(part) for part in sys.version_info[:3])
    entries = [
        Entry("Python", version, "PSF-2.0 (+ 함께 배포되는 부품의 라이선스)",
              [("LICENSE.txt", python_license.read_text(encoding="utf-8"))]),
        Entry("Pretendard", "", "OFL-1.1", [(pretendard.name, pretendard.read_text(encoding="utf-8"))]),
    ]
    for name in STANDALONE:
        entries.append(Entry(Path(name).stem, "", "(아래 원문)", [_fragment(name, fragments)]))
    entries.append(Entry("약동", "", "MIT", [("LICENSE", app_license.read_text(encoding="utf-8"))]))
    return entries


def _block(entry: Entry) -> list[str]:
    head = f"{entry.name} {entry.version}".strip()
    lines = [_RULE, f"{head} — {entry.license}"]
    if entry.note:
        lines.append(f"({entry.note})")
    lines.append(_RULE)
    for title, body in entry.texts:
        lines += ["", f"--- {title} ---", "", body.strip(), ""]
    return lines


def _summary(entries: list[Entry]) -> list[str]:
    return [f"  {f'{e.name} {e.version}'.strip()} — {e.license}" for e in entries]


def render(python: list[Entry], frontend: list[Entry], others: list[Entry]) -> str:
    lines = [
        "약동 — 제3자 라이선스 고지 (Third-party notices)",
        "",
        "이 파일은 설치본을 만들 때 잠금 파일(uv.lock·package-lock.json)과 묶음 목록에서 자동으로 만들었습니다.",
        "설치본에 함께 묶인 부품마다 그 부품이 스스로 밝힌 라이선스 원문을 싣습니다.",
        "각 부품에는 그 부품의 라이선스가 적용됩니다. 약동 자체의 코드 라이선스는 맨 아래 「약동」 절에 있습니다.",
        "",
        "[파이썬 부품]",
        *_summary(python),
        "",
        "[화면 부품]",
        *_summary(frontend),
        "",
        "[그 밖의 묶임 요소]",
        *_summary(others),
        "",
    ]
    for entry in [*python, *frontend, *others]:
        lines += _block(entry)
    return "\n".join(lines).rstrip() + "\n"


def build(
    requirements_text: str,
    modules_text: str,
    python_license: Path,
    *,
    fragments: Path = FRAGMENTS,
    frontend: Path = FRONTEND,
    app_license: Path = APP_LICENSE,
    pretendard: Path = PRETENDARD,
    path: list[str] | None = None,
) -> str:
    return render(
        python_entries(requirements_text, modules_text, fragments, path),
        frontend_entries(frontend),
        other_entries(python_license, fragments, app_license, pretendard),
    )


def python_license_path() -> Path:
    """파이썬 설치의 ``LICENSE.txt`` — ``site.setcopyright``와 같은 자리를 본다(python.org 판은 설치 폴더, 독립 빌드는 ``lib/python3.x``)."""
    here = Path(os.__file__).parent
    for candidate in (Path(sys.base_prefix) / "LICENSE.txt", here / "LICENSE.txt", here.parent / "LICENSE.txt"):
        if candidate.is_file():
            return candidate
    raise NoticeError("파이썬 실행기의 LICENSE.txt를 찾지 못했습니다")


def main(argv: Iterable[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # 윈도우 빌드 기계 표준 출력은 cp1252 — 한글 문구가 죽인다
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="제3자 라이선스 고지 파일 만들기")
    parser.add_argument("--requirements", type=Path, required=True, help="uv export 결과 파일")
    parser.add_argument("--bundle-modules", type=Path, required=True, help="PyInstaller 명세가 남긴 묶음 모듈 이름 목록")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        text = build(
            args.requirements.read_text(encoding="utf-8"),
            args.bundle_modules.read_text(encoding="utf-8"),
            python_license_path(),
        )
    except NoticeError as exc:
        print(f"라이선스 고지를 만들지 못했습니다: {exc}", file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    # 받는 사람은 윈도우 메모장으로 연다 — 오류 보고 파일과 같은 BOM·CRLF.
    args.out.write_text(text, encoding="utf-8-sig", newline="\r\n")
    print(f"라이선스 고지를 썼습니다: {args.out.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
