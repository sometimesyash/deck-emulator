"""Audit a built deck against the design spec it was meant to emulate.

This is the deterministic half of QA. It catches what a human eye is bad at:
word creep, margin drift, lost fonts, off-palette colour, voice drift, and a
deck quietly becoming barer than the design it copied.

Run this BEFORE the QA agent. Cheap failures first.

Usage:
    python audit.py built.pptx designspec.json [--strict] [--lenient]

Exit code 1 if any FAIL. Exit 0 with warnings otherwise.

On severity. An earlier version graded everything as a warning, and a deck
came back "AUDIT PASSED with 8 warnings" while carrying a PHOTO placeholder,
one image across sixteen slides, and half the template's word density. A
cosmetic word overrun and "your deck is visually empty" cannot be the same
class of problem. So the checks that decide whether the deck is usable at all
now fail, and only genuinely cosmetic drift warns.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import statistics
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from extract_design import extract  # reuse the same measurement code
from accessibility import check as a11y_check
from voice import compare as voice_compare

TOL_DENSITY = 1.35     # allow 35% more words per slide than the template
FLOOR_DENSITY = 0.55   # ...and no less than 55% of it. See below.
TOL_MARGIN = 0.9       # content may not sit closer than 90% of template margin
FLOOR_RICHNESS = 0.45  # visual elements per slide, against the template
FLOOR_IMAGES = 0.35    # images per slide, against the template

# Text that is scaffolding, not content. Any of these in a finished deck is a
# blocking defect: a real one shipped to a real reviewer in a real build.
PLACEHOLDER_RE = re.compile(
    r"^(?:photo|image|picture|img|logo|chart|graph|diagram|icon|placeholder"
    r"|lorem\b.*|tbd|tba|todo|xxx+|x{4,}|sample text|your text here"
    r"|click to add.*|insert .*here|\[.*\]|<.*>)$", re.I)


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

    # ---- 4. WORD DENSITY. A wall above and a floor below.
    #
    # The skill used to enforce only the ceiling, and its doctrine said "when
    # in doubt, use fewer words". With nothing pushing back, a builder
    # optimising against the only measured quantity lands on near-empty
    # slides, which pass every check and look nothing like the template.
    # Emptiness is a failure mode, not a safe default.
    t_med = spec["density"]["words_per_slide_median"]
    g_med = got["density"]["words_per_slide_median"]
    g_max = got["density"]["words_per_slide_max"]
    limit = t_med * TOL_DENSITY
    floor = t_med * FLOOR_DENSITY
    if g_med > limit:
        fails.append(
            f"TOO WORDY. {g_med} words per slide median against the "
            f"template's {t_med}. Ceiling is {limit:.0f}. "
            f"Cut roughly {int(g_med - t_med)} words per slide. "
            f"Prefer deleting whole sentences over trimming adjectives.")
    elif g_med < floor:
        fails.append(
            f"TOO SPARSE. {g_med} words per slide median against the "
            f"template's {t_med}, which is under the {floor:.0f} floor. "
            f"Being under budget is not automatically safe: this deck says "
            f"far less per slide than the design it copies, so it reads as "
            f"thin rather than confident. Add about "
            f"{int(t_med - g_med)} words per slide of real content, or merge "
            f"slides so each one carries a full idea.")
    elif g_med > t_med:
        warns.append(f"density {g_med} words/slide vs template {t_med} "
                     f"(inside tolerance, but the template is tighter)")
    else:
        info.append(f"density {g_med} words/slide vs template {t_med}")

    # Individual slides that are nearly empty, even when the median is fine.
    thin = [(s["index"], sum(e["words"] for e in s["text"]
                             if e["role"] not in ("chrome", "nav")))
            for s in got["slides"]]
    barren = [(i, w) for i, w in thin if w <= max(4, t_med * 0.15)]
    if barren:
        msg = (f"{len(barren)} slide(s) carry almost no content: "
               + ", ".join(f"s{i} ({w} words)" for i, w in barren[:6])
               + ". A slide with four words and a rule is not restraint, it "
                 "is an empty slide. Give it a real idea or cut it.")
        (fails if len(barren) >= 2 else warns).append(msg)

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
        if t_r["count"] == 0 and g_r["per_slide"] >= 0.6:
            fails.append(
                f"graphics: {g_r['count']} dividing rules added where the "
                f"template has none. A thin accent line under a heading is "
                f"the clearest signal a machine made the slide. Remove them "
                f"and separate with whitespace or a filled band.")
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
        # commonest way an emulation quietly becomes a document. This used to
        # be a warning. It was the single most accurate description of a bad
        # build the audit produced, and it passed the deck anyway.
        t_rich = (t_g.get("richness") or {})
        g_rich = (g_g.get("richness") or {})
        t_ps, g_ps = t_rich.get("per_slide", 0), g_rich.get("per_slide", 0)
        if t_ps >= 1.5 and g_ps < t_ps * FLOOR_RICHNESS:
            fails.append(
                f"VISUALLY BARE. {g_ps} visual elements per slide against the "
                f"template's {t_ps}. The template is a rich design and this "
                f"is a text document wearing its colours. Every slide needs "
                f"something that carries it: an image, a chart, a filled "
                f"band, a diagram or a large number.")
        t_ip, g_ip = t_rich.get("images_per_slide", 0), g_rich.get("images_per_slide", 0)
        if t_ip >= 1.0 and g_ip < t_ip * FLOOR_IMAGES:
            fails.append(
                f"IMAGERY MISSING. {g_ip} images per slide against the "
                f"template's {t_ip}. Imagery is central to this design, not "
                f"decoration on top of it. Source or generate real visuals.")
        elif t_ip >= 0.5 and g_ip == 0:
            fails.append(
                f"NO IMAGERY AT ALL. The template carries {t_ip} images per "
                f"slide and the deck has none.")

        # Motifs the spec named as part of the language. If the extractor
        # said "reproduce the scrim or the text will not hold" and the output
        # has no scrim, that is a conformance failure, not a silent pass.
        named = {m["name"] for m in (spec.get("motifs") or [])}
        if "gradients" in named and not g_g["fills"]["gradient_used"]:
            warns.append("motif: template uses gradient fills, deck has none")
        if "text_on_image" in named and t_i.get("scrim_used") \
                and not g_i.get("scrim_used") and g_i["count"]:
            warns.append("motif: template sets text on a scrim over imagery, "
                         "deck does not")
        if "filled_bands" in named and g_rich.get("bands_per_slide", 0) < 0.3:
            warns.append("motif: filled bands are a signature element of this "
                         "template and the deck barely uses them")
        if "border_art" in named and g_g["rules"].get("border_art", 0) == 0:
            fails.append(
                "motif: the template repeats decorative border art on every "
                "slide. It is a large part of what makes the design "
                "recognisable, and the deck reproduces none of it.")
        if "full_bleed_image" in named and \
                not g_i["placement"].get("full_bleed") and g_i["count"]:
            warns.append("motif: template uses full-bleed imagery, deck does not")
    elif t_g:
        info.append("graphics: nothing comparable found in the output")

    # ---- 10. PLACEHOLDER TEXT. Always blocking.
    #
    # A real build shipped a grey PHOTO box in the finished deck. Scaffolding
    # that reaches a reviewer costs more credibility than any layout defect.
    left = []
    for s in got["slides"]:
        for e in s["text"]:
            t = e["text"].strip()
            if t and PLACEHOLDER_RE.match(t):
                left.append((s["index"], t[:30]))
    if left:
        fails.append(
            f"PLACEHOLDER TEXT still in the deck: "
            + ", ".join(f"s{i} {t!r}" for i, t in left[:8])
            + ". Replace with real content, or remove the element. "
              "d.photo_slot() is for drafts and must not survive to a build.")

    # ---- 11. ACCESSIBILITY. Contrast and type size are arithmetic, so they
    #          are checked here rather than left to an agent looking at a
    #          render. Navy text on a navy panel is invisible on a projector
    #          and entirely plausible in the code that produced it.
    a_fails, a_warns = a11y_check(got, spec)
    fails.extend(a_fails)
    warns.extend(a_warns)
    if not a_fails and not a_warns:
        info.append("accessibility: contrast and type size clear")

    return fails, warns, info


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("deck")
    ap.add_argument("spec")
    ap.add_argument("--strict", action="store_true",
                    help="treat per-role ceiling breaches as failures")
    ap.add_argument("--lenient", action="store_true",
                    help="downgrade every failure to a warning and always "
                         "exit 0. For inspecting a work in progress, never "
                         "for signing one off.")
    ap.add_argument("--uservoice", default=None,
                    help="uservoice.json from voiceprint.py, so register is "
                         "checked against the writer rather than the template")
    args = ap.parse_args()

    spec = json.loads(Path(args.spec).read_text(encoding="utf8"))
    uv = (json.loads(Path(args.uservoice).read_text(encoding="utf8"))
          if args.uservoice else None)
    fails, warns, info = audit(Path(args.deck), spec, strict=args.strict,
                               uservoice=uv)

    if args.lenient:
        warns, fails = warns + fails, []

    for t in info:
        print(f"  ok   {t}")
    for t in warns:
        print(f"  WARN {t}")
    for t in fails:
        print(f"  FAIL {t}")

    print()
    if fails:
        print(f"AUDIT FAILED: {len(fails)} blocking, {len(warns)} warnings")
        print("Blocking failures are defects a reviewer would see. Fix them "
              "before rendering for QA.")
        sys.exit(1)
    if args.lenient:
        print(f"AUDIT (lenient): {len(warns)} issue(s), none enforced")
        return
    print(f"AUDIT PASSED with {len(warns)} warnings")
    if warns:
        print("Warnings are cosmetic drift. Worth a look, not blocking.")


if __name__ == "__main__":
    main()
