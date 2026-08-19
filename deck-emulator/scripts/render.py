"""Render a .pptx to per-slide PNGs so a QA agent can actually look at it.

Tries, in order:
  1. PowerPoint via COM (Windows, best fidelity, honours embedded fonts)
  2. LibreOffice `soffice` -> PDF -> `pdftoppm` (cross platform)

Always renders from a COPY. A deck open in PowerPoint holds a lock and both
python-pptx and soffice will fail on it.

Usage:
    python render.py deck.pptx -o out/            # all slides
    python render.py deck.pptx -o out/ --slides 3 7
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PP_SAVE_AS_PNG = 18


def _copy(src: Path) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="deckrender-")) / src.name
    shutil.copy2(src, tmp)
    return tmp


def render_powershell(src: Path, out: Path) -> list[Path]:
    """Drive PowerPoint through PowerShell COM. Windows only."""
    out.mkdir(parents=True, exist_ok=True)
    ps = f"""
$ErrorActionPreference = 'Stop'
Get-Process POWERPNT -ErrorAction SilentlyContinue |
    ForEach-Object {{ Stop-Process -Id $_.Id -Force }}
Start-Sleep -Seconds 2
$pp = New-Object -ComObject PowerPoint.Application
Start-Sleep -Seconds 2
$pres = $pp.Presentations.Open('{src}', $true, $false, $false)
Start-Sleep -Seconds 2
$pres.SaveCopyAs('{out / "slide.png"}', {PP_SAVE_AS_PNG})
Start-Sleep -Seconds 2
$pres.Close()
$pp.Quit()
"""
    subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                   check=True, capture_output=True, timeout=600)
    # Windows globbing is case-insensitive, so *.PNG and *.png collide.
    # Deduplicate on the resolved path and sort by trailing slide number.
    seen, pngs = set(), []
    for p in list(out.rglob("*.PNG")) + list(out.rglob("*.png")):
        key = str(p.resolve()).lower()
        if p.is_file() and key not in seen:
            seen.add(key)
            pngs.append(p)

    def slide_no(p: Path) -> int:
        m = re.search(r"(\d+)", p.stem)
        return int(m.group(1)) if m else 0

    return sorted(pngs, key=slide_no)


def render_soffice(src: Path, out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise RuntimeError("LibreOffice not found on PATH")
    subprocess.run([soffice, "--headless", "--convert-to", "pdf",
                    "--outdir", str(out), str(src)],
                   check=True, capture_output=True, timeout=600)
    pdf = out / (src.stem + ".pdf")
    if not pdf.exists():
        raise RuntimeError("soffice produced no PDF")
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        subprocess.run([pdftoppm, "-jpeg", "-r", "150", str(pdf),
                        str(out / "slide")], check=True, timeout=600)
        return sorted(out.glob("slide-*.jpg"))
    try:
        import fitz  # PyMuPDF
    except ImportError as e:
        raise RuntimeError(
            "Need pdftoppm on PATH or `pip install pymupdf` to split the PDF"
        ) from e
    doc = fitz.open(pdf)
    paths = []
    for i, page in enumerate(doc, 1):
        p = out / f"slide-{i:02d}.png"
        page.get_pixmap(dpi=150).save(p)
        paths.append(p)
    return paths


def render(src, out, slides=None) -> list[Path]:
    src, out = Path(src).resolve(), Path(out).resolve()
    work = _copy(src)
    errors = []
    for fn in (render_powershell, render_soffice):
        try:
            paths = fn(work, out)
            if paths:
                return paths
            errors.append(f"{fn.__name__}: produced no images")
        except Exception as e:
            errors.append(f"{fn.__name__}: {e}")
    raise RuntimeError("all renderers failed:\n  " + "\n  ".join(errors))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("deck")
    ap.add_argument("-o", "--out", default="render")
    ap.add_argument("--slides", nargs="*", type=int, default=None)
    args = ap.parse_args()

    paths = render(args.deck, args.out, args.slides)
    print(f"rendered {len(paths)} slides to {Path(args.out).resolve()}")
    for p in paths:
        print(" ", p)


if __name__ == "__main__":
    main()
