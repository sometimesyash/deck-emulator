"""Lay every slide of a rendered deck onto one image.

A QA agent given sixteen separate files inspects sixteen slides in isolation
and reports what is wrong with each. That misses the whole class of defect
that only exists in comparison: a card taller here than there, an eyebrow that
drifts left on one slide, a slide half as full as its neighbours, a motif that
appears three times out of sixteen and so reads as an accident.

A contact sheet makes those visible in one look, and costs one image instead
of sixteen.

Usage:
    python contactsheet.py render/ -o sheet.png [--cols 4]
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

from PIL import Image, ImageDraw

BG = (24, 24, 27)
LABEL = (235, 235, 238)
DIM = (120, 122, 128)
PAD = 18
GAP = 14
LABEL_H = 22


def _slide_no(p: Path) -> int:
    m = re.search(r"(\d+)", p.stem)
    return int(m.group(1)) if m else 0


def collect(folder: Path) -> list[Path]:
    seen, out = set(), []
    for p in sorted(folder.rglob("*")):
        if p.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            continue
        key = str(p.resolve()).lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return sorted(out, key=_slide_no)


def build_sheet(paths, out, cols=4, width=520):
    """Return (path, "RxC"). `paths` may be a folder or a list of files."""
    if isinstance(paths, (str, Path)):
        paths = collect(Path(paths))
    paths = [Path(p) for p in paths]
    if not paths:
        raise ValueError("no images to lay out")

    with Image.open(paths[0]) as im:
        ar = im.size[1] / im.size[0]
    tw = width
    th = int(round(tw * ar))
    rows = (len(paths) + cols - 1) // cols

    sheet_w = PAD * 2 + cols * tw + (cols - 1) * GAP
    sheet_h = PAD * 2 + rows * (th + LABEL_H) + (rows - 1) * GAP
    sheet = Image.new("RGB", (sheet_w, sheet_h), BG)
    draw = ImageDraw.Draw(sheet)

    for i, p in enumerate(paths):
        r, c = divmod(i, cols)
        x = PAD + c * (tw + GAP)
        y = PAD + r * (th + LABEL_H + GAP)
        try:
            with Image.open(p) as im:
                im = im.convert("RGB").resize((tw, th), Image.LANCZOS)
                sheet.paste(im, (x, y + LABEL_H))
        except Exception:
            draw.rectangle([x, y + LABEL_H, x + tw, y + th + LABEL_H],
                           outline=DIM)
        draw.text((x + 2, y + 5), f"{_slide_no(p) or i + 1:02d}", fill=LABEL)
        draw.text((x + 34, y + 5), p.name, fill=DIM)
        # A hairline round each slide, so a white slide on a dark sheet still
        # shows where its edges are.
        draw.rectangle([x, y + LABEL_H, x + tw - 1, y + LABEL_H + th - 1],
                       outline=(60, 60, 66))

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out, f"{rows}x{cols}"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder")
    ap.add_argument("-o", "--out", default="sheet.png")
    ap.add_argument("--cols", type=int, default=4)
    ap.add_argument("--width", type=int, default=520,
                    help="thumbnail width in px")
    args = ap.parse_args()

    p, grid = build_sheet(Path(args.folder), Path(args.out),
                          cols=args.cols, width=args.width)
    print(f"{grid} contact sheet -> {p.resolve()}")


if __name__ == "__main__":
    main()
