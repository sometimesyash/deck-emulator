"""Recover a template's reusable design assets, not just its measurements.

Everything else in this skill measures the template and hands the builder
numbers. That is right for typography, colour and geometry, which can be
reconstructed from a number. It is wrong for imagery, which cannot.

A template that runs a Greek meander border across every slide, a parchment
texture behind its content and a wave graphic at the foot has an identity that
lives in those files. Told only "5.5 images per slide, 3:2, cropped", a
builder either invents its own art or ships nothing, and both outcomes look
nothing like the design. The observed failure was the second: a rich template
emulated with one image across sixteen slides.

So this pulls the actual files out and, more importantly, works out which of
them are design furniture and which are content.

    FURNITURE   backgrounds, textures, borders, rules, corner art, motifs.
                Part of the design system. Reuse them.
    CONTENT     photographs of people, screenshots, charts, logos, anything
                specific to what the original deck was about. Never reuse
                these: they belong to the other deck's subject, and in the
                case of people they belong to the people.

The split is made on how each image is USED across the deck rather than on
what the file looks like, because placement is the honest signal. A picture
that appears at the same coordinates on fourteen slides is furniture whatever
it depicts. A picture that appears once in a content column is not, however
decorative it looks.

Usage:
    python assets.py template.pptx -o assets/ [--json assets.json]
"""
from __future__ import annotations

import argparse
import json
import shutil
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from pptx import Presentation

try:
    from PIL import Image
except ImportError:
    Image = None

EMU_PER_INCH = 914400
R_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"

# Video and audio are never design furniture, and they are what makes these
# files enormous. Skipped entirely.
SKIP_EXT = {".mp4", ".mov", ".avi", ".wmv", ".m4v", ".mp3", ".wav", ".m4a"}
RASTER = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tiff", ".webp"}
VECTOR = {".svg", ".emf", ".wmf"}


def _in(v) -> float:
    return round(float(v) / EMU_PER_INCH, 4) if v is not None else 0.0


def _walk(shapes, out, slide_idx):
    for sh in shapes:
        try:
            if sh.shape_type == 6 and hasattr(sh, "shapes"):
                _walk(sh.shapes, out, slide_idx)
                continue
        except Exception:
            pass
        if sh._element.tag.split("}")[-1] != "pic":
            continue
        try:
            blip = sh._element.find(f".//{A_NS}blip")
            rid = blip.get(f"{R_NS}embed") if blip is not None else None
            if not rid:
                continue
            part = sh.part.related_part(rid)
            out.append({
                "slide": slide_idx,
                "target": part.partname.split("/")[-1],
                "left": _in(sh.left), "top": _in(sh.top),
                "width": _in(sh.width), "height": _in(sh.height),
            })
        except Exception:
            continue


