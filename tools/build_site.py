"""소개 웹페이지 묶기(011-N8).

``site/``의 손으로 쓴 HTML·CSS에 앱과 같은 글꼴·브랜드 그림과 설명서의 화면 사진을 더해 게시 폴더 하나를 만든다.
글꼴·그림·사진은 저장소에 두 벌 두지 않고 원본 자리에서 묶을 때 복사한다. 묶은 뒤 페이지가 가리키는 같은 사이트
안 파일이 모두 있는지 확인한다 — 하나라도 없으면 종료 코드 1.

실행: ``python -I tools/build_site.py <게시 폴더>`` (저장소 루트). 게시 워크플로(``.github/workflows/pages.yml``)가 부른다.
"""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"

# 게시 폴더 안 자리 → 저장소 원본
COPIES: dict[str, Path] = {
    "fonts/PretendardVariable.woff2": ROOT / "frontend/public/fonts/PretendardVariable.woff2",
    "licenses/Pretendard-OFL.txt": ROOT / "frontend/public/licenses/Pretendard-OFL.txt",
    "brand-mark.png": ROOT / "frontend/public/brand-mark.png",
    "favicon.svg": ROOT / "frontend/public/favicon.svg",
    "img/prescription.png": ROOT / "docs/guide/img/prescription.png",
    "img/find.png": ROOT / "docs/guide/img/find.png",
    "img/compare.png": ROOT / "docs/guide/img/compare.png",
}

_REF = re.compile(r"""(?:src|href)="([^"]+)"|url\("([^"]+)"\)""")


def local_refs(text: str) -> set[str]:
    """페이지·스타일이 가리키는 같은 사이트 안 경로. 바깥 주소·쪽 안 이동·메일 링크는 뺀다."""
    refs = set()
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)  # 주석 안의 자리표시(011-N21 구글 폼 칸)는 게시되지 않는다
    for m in _REF.finditer(text):
        ref = m.group(1) or m.group(2)
        if re.match(r"[a-z][a-z0-9+.-]*:", ref) or ref.startswith(("#", "//")) or ref == "./":
            continue
        refs.add(ref.split("#", 1)[0])
    return refs


def _check_out(out: Path) -> None:
    """지워도 되는 게시 폴더인지 본다 — 저장소 루트·원본 폴더·그 윗 폴더를 잘못 넘겨 지우지 않게."""
    out = out.resolve()
    if ROOT.is_relative_to(out) or SITE.is_relative_to(out) or out.is_relative_to(SITE):
        raise ValueError(f"게시 폴더로 쓸 수 없는 자리: {out}")
    if out.is_relative_to(ROOT) and out.relative_to(ROOT).parts[0] != "_site":
        raise ValueError(f"저장소 안에서는 _site 아래만 게시 폴더로 쓴다: {out}")


def build(out: Path) -> list[str]:
    """게시 폴더를 새로 만들고, 가리키는데 없는 파일 목록을 돌려준다."""
    _check_out(out)
    clash = [rel for rel in COPIES if (SITE / rel).exists()]
    if clash:
        raise ValueError(f"site/에 묶을 때 복사할 파일과 같은 이름이 있다: {clash}")
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(SITE, out)
    for rel, src in COPIES.items():
        dest = out / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
    missing = []
    for page in ("index.html", "style.css"):
        for ref in sorted(local_refs((out / page).read_text(encoding="utf-8"))):
            if not (out / ref).is_file():
                missing.append(f"{page}: {ref}")
    return missing


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("사용법: python -I tools/build_site.py <게시 폴더>", file=sys.stderr)
        return 2
    try:
        missing = build(Path(argv[0]).resolve())
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    for line in missing:
        print("없는 파일:", line, file=sys.stderr)
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
