"""Render a designspec.json as a one-page visual sheet.

Makes the extraction legible. You can see at a glance whether the skill read
the template correctly: palette swatches, typefaces, canvas, margin, and the
word budget drawn as bars against the ceiling.

Drawn in the template's own palette, so the sheet looks like the deck it
describes.

Usage:
    python specsheet.py designspec.json -o specsheet.png
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle


def draw(spec: dict, out: Path, title: str | None = None):
    pal = [p["hex"] for p in spec["palette"]]
    ink = "#" + (pal[0] if pal else "000000")
    paper = "#" + (pal[1] if len(pal) > 1 else "FFFFFF")
    tint = "#" + (pal[2] if len(pal) > 2 else "EAEBEE")
    muted = "#9A9DA5"

    # A very light ink is unreadable on paper; fall back to black.
    if int(pal[0], 16) > 0xBBBBBB if pal else False:
        ink = "#111111"

    budget = spec["word_budget"]
    order = sorted(budget.items(),
                   key=lambda kv: -(kv[1].get("font_pt_median") or 0))
    order = [(r, b) for r, b in order if r not in ("chrome",)]
    motifs = (spec.get("motifs") or [])[:5]

    vroles = [(r, p) for r, p in
              ((spec.get("voice") or {}).get("by_role") or {}).items()
              if r in ("title", "subhead", "body", "label", "caption")]
    vroles.sort(key=lambda kv: -(budget.get(kv[0], {}).get("font_pt_median") or 0))
    vrules = spec.get("voice_rules") or {}
    gfx = spec.get("graphics") or {}
    exemplars = (dict(vroles).get("title") or {}).get("exemplars", [])[:3]

    # Size the page to the content instead of clipping it.
    units = (13 + 13.5 + 5.5 + 2 * 6.2 + 12.5 + 8.5 + 19 + 12
             + len(order) * 9.5 + 8 + 8 + 12 + 13
             + (6 + len(motifs) * 8.4 if motifs else 0) + 22)
    if vroles:
        units += 12 + 6 + len(vroles) * 7.0 + 10 + (len(exemplars) * 4.6 + 6
                                                    if exemplars else 0)
    if gfx:
        units += 12 + 6 + 5 * 6.4
    UNIT_IN = 0.117
    fig = plt.figure(figsize=(11.7, units * UNIT_IN))
    fig.patch.set_facecolor(paper)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 100)
    ax.set_ylim(0, units)
    ax.axis("off")

    M = 8.0
    y = units - 8.0

    def text(x, yy, s, size=11, color=None, weight="normal", ha="left",
             style="normal", family="DejaVu Sans"):
        ax.text(x, yy, s, fontsize=size, color=color or ink, ha=ha,
                va="center", fontweight=weight, style=style, family=family)

    def rule(yy, w=100 - 2 * M, color=None, lw=1.2):
        ax.plot([M, M + w], [yy, yy], color=color or tint, lw=lw,
                solid_capstyle="butt")

    # ---------------------------------------------------------------- header
    ax.add_patch(Rectangle((0, y - 4), 100, 12, facecolor=ink, lw=0))
    text(M, y + 2.0, "DESIGN SPEC", size=13, color=paper, weight="bold")
    text(100 - M, y + 2.0, "deck-emulator", size=11, color=muted, ha="right")
    y -= 13

    text(M, y, title or spec["source"], size=25, weight="bold")
    y -= 6.5
    c = spec["canvas"]
    text(M, y, f"{c['width_in']} x {c['height_in']} in "
               f"\u00b7 {spec['geometry']['slide_count']} slides "
               f"\u00b7 margin {spec['geometry']['margin_in']} in",
         size=12, color=muted)
    y -= 7

    # ------------------------------------------------------------- typefaces
    text(M, y, "TYPEFACES", size=10.5, weight="bold", color=muted)
    y -= 5.5
    f = spec["fonts"]
    for lab, face in (("Headings", f["header_face"]), ("Body", f["body_face"])):
        text(M, y, lab, size=11, color=muted)
        text(M + 18, y, str(face), size=15, weight="bold")
        y -= 6.2

    emb = f.get("MUST_BUILD_ON_TEMPLATE")
    ax.add_patch(Rectangle((M, y - 5.4), 100 - 2 * M, 8.2,
                           facecolor=ink if emb else tint, lw=0))
    msg = ("FONTS EMBEDDED  \u00b7  you must build on the template package"
           if emb else
           "No embedded fonts  \u00b7  safe to build from scratch")
    text(M + 2.5, y - 1.3, msg, size=11.5, weight="bold",
         color=paper if emb else ink)
    y -= 12.5

    # --------------------------------------------------------------- palette
    text(M, y, "PALETTE", size=10.5, weight="bold", color=muted)
    y -= 8.5
    sw, gap = 15.5, 3.0
    for i, p in enumerate(spec["palette"][:5]):
        x = M + i * (sw + gap)
        hexv = "#" + p["hex"]
        ax.add_patch(Rectangle((x, y - 5), sw, 11, facecolor=hexv,
                               edgecolor=tint, lw=1.0))
        text(x, y - 8.6, hexv, size=10, weight="bold")
        role = ["dominant", "ground", "support", "accent", ""][i] if i < 5 else ""
        text(x, y - 11.6, role, size=9, color=muted)
    y -= 19

    # ---------------------------------------------------------- word budget
    ax.add_patch(Rectangle((M, y - 4.6), 100 - 2 * M, 8.0, facecolor=ink, lw=0))
    text(M + 2.5, y - 0.6, "WORD BUDGET", size=11.5, weight="bold", color=paper)
    text(100 - M - 2.5, y - 0.6, "target and ceiling per region", size=10,
         color=muted, ha="right")
    y -= 12

    budget = spec["word_budget"]
    widest = max((b["ceiling_words"] for _, b in order), default=1)
    scale = (100 - 2 * M - 40) / max(widest, 1)

    for role, b in order:
        text(M, y, role, size=12, weight="bold")
        pt = b.get("font_pt_median")
        text(M, y - 3.4, f"{pt}pt \u00b7 n={b['samples']}", size=9, color=muted)

        x0 = M + 22
        ax.add_patch(Rectangle((x0, y - 2.0), b["ceiling_words"] * scale, 4.2,
                               facecolor=tint, lw=0))
        ax.add_patch(Rectangle((x0, y - 2.0), b["target_words"] * scale, 4.2,
                               facecolor=ink, lw=0))
        text(x0 + b["ceiling_words"] * scale + 2.5, y,
             f"{b['target_words']} target, {b['ceiling_words']} max",
             size=10, color=muted)
        y -= 9.5

    y -= 1
    rule(y)
    y -= 7

    # ---------------------------------------------------------------- density
    d = spec["density"]
    text(M, y, "DENSITY", size=10.5, weight="bold", color=muted)
    y -= 8
    text(M, y, str(d["words_per_slide_median"]), size=34, weight="bold")
    text(M + 17, y + 1.6, "words per slide, median", size=12)
    text(M + 17, y - 2.6, f"{d['words_per_slide_max']} on the densest slide",
         size=10, color=muted)
    y -= 12

    ax.add_patch(Rectangle((M, y - 5.6), 100 - 2 * M, 8.4, facecolor=tint, lw=0))
    text(M + 2.5, y - 1.4,
         "When in doubt, use fewer words. Under budget reads as confident.",
         size=11.5, weight="bold")
    y -= 13

    # ------------------------------------------------------------------ voice
    if vroles:
        ax.add_patch(Rectangle((M, y - 4.6), 100 - 2 * M, 8.0,
                               facecolor=ink, lw=0))
        text(M + 2.5, y - 0.6, "VOICE", size=11.5, weight="bold", color=paper)
        text(100 - M - 2.5, y - 0.6, "measured, not prescribed", size=10,
             color=muted, ha="right")
        y -= 12

        CAPS = {"upper": "ALL CAPS", "title": "Title Case",
                "sentence": "Sentence case", "lower": "lowercase",
                "none": "mixed"}
        TERM = {"full_stop": "full stop", "question": "question mark",
                "exclamation": "exclamation", "colon": "colon",
                "ellipsis": "ellipsis", "none": "no full stop"}
        text(M + 22, y, "capitalisation", size=9, color=muted)
        text(M + 46, y, "ends with", size=9, color=muted)
        text(M + 68, y, "shape", size=9, color=muted)
        y -= 6
        for role, p in vroles:
            text(M, y, role, size=11.5, weight="bold")
            text(M + 22, y, CAPS.get(p["capitalisation"]["dominant"], "?"),
                 size=10.5)
            text(M + 46, y, TERM.get(p["terminal_punctuation"]["dominant"], "?"),
                 size=10.5)
            frag = p["shape"]["fragment_rate"]
            if (p["rhythm"]["words_per_block_median"] >= 12
                    and p["shape"].get("substantive_sentences", 0) >= 3):
                frag = p["shape"]["fragment_rate_substantive"]
            text(M + 68, y, "noun phrases" if frag >= 0.5 else "full sentences",
                 size=10.5)
            y -= 7.0

        if exemplars:
            y -= 2
            text(M, y, "the template's own titles", size=9, color=muted)
            y -= 4.6
            for ex in exemplars:
                text(M + 2, y, f"\u201c{ex[:64]}\u201d", size=11,
                     style="italic")
                y -= 4.6

        allowed = vrules.get("big_statement_allowed")
        rate = vrules.get("template_big_statement_rate", 0)
        ax.add_patch(Rectangle((M, y - 5.6), 100 - 2 * M, 8.4,
                               facecolor=tint if allowed else ink, lw=0))
        text(M + 2.5, y - 1.4,
             (f"Stacked fragments used in {rate:.0%} of blocks \u00b7 permitted"
              if allowed else
              "\u201cTwo words. Three words.\u201d  \u00b7  BANNED, the "
              "template never does this"),
             size=11, weight="bold", color=ink if allowed else paper)
        y -= 12

    # --------------------------------------------------------------- graphics
    if gfx:
        ax.add_patch(Rectangle((M, y - 4.6), 100 - 2 * M, 8.0,
                               facecolor=ink, lw=0))
        text(M + 2.5, y - 0.6, "GRAPHICS", size=11.5, weight="bold",
             color=paper)
        text(100 - M - 2.5, y - 0.6, "the drawn language", size=10,
             color=muted, ha="right")
        y -= 12

        c, st = gfx.get("corners", {}), gfx.get("stroke", {})
        rl, im = gfx.get("rules", {}), gfx.get("images", {})
        ef, fl = gfx.get("effects", {}), gfx.get("fills", {})
        rows = [
            ("corners", c.get("style", "?")
             + (f" \u00b7 {c['radius_pct']}% radius" if c.get("radius_pct") else "")),
            ("outlines", f"{st.get('used_rate', 0):.0%} of shapes"
             + (f" \u00b7 {st['dominant_width_pt']}pt"
                if st.get("dominant_width_pt") else "")),
            ("rules", f"{rl.get('count', 0)}"
             + (f" \u00b7 {rl.get('weight_pt')}pt {rl.get('orientation', '')}"
                if rl.get("count") else " \u00b7 none, do not add any")),
            ("images", f"{im.get('count', 0)}"
             + (f" \u00b7 {im.get('dominant_aspect')} \u00b7 "
                f"{', '.join(im.get('treatments', {})) or 'untreated'}"
                if im.get("count") else "")),
            ("depth", ("flat \u00b7 no shadows or gradients"
                       if ef.get("shadow_rate", 0) < 0.05
                       and not fl.get("gradient_used")
                       else f"shadows on {ef.get('shadow_rate', 0):.0%}"
                            + (" \u00b7 gradients"
                               if fl.get("gradient_used") else ""))),
        ]
        for lab, val in rows:
            text(M, y, lab, size=10.5, color=muted)
            text(M + 22, y, val, size=11.5, weight="bold")
            y -= 6.4

    # ---------------------------------------------------------------- motifs
    if motifs:
        text(M, y, "MOTIFS TO CARRY OVER", size=10.5, weight="bold", color=muted)
        y -= 6
        for m in motifs:
            ax.add_patch(Rectangle((M, y - 1.4), 1.6, 3.4, facecolor=ink, lw=0))
            text(M + 4, y + 0.3, m["name"].replace("_", " "), size=11.5,
                 weight="bold")
            note = m.get("note", "")
            text(M + 4, y - 3.2, note[:78], size=9.5, color=muted)
            y -= 8.4

    text(M, max(4.0, y - 1.5),
         "Generated by deck-emulator \u00b7 extract_design.py",
         size=9, color=muted)

    fig.savefig(out, dpi=110, facecolor=paper)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("spec")
    ap.add_argument("-o", "--out", default="specsheet.png")
    ap.add_argument("--title", default=None)
    args = ap.parse_args()

    spec = json.loads(Path(args.spec).read_text(encoding="utf8"))
    draw(spec, Path(args.out), args.title)
    print(f"wrote {Path(args.out).resolve()}")


if __name__ == "__main__":
    main()