def _complexity(z, full, ext) -> tuple[float, int]:
    """(transparent fraction, rough colour count) for a raster asset.

    Cheap proxies that separate flat cut-out artwork from screenshots and
    photographs. A designer's motif is a handful of flat colours on a
    transparent field. A screenshot is opaque and busy. Both can be the same
    size and both can carry an alpha channel, so neither signal works alone.
    """
    if ext not in RASTER or Image is None:
        return 0.0, 0
    try:
        with Image.open(z.open(full)) as im:
            im = im.convert("RGBA")
            sm = im.resize((min(im.size[0], 96), min(im.size[1], 96)))
            px = list(sm.getdata())
    except Exception:
        return 0.0, 0
    if not px:
        return 0.0, 0
    opaque = [q for q in px if q[3] > 32]
    if not opaque:
        return 1.0, 0
    transparent = 1 - len(opaque) / len(px)
    colours = len({(q[0] // 24, q[1] // 24, q[2] // 24) for q in opaque})
    return round(transparent, 3), colours


def classify(uses: list[dict], w_in: float, h_in: float, px: tuple | None,
             slide_w: float, slide_h: float, n_slides: int,
             transparent: float, colours: int) -> tuple[str, str]:
    """Return (role, why).

    Ordered by confidence: placement evidence first, then appearance, then a
    cautious default. Anything unproven is content, because wrongly treating a
    photograph as furniture would splash someone's face across a new deck.
    """
    n_uses = len(uses)
    slides_used = len({u["slide"] for u in uses})
    covers = any(u["width"] >= slide_w * 0.9 and u["height"] >= slide_h * 0.9
                 for u in uses)
    positions = Counter((round(u["left"], 1), round(u["top"], 1)) for u in uses)
    repeated_pos = positions.most_common(1)[0][1] if positions else 0
    recurring = slides_used >= max(3, n_slides * 0.3)

    if covers and recurring:
        return "background", (f"covers the slide on {slides_used} of "
                              f"{n_slides} slides")
    if covers:
        return "background", "covers a full slide"

    strip = any((u["width"] >= slide_w * 0.5 and u["height"] <= slide_h * 0.18)
                or (u["height"] >= slide_h * 0.5 and u["width"] <= slide_w * 0.18)
                for u in uses)
    if strip and recurring:
        return "border", (f"long thin graphic repeating on {slides_used} "
                          f"slides")
    if recurring and repeated_pos >= 3:
        return "motif", (f"appears at the same position on {repeated_pos} "
                         f"slides")
    if recurring:
        return "motif", f"recurs across {slides_used} slides"
    if strip:
        return "border", "long thin graphic"

    # Flat artwork on a transparent field is reusable. Anything opaque and
    # busy is a screenshot, a chart or a photograph, whatever its shape.
    # An earlier version tested transparency alone and classified a
    # screenshot of a telemetry widget as an illustration, which then went
    # into a rebuilt deck.
    flat = colours <= 14
    cutout = transparent >= 0.25
    small = w_in <= slide_w * 0.12 and h_in <= slide_h * 0.18
    squarish = 0.7 <= (w_in / h_in if h_in else 1) <= 1.4

    if small and squarish and flat:
        return "icon", "small, square and flat"
    if cutout and flat:
        return "illustration", (f"flat cut-out artwork, {colours} colours, "
                                f"{transparent:.0%} transparent")
    if cutout and not flat:
        return "content", (f"transparent but busy ({colours} colours): "
                           f"likely a screenshot or a cut-out photograph")
    if px and px[0] >= 900 and w_in >= slide_w * 0.25:
        return "photo", "large opaque raster in a content position"
    return "content", f"opaque, {colours} colours, used once"


REUSABLE = {"background", "border", "motif", "illustration", "icon"}


def extract_assets(pptx: Path, outdir: Path | None = None) -> dict:
    prs = Presentation(str(pptx))
    slide_w, slide_h = _in(prs.slide_width), _in(prs.slide_height)
    n_slides = len(prs.slides)

    uses = []
    for i, slide in enumerate(prs.slides, 1):
        _walk(slide.shapes, uses, i)
    by_target = defaultdict(list)
    for u in uses:
        by_target[u["target"]].append(u)

    assets, skipped = [], []
    with zipfile.ZipFile(pptx) as z:
        names = {n.split("/")[-1]: n for n in z.namelist()
                 if n.startswith("ppt/media/")}
        for fname, full in sorted(names.items()):
            ext = Path(fname).suffix.lower()
            size = z.getinfo(full).file_size
            if ext in SKIP_EXT:
                skipped.append({"file": fname, "reason": "audio or video",
                                "bytes": size})
                continue

            u = by_target.get(fname, [])
            px, has_alpha = None, False
            if ext in RASTER and Image is not None:
                try:
                    with Image.open(z.open(full)) as im:
                        px = im.size
                        has_alpha = im.mode in ("RGBA", "LA", "P")
                except Exception:
                    pass
            transparent, colours = _complexity(z, full, ext)

            if not u:
                # Present in the package but not placed on any slide: layout
                # or master art. Still design furniture, and often the most
                # reusable part of a template.
                role, why = "unplaced", "in the package, not on any slide"
                w_in = h_in = 0.0
            else:
                w_in = max(x["width"] for x in u)
                h_in = max(x["height"] for x in u)
                role, why = classify(u, w_in, h_in, px, slide_w, slide_h,
                                     n_slides, transparent, colours)

            assets.append({
                "file": fname, "role": role, "why": why,
                "reusable": role in REUSABLE,
                "uses": len(u),
                "slides": sorted({x["slide"] for x in u}),
                "placed_in": [round(w_in, 2), round(h_in, 2)],
                "pixels": list(px) if px else None,
                "alpha": has_alpha,
                "transparent": transparent,
                "colours": colours,
                "bytes": size,
                "vector": ext in VECTOR,
            })

        if outdir:
            outdir = Path(outdir)
            outdir.mkdir(parents=True, exist_ok=True)
            for a in assets:
                if not a["reusable"]:
                    continue
                sub = outdir / a["role"]
                sub.mkdir(exist_ok=True)
                dest = sub / a["file"]
                with z.open(names[a["file"]]) as src, open(dest, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                a["path"] = str(dest)

    by_role = Counter(a["role"] for a in assets)
    reusable = [a for a in assets if a["reusable"]]
    return {
        "source": pptx.name,
        "canvas": {"width_in": slide_w, "height_in": slide_h},
        "slides": n_slides,
        "counts": dict(by_role),
        "reusable_count": len(reusable),
        "skipped": skipped,
        "assets": sorted(assets, key=lambda a: (not a["reusable"],
                                                a["role"], -a["uses"])),
        "guidance": {
            "backgrounds": [a["file"] for a in assets if a["role"] == "background"],
            "borders": [a["file"] for a in assets if a["role"] == "border"],
            "motifs": [a["file"] for a in assets if a["role"] == "motif"],
            "illustrations": [a["file"] for a in assets
                              if a["role"] == "illustration"],
            "icons": [a["file"] for a in assets if a["role"] == "icon"],
            "do_not_reuse": [a["file"] for a in assets
                             if a["role"] in ("photo", "content")],
        },
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("template")
    ap.add_argument("-o", "--out", default="assets",
                    help="directory to write reusable assets into")
    ap.add_argument("--json", default=None,
                    help="also write the manifest here")
    ap.add_argument("--all", action="store_true",
                    help="extract content imagery too. Think before using "
                         "this: photographs of people belong to the deck they "
                         "came from.")
    args = ap.parse_args()

    global REUSABLE
    if args.all:
        REUSABLE = REUSABLE | {"photo", "content", "unplaced"}

    man = extract_assets(Path(args.template), Path(args.out))
    if args.json:
        Path(args.json).write_text(json.dumps(man, indent=2), encoding="utf8")

    print(f"{man['slides']} slides, {len(man['assets'])} images")
    for role, n in sorted(man["counts"].items(), key=lambda kv: -kv[1]):
        mark = "reuse " if role in REUSABLE else "      "
        print(f"  {mark} {role:<13} {n}")
    if man["skipped"]:
        mb = sum(s["bytes"] for s in man["skipped"]) / 1048576
        print(f"  skipped {len(man['skipped'])} audio/video ({mb:.0f} MB)")

    print(f"\ndesign furniture, safe to reuse:")
    for a in man["assets"]:
        if a["reusable"]:
            print(f"  {a['role']:<13} {a['file']:<16} {a['why']}")

    dnr = man["guidance"]["do_not_reuse"]
    if dnr:
        print(f"\ncontent imagery, do NOT reuse ({len(dnr)}): "
              f"{', '.join(dnr[:6])}"
              + (" ..." if len(dnr) > 6 else ""))
        print("  These belong to the original deck's subject. Source your own.")
    print(f"\nwrote {args.out}/")


if __name__ == "__main__":
    main()
