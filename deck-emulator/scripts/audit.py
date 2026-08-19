"""Audit a built deck against the design spec it was meant to emulate.

This is the deterministic half of QA. It catches what a human eye is bad at:
word creep, margin drift, lost fonts, off-palette colour. The QA agent catches
what a script is bad at: overlap, collision, things that simply look wrong.

Run this BEFORE the QA agent. Cheap failures first.

Usage:
    python audit.py built.pptx designspec.json [--strict]

Exit code 1 if any FAIL. Exit 0 with warnings otherwise.
"""
from __future__ import annotations

import argparse
import json
import shutil
import statistics
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from extract_design import extract  # reuse the same measurement code
from voice import compare as voice_compare

TOL_DENSITY = 1.35     # allow 35% more words per slide than the template
TOL_MARGIN = 0.9       # content may not sit closer than 90% of template margin


def audit(built: Path, spec: dict, strict=False, uservoice: dict | None = None):
    """Returns (fails, warns, info)."""
    fails, warns, info = [], [], []

    # Work on a copy: an open deck holds a lock.
    tmp = Path(tempfile.mkdtemp(prefix="deckaudit-")) / built.name
    shutil.copy2(built, tmp)
    got = extract(tmp, verbose=True)

    # ---- 1. embedded fonts survived
    if spec["fonts"].get("MUST_BUILD_ON_TEMPLATE"):
        with zipfile.ZipFile(tmp) as z:
            n = sum(1 for n_ in z.namelist()
                    if "fonts/" in n_ and n_.endswith(".fntdata"))
        want = len(spec["fonts"].get("embedded_faces") or [])
        if n == 0:
            fails.append(
                "EMBEDDED FONTS LOST. The template embedded its typefaces and "
                "the output has none. You built from a blank Presentation "
                "instead of on top of the template package. The deck will "
                "reflow into a fallback face on any other machine.")
        elif want and n < want:
            warns.append(f"embedded fonts: {n} present, template had {want}")
        else:
            info.append(f"embedded fonts: {n} carried through")

    # ---- 2. typefaces actually used
    want_head = spec["fonts"]["header_face"]
    want_body = spec["fonts"]["body_face"]
    got_faces = {f["typeface"] for f in got["fonts"]["all_faces"]}
    for want in (want_head, want_body):
        if want and want not in got_faces:
            fails.append(f"typeface '{want}' from the template is not used "
                         f"anywhere in the output. Faces found: "
                         f"{', '.join(sorted(got_faces)) or 'none'}")

    # ---- 3. canvas
    if (round(got["canvas"]["width_in"], 2) != round(spec["canvas"]["width_in"], 2)
            or round(got["canvas"]["height_in"], 2) != round(spec["canvas"]["height_in"], 2)):
        fails.append(
            f"canvas {got['canvas']['width_in']}x{got['canvas']['height_in']} "
            f"does not match template "
            f"{spec['canvas']['width_in']}x{spec['canvas']['height_in']}")

    # ---- 4. WORD DENSITY. The headline check.
    t_med = spec["density"]["words_per_slide_median"]
    g_med = got["density"]["words_per_slide_median"]
    g_max = got["density"]["words_per_slide_max"]
    limit = t_med * TOL_DENSITY
    if g_med > limit:
        fails.append(
            f"TOO WORDY. {g_med} words per slide median against the "
            f"template's {t_med}. Ceiling is {limit:.0f}. "
            f"Cut roughly {int(g_med - t_med)} words per slide. "
            f"Prefer deleting whole sentences over trimming adjectives.")
    elif g_med > t_med:
        warns.append(f"density {g_med} words/slide vs template {t_med} "
                     f"(inside tolerance, but the template is tighter)")
    else:
        info.append(f"density {g_med} words/slide vs template {t_med}")

    over = [(s["index"], sum(e["words"] for e in s["text"]
                             if e["role"] != "chrome"))
            for s in got["slides"]]
    hot = [(i, w) for i, w in over if w > spec["density"]["words_per_slide_max"]]
    for i, w in hot:
        warns.append(f"slide {i}: {w} words, more than any single template "
                     f"slide ({spec['density']['words_per_slide_max']})")

    # ---- 5. per-role ceilings
    for role, b in spec["word_budget"].items():
        if role in ("chrome", "contact"):
            continue
        blocks = [e for s in got["slides"] for e in s["text"]
                  if e["role"] == role]
        if not blocks:
            continue
        busted = [e for e in blocks if e["words"] > b["ceiling_words"]]
        if busted:
            worst = max(busted, key=lambda e: e["words"])
            msg = (f"{role}: {len(busted)} block(s) over the {b['ceiling_words']}"
                   f"-word ceiling (template target {b['target_words']}). "
                   f"Worst is {worst['words']} words: {worst['text'][:56]!r}")
            (fails if strict else warns).append(msg)

    # ---- 6. margins
    m = spec["geometry"]["margin_in"]
    floor = m * TOL_MARGIN
    W, H = spec["canvas"]["width_in"], spec["canvas"]["height_in"]
    bleed = []
    for s in got["slides"]:
        for e in s["text"]:
            # Chrome and nav legitimately live in the margin zone; that is what
            # a margin is for. Only content counts.
            if not e["text"].strip() or e["role"] in ("chrome", "nav"):
                continue
            if (e["left"] < floor or e["top"] < floor
                    or e["right"] > W - floor or e["bottom"] > H - floor):
                bleed.append((s["index"], e["text"].strip()[:34]))
    if bleed:
        shown = "; ".join(f"s{i} {t!r}" for i, t in bleed[:5])
        warns.append(f"{len(bleed)} text block(s) inside the {m}in margin: "
                     f"{shown}")
    else:
        info.append(f"margins clear at {m}in")

    # ---- 7. palette discipline
    t_pal = {p["hex"] for p in spec["palette"][:6]}
    g_pal = [p["hex"] for p in got["palette"][:8]]
    strays = [c for c in g_pal if c not in t_pal]
    if len(strays) > 2:
        warns.append("colours outside the template palette: "
                     + ", ".join("#" + c for c in strays[:6]))

    # ---- 8. VOICE DRIFT. Does the deck sound like the template and the
    #        writer, or like a language model? Capitalisation and terminal
    #        punctuation are the two things a reader registers without
    #        knowing they registered them, and the stacked-fragment
    #        declarative is the loudest single tell.
    if spec.get("voice"):
        for sev, msg in voice_compare(got.get("voice") or {}, spec["voice"],
                                      uservoice):
            (fails if sev == "FAIL" else warns).append("voice: " + msg)
    else:
        info.append("voice: spec predates voice extraction, check skipped")

    # ---- 9. GRAPHICS DRIFT. A deck can match every colour and still be
    #        visibly a different design: rounded cards on a hard-edged
    #        template, shadows on a flat one, a hairline rule under every
    #        heading where the template had none.
    t_g, g_g = spec.get("graphics"), got.get("graphics")
    if t_g and g_g:
        t_c, g_c = t_g["corners"], g_g["corners"]
        if t_c["style"] != g_c["style"] and (g_c["rounded_shapes"]
                                             + g_c["square_shapes"]) >= 3:
            fails.append(
                f"graphics: template corners are {t_c['style']}, the deck's "
                f"are {g_c['style']}. Use d.shape(), which binds to the "
                f"template, instead of drawing rectangles directly.")
        elif (t_c["style"] == "rounded" and g_c["radius_pct"]
                and abs(t_c["radius_pct"] - g_c["radius_pct"]) > 4):
            warns.append(f"graphics: corner radius {g_c['radius_pct']}% "
                         f"against the template's {t_c['radius_pct']}%")

        t_s, g_s = t_g["stroke"], g_g["stroke"]
        if t_s["used_rate"] <= 0.08 and g_s["used_rate"] > 0.25:
            warns.append(
                f"graphics: {g_s['used_rate']:.0%} of shapes carry an outline "
                f"against the template's {t_s['used_rate']:.0%}. This design "
                f"separates with fill and whitespace, not borders.")
        elif (t_s["dominant_width_pt"] and g_s["dominant_width_pt"]
              and abs(t_s["dominant_width_pt"] - g_s["dominant_width_pt"]) > 0.75):
            warns.append(f"graphics: strokes at {g_s['dominant_width_pt']}pt "
                         f"against the template's {t_s['dominant_width_pt']}pt")

        t_sh = t_g["effects"]["shadow_rate"]
        g_sh = g_g["effects"]["shadow_rate"]
        if t_sh < 0.05 and g_sh >= 0.15:
            fails.append(
                f"graphics: shadows on {g_sh:.0%} of shapes. The template is "
                f"flat ({t_sh:.0%}). Depth effects break a flat design more "
                f"visibly than any colour error.")
        if not t_g["fills"]["gradient_used"] and g_g["fills"]["gradient_used"]:
            warns.append("graphics: gradient fills used, template has none")

        t_r, g_r = t_g["rules"], g_g["rules"]
        if t_r["count"] == 0 and g_r["per_slide"] >= 0.8:
            fails.append(
                f"graphics: {g_r['count']} hairline rules added where the "
                f"template has none. A thin rule under every heading is the "
                f"clearest signal a machine made the slide.")
        elif t_r["count"] and t_r["weight_pt"] and g_r["weight_pt"] and \
                abs(t_r["weight_pt"] - g_r["weight_pt"]) > 0.5:
            warns.append(f"graphics: rules at {g_r['weight_pt']}pt against "
                         f"the template's {t_r['weight_pt']}pt")

        t_i, g_i = t_g["images"], g_g["images"]
        if t_i["count"] and not g_i["count"]:
            warns.append(f"graphics: template carries {t_i['per_slide']} "
                         f"images per slide, the deck has none")
        elif g_i["count"] and t_i["dominant_aspect"] and \
                g_i["dominant_aspect"] != t_i["dominant_aspect"]:
            warns.append(f"graphics: images at {g_i['dominant_aspect']} "
                         f"against the template's {t_i['dominant_aspect']}. "
                         f"d.image() crops to the template aspect.")
        if t_i.get("scrim_used") and g_i["text_over_image"] and \
                not g_i.get("scrim_used"):
            warns.append("graphics: text set over imagery with no scrim; the "
                         "template protects its type with one")

        # A deck of pure text against a template that carries visuals is the
        # commonest way an emulation quietly becomes a document.
        t_vis = (t_i["per_slide"] + t_g["charts"]["count"]
                 + t_g["tables"]["count"] + t_g["rules"]["per_slide"])
        g_vis = (g_i["per_slide"] + g_g["charts"]["count"]
                 + g_g["tables"]["count"] + g_g["rules"]["per_slide"])
        if t_vis >= 0.8 and g_vis < t_vis * 0.35:
            warns.append(
                "graphics: the deck is far barer than the template. Every "
                "slide should earn a visual: a diagram, a chart, a filled "
                "band or a large number.")
    elif t_g:
        info.append("graphics: nothing comparable found in the output")

    return fails, warns, info


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("deck")
    ap.add_argument("spec")
    ap.add_argument("--strict", action="store_true",
                    help="treat per-role ceiling breaches as failures")
    ap.add_argument("--uservoice", default=None,
                    help="uservoice.json from voiceprint.py, so register is "
                         "checked against the writer rather than the template")
    args = ap.parse_args()

    spec = json.loads(Path(args.spec).read_text(encoding="utf8"))
    uv = (json.loads(Path(args.uservoice).read_text(encoding="utf8"))
          if args.uservoice else None)
    fails, warns, info = audit(Path(args.deck), spec, strict=args.strict,
                               uservoice=uv)

    for t in info:
        print(f"  ok   {t}")
    for t in warns:
        print(f"  WARN {t}")
    for t in fails:
        print(f"  FAIL {t}")

    print()
    if fails:
        print(f"AUDIT FAILED: {len(fails)} blocking, {len(warns)} warnings")
        sys.exit(1)
    print(f"AUDIT PASSED with {len(warns)} warnings")


if __name__ == "__main__":
    main()
