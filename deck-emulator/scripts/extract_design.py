"""Decompose a .pptx template into a machine-readable design spec.

The premise: a good template is a design system that somebody already solved.
Fonts, palette, margins, type scale, geometry and - the part everyone misses -
how many WORDS each region was drawn to hold. Emulating a template means
honouring all of it, the word budget included.

Usage:
    python extract_design.py template.pptx -o designspec.json [--verbose]

Output: designspec.json consumed by deckkit.py and read by the agents.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from pptx import Presentation
from pptx.util import Emu

sys.path.insert(0, str(Path(__file__).resolve().parent))

from graphics import extract_graphics
from voice import derive_rules
from voice import profile as voice_profile

EMU_PER_INCH = 914400
NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}


# --------------------------------------------------------------------------
# low level helpers
# --------------------------------------------------------------------------
def emu_to_in(v) -> float:
    if v is None:
        return 0.0
    return round(float(v) / EMU_PER_INCH, 4)


def words(text: str) -> int:
    return len([w for w in re.split(r"\s+", text.strip()) if w])


def run_size_pt(run, shape) -> float | None:
    """Point size of a run, falling back to the raw XML when inherited."""
    if run.font.size is not None:
        return round(run.font.size.pt, 1)
    rPr = run._r.find(f"{{{NS['a']}}}rPr")
    if rPr is not None and rPr.get("sz"):
        return round(int(rPr.get("sz")) / 100.0, 1)
    return None


def run_colour(run) -> str | None:
    try:
        c = run.font.color
        if c is not None and c.type is not None and c.rgb is not None:
            return str(c.rgb).upper()
    except Exception:
        pass
    rPr = run._r.find(f"{{{NS['a']}}}rPr")
    if rPr is not None:
        srgb = rPr.find(f".//{{{NS['a']}}}srgbClr")
        if srgb is not None and srgb.get("val"):
            return srgb.get("val").upper()
    return None


def run_typeface(run) -> str | None:
    if run.font.name:
        return run.font.name
    rPr = run._r.find(f"{{{NS['a']}}}rPr")
    if rPr is not None:
        latin = rPr.find(f"{{{NS['a']}}}latin")
        if latin is not None and latin.get("typeface"):
            return latin.get("typeface")
    return None


def shape_fill_colour(shape) -> str | None:
    """Solid fill colour of a shape, read from XML to dodge inheritance."""
    try:
        spPr = shape._element.find(f".//{{{NS['a']}}}solidFill/..")
    except Exception:
        return None
    el = shape._element
    for sf in el.iter(f"{{{NS['a']}}}solidFill"):
        parent = sf.getparent()
        if parent is not None and parent.tag.endswith("spPr"):
            srgb = sf.find(f"{{{NS['a']}}}srgbClr")
            if srgb is not None and srgb.get("val"):
                return srgb.get("val").upper()
            return None
    return None


# --------------------------------------------------------------------------
# role inference
# --------------------------------------------------------------------------
CAPS_RE = re.compile(r"^[^a-z]*$")
CONTACT_RE = re.compile(r"(https?://|www\.|@[\w.-]+\.\w{2,}|\.com\b|\.org\b)", re.I)


def mark_chrome(slides: list[dict], n_slides: int) -> int:
    """Flag persistent furniture: nav, footers, page numbers, watermarks.

    Matched on text alone, not text plus position, because template nav often
    shifts a little between slides. Anything recurring across the deck is
    chrome, not content, and must not pollute the word budget: otherwise every
    prose block gets averaged down against a one-word nav item.
    """
    seen = defaultdict(set)
    for s in slides:
        for e in s["text"]:
            key = e["text"].strip().lower()
            # Only short blocks can be furniture. Long repeated blocks are
            # placeholder prose, and their length IS the designer's intent for
            # that region, so they must stay in the budget.
            if key and e["words"] <= 6:
                seen[key].add(s["index"])
    threshold = max(2, int(n_slides * 0.4))
    chrome_keys = {k for k, v in seen.items() if len(v) >= threshold}
    n = 0
    for s in slides:
        for e in s["text"]:
            if e["words"] <= 6 and e["text"].strip().lower() in chrome_keys:
                e["role"] = "chrome"
                n += 1
    return n


def infer_margin(entries: list[dict], slide_w: float) -> float:
    """The margin a designer used is the smallest left edge they returned to.

    Not the median of all left edges: most blocks sit inside the grid, so the
    median describes the interior, not the frame.
    """
    lefts = [round(e["left"], 2) for e in entries if e["left"] > 0.05]
    rights = [round(slide_w - e["right"], 2) for e in entries
              if 0.05 < slide_w - e["right"] < slide_w * 0.5]
    cands = []
    for series in (lefts, rights):
        counts = Counter(series)
        recurring = sorted(x for x, n in counts.items() if n >= 2)
        if recurring:
            cands.append(recurring[0])
        elif series:
            cands.append(min(series))
    return round(min(cands), 3) if cands else round(slide_w * 0.05, 3)


def classify(entry: dict, sizes_on_slide: list[float], slide_h: float) -> str:
    """Assign a semantic role to a text block.

    Deliberately heuristic. The agent reviews and can override, but this gets
    the word budgets grouped sensibly without human input.
    """
    size = entry["font_size"] or 0
    txt = entry["text"].strip()
    n_words = entry["words"]
    top = entry["top"]
    is_caps = bool(txt) and CAPS_RE.match(txt) and any(c.isalpha() for c in txt)
    biggest = max(sizes_on_slide) if sizes_on_slide else 0
    median = statistics.median(sizes_on_slide) if sizes_on_slide else 0

    if CONTACT_RE.search(txt):
        return "contact"

    # A short, very large, mostly-numeric block is a stat callout.
    if size >= median * 1.6 and n_words <= 3:
        digits = sum(c.isdigit() for c in txt)
        if digits and digits >= len(txt.replace(" ", "")) * 0.3:
            return "stat"

    if size >= biggest * 0.85 and size >= median * 1.5:
        return "title"
    # Short uppercase blocks are eyebrows and column headers, whatever their
    # size relative to the slide median. Sizing alone misfiles them as body on
    # any slide whose median is dragged down by other small type, and once
    # they land in the body bucket they wreck the measured prose voice: a
    # paragraph role reported as ALL CAPS at one word per block.
    if is_caps and n_words <= 8 and size < biggest * 0.55:
        return "label" if top > slide_h * 0.12 else "nav"
    if is_caps and size <= median * 0.85 and n_words <= 8:
        return "label" if top > slide_h * 0.12 else "nav"
    if size >= median * 1.12 and n_words <= 12:
        return "subhead"
    if n_words >= 18:
        return "body"
    if size <= median * 0.8:
        return "caption"
    # A short block at body size is a caption or a stub, not prose. Calling it
    # body pollutes the word budget and the voice profile alike.
    if n_words <= 4 and size < biggest * 0.5:
        return "caption"
    return "body"


# --------------------------------------------------------------------------
# traversal
# --------------------------------------------------------------------------
def walk(shapes, out_text, out_pics, out_rects, slide_w, slide_h, depth=0):
    for shape in shapes:
        try:
            if shape.shape_type == 6 and hasattr(shape, "shapes"):  # GROUP
                walk(shape.shapes, out_text, out_pics, out_rects,
                     slide_w, slide_h, depth + 1)
                continue
        except Exception:
            pass

        left, top = emu_to_in(shape.left), emu_to_in(shape.top)
        wid, hei = emu_to_in(shape.width), emu_to_in(shape.height)

        if shape.shape_type == 13:  # PICTURE
            out_pics.append({"left": left, "top": top, "width": wid,
                             "height": hei,
                             "covers_slide": wid >= slide_w * 0.9 and hei >= slide_h * 0.9})
            continue

        if not getattr(shape, "has_text_frame", False):
            continue

        tf = shape.text_frame
        full = tf.text or ""
        if not full.strip():
            fill = shape_fill_colour(shape)
            if fill and wid > 0.05 and hei > 0.05:
                out_rects.append({"left": left, "top": top, "width": wid,
                                  "height": hei, "fill": fill,
                                  "is_band": wid >= slide_w * 0.6 or hei <= 0.12})
            continue

        sizes, faces, colours, bolds = [], [], [], []
        for para in tf.paragraphs:
            for run in para.runs:
                if not run.text.strip():
                    continue
                sz = run_size_pt(run, shape)
                if sz:
                    sizes.append(sz)
                tf_name = run_typeface(run)
                if tf_name:
                    faces.append(tf_name)
                col = run_colour(run)
                if col:
                    colours.append(col)
                bolds.append(bool(run.font.bold))

        out_text.append({
            "text": full,
            "left": left, "top": top, "width": wid, "height": hei,
            "right": round(left + wid, 4), "bottom": round(top + hei, 4),
            "font_size": max(sizes) if sizes else None,
            "typeface": Counter(faces).most_common(1)[0][0] if faces else None,
            "colour": Counter(colours).most_common(1)[0][0] if colours else None,
            "bold": any(bolds),
            "words": words(full),
            "chars": len(full.strip()),
            "lines": len([p for p in tf.paragraphs if p.text.strip()]),
        })


# --------------------------------------------------------------------------
# main extraction
# --------------------------------------------------------------------------
def extract(path: Path, verbose=False) -> dict:
    prs = Presentation(str(path))
    slide_w = emu_to_in(prs.slide_width)
    slide_h = emu_to_in(prs.slide_height)

    # --- embedded fonts. Decisive: if present, you MUST build on the template
    #     package or the output silently reflows in someone else's fallback.
    embedded = []
    with zipfile.ZipFile(path) as z:
        has_fntdata = any("fonts/" in n and n.endswith(".fntdata")
                          for n in z.namelist())
        try:
            pres_xml = z.read("ppt/presentation.xml").decode("utf8", "ignore")
            embedded = re.findall(r'<p:font typeface="([^"]+)"', pres_xml)
        except KeyError:
            pass

    slides, all_text = [], []
    for idx, slide in enumerate(prs.slides, 1):
        t, pics, rects = [], [], []
        walk(slide.shapes, t, pics, rects, slide_w, slide_h)
        sizes = [e["font_size"] for e in t if e["font_size"]]
        for e in t:
            e["role"] = classify(e, sizes, slide_h)
        slides.append({"index": idx, "layout": slide.slide_layout.name,
                       "text": t, "pictures": pics, "bands": rects})
        all_text.extend(t)

    n_chrome = mark_chrome(slides, len(slides))
    content = [e for e in all_text if e["role"] != "chrome"]

    # --- palette, ranked by how much of the deck each colour actually carries
    palette = Counter()
    for e in all_text:
        if e["colour"]:
            palette[e["colour"]] += 1
    for s in slides:
        for b in s["bands"]:
            if b["fill"]:
                palette[b["fill"]] += 3  # a filled band is heavier than a word

    with zipfile.ZipFile(path) as z:
        xml_blob = "".join(
            z.read(n).decode("utf8", "ignore")
            for n in z.namelist()
            if n.startswith("ppt/slides/slide") and n.endswith(".xml"))
    for c in re.findall(r'srgbClr val="([0-9A-Fa-f]{6})"', xml_blob):
        palette[c.upper()] += 1

    ranked = [{"hex": c, "weight": n} for c, n in palette.most_common(10)]

    # --- typography: which face is used for the big type vs the prose
    by_face_size = defaultdict(list)
    by_face_words = Counter()
    for e in content:
        if e["typeface"] and e["font_size"]:
            by_face_size[e["typeface"]].append(e["font_size"])
            by_face_words[e["typeface"]] += e["words"]
    faces = []
    for face, sz in sorted(by_face_size.items(), key=lambda kv: -len(kv[1])):
        faces.append({"typeface": face, "uses": len(sz),
                      "words_set": by_face_words[face],
                      "median_pt": round(statistics.median(sz), 1),
                      "max_pt": max(sz), "min_pt": min(sz)})
    header_face = max(faces, key=lambda f: f["max_pt"])["typeface"] if faces else None
    # The body face is the one that actually carries the prose, so rank by
    # words set rather than by number of blocks.
    body_candidates = [f for f in faces if f["typeface"] != header_face]
    body_face = (max(body_candidates, key=lambda f: f["words_set"])["typeface"]
                 if body_candidates else header_face)

    # --- THE WORD BUDGET. The whole point of this extractor.
    budget = {}
    by_role = defaultdict(list)
    for e in content:
        by_role[e["role"]].append(e)
    for role, entries in by_role.items():
        w = sorted(x["words"] for x in entries)
        c = sorted(x["chars"] for x in entries)
        sz = [x["font_size"] for x in entries if x["font_size"]]
        med = statistics.median(w)

        def pct(series, p):
            if not series:
                return 0
            k = max(0, min(len(series) - 1, int(round(p * (len(series) - 1)))))
            return series[k]

        # Word counts in a role are often bimodal: a handful of stub blocks
        # sitting alongside the real prose. Targeting the raw median would tell
        # the writer to put three words where the designer drew room for
        # thirty-four. Where the spread is wide, take the median of the upper
        # cluster as the target instead.
        upper = [x for x in w if x >= med] or w
        target = int(statistics.median(upper))
        bimodal = bool(w) and w[-1] >= max(4 * med, med + 6)

        budget[role] = {
            "samples": len(w),
            "words_min": w[0],
            "words_p25": pct(w, 0.25),
            "words_median": int(med),
            "words_p75": pct(w, 0.75),
            "words_max": w[-1],
            "target_words": target if bimodal else int(med),
            "ceiling_words": int((target if bimodal else med) * 1.2) + 1,
            "bimodal": bimodal,
            "chars_median": int(statistics.median(c)),
            "chars_max": c[-1],
            "font_pt_median": round(statistics.median(sz), 1) if sz else None,
            "font_pt_range": [min(sz), max(sz)] if sz else None,
        }

    # --- geometry: the margin the designer actually used
    margin = infer_margin(content, slide_w)

    left_edges = Counter(round(e["left"], 2) for e in content)
    columns = [x for x, n in left_edges.most_common(8) if n >= 2]

    # --- motifs worth carrying over
    motifs = []
    dark_slides = sum(
        1 for s in slides
        if any(b["fill"] in ("000000", "0D0D0D", "111111")
               and b["width"] >= slide_w * 0.9 and b["height"] >= slide_h * 0.9
               for b in s["bands"]))
    if dark_slides:
        motifs.append({"name": "dark_slides", "count": dark_slides,
                       "note": "Template alternates dark and light slides. "
                               "Use dark for opening and closing."})
    band_count = sum(1 for s in slides for b in s["bands"] if b["is_band"])
    if band_count:
        motifs.append({"name": "filled_bands", "count": band_count,
                       "note": "Solid rectangles used as headers, captions "
                               "and callouts. A signature element, reuse it."})
    caps = sum(1 for e in content
               if e["text"].strip() and CAPS_RE.match(e["text"].strip())
               and any(ch.isalpha() for ch in e["text"]))
    if caps >= 3:
        motifs.append({"name": "uppercase_labels", "count": caps,
                       "note": "Small uppercase labels used as eyebrows and "
                               "column headers."})
    if any(p["covers_slide"] for s in slides for p in s["pictures"]):
        motifs.append({"name": "full_bleed_image", "count": 1,
                       "note": "At least one full-bleed image slide."})
    if n_chrome:
        chrome_txt = sorted({e["text"].strip() for s in slides
                             for e in s["text"] if e["role"] == "chrome"})
        motifs.append({"name": "persistent_chrome", "count": n_chrome,
                       "items": chrome_txt[:8],
                       "note": "Furniture repeating across slides. Replace "
                               "with your own nav or page numbers, keep the "
                               "position and weight."})

    # --- how the template actually WRITES. Form only: capitalisation,
    #     terminal punctuation, sentence shape, block length. The register
    #     (rhythm, person, vocabulary) is blended in later from the writer's
    #     own prose by voicebrief.py, because register belongs to a human and
    #     not to a design system.
    voice_spec = voice_profile(content)
    voice_rules = derive_rules(voice_spec, None)

    # --- the graphical language: geometry, corners, strokes, rules, image
    #     treatment, charts, tables, depth. Motifs are derived from these
    #     measurements rather than guessed at.
    gfx, gfx_motifs = extract_graphics(prs, slide_w, slide_h)
    motifs.extend(gfx_motifs)

    title_sizes = [e["font_size"] for e in content
                   if e["role"] == "title" and e["font_size"]]
    body_sizes = [e["font_size"] for e in content
                  if e["role"] == "body" and e["font_size"]]

    spec = {
        "source": path.name,
        "canvas": {"width_in": slide_w, "height_in": slide_h,
                   "aspect": round(slide_w / slide_h, 3)},
        "fonts": {
            "embedded_in_package": bool(embedded and has_fntdata),
            "embedded_faces": embedded,
            "header_face": header_face,
            "body_face": body_face,
            "all_faces": faces,
            "MUST_BUILD_ON_TEMPLATE": bool(embedded and has_fntdata),
        },
        "palette": ranked,
        "geometry": {
            "margin_in": margin,
            "column_left_edges_in": sorted(columns)[:6],
            "slide_count": len(slides),
        },
        "type_scale": {
            "title_pt": [min(title_sizes), max(title_sizes)] if title_sizes else None,
            "body_pt": [min(body_sizes), max(body_sizes)] if body_sizes else None,
        },
        "word_budget": budget,
        "voice": voice_spec,
        "voice_rules": voice_rules,
        "graphics": gfx,
        "motifs": motifs,
        "density": {
            "words_per_slide_median": int(statistics.median(
                [sum(e["words"] for e in s["text"] if e["role"] != "chrome")
                 for s in slides])),
            "words_per_slide_max": max(
                sum(e["words"] for e in s["text"] if e["role"] != "chrome")
                for s in slides),
            "text_blocks_per_slide_median": int(statistics.median(
                [len([e for e in s["text"] if e["role"] != "chrome"])
                 for s in slides])),
            "chrome_blocks_excluded": n_chrome,
        },
        "slides": slides if verbose else [
            {"index": s["index"],
             "roles": Counter(e["role"] for e in s["text"]),
             "words": sum(e["words"] for e in s["text"] if e["role"] != "chrome"),
             "pictures": len(s["pictures"]),
             "bands": len(s["bands"])}
            for s in slides
        ],
    }
    return spec


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("template")
    ap.add_argument("-o", "--out", default="designspec.json")
    ap.add_argument("--verbose", action="store_true",
                    help="include every text block, not just per-slide summary")
    args = ap.parse_args()

    spec = extract(Path(args.template), verbose=args.verbose)
    Path(args.out).write_text(json.dumps(spec, indent=2, default=str),
                              encoding="utf8")

    f, d, g = spec["fonts"], spec["density"], spec["geometry"]
    print(f"canvas      {spec['canvas']['width_in']} x {spec['canvas']['height_in']} in")
    print(f"header face {f['header_face']}")
    print(f"body face   {f['body_face']}")
    print(f"embedded    {f['embedded_in_package']}  -> "
          f"{'MUST build on template package' if f['MUST_BUILD_ON_TEMPLATE'] else 'safe to build from scratch'}")
    print(f"palette     {', '.join('#' + c['hex'] for c in spec['palette'][:5])}")
    print(f"margin      {g['margin_in']} in")
    print(f"density     {d['words_per_slide_median']} words/slide median, "
          f"{d['words_per_slide_max']} max")
    print("\nWORD BUDGET (the part that matters)")
    for role, b in sorted(spec["word_budget"].items(),
                          key=lambda kv: -(kv[1]["font_pt_median"] or 0)):
        flag = " [bimodal]" if b["bimodal"] else ""
        print(f"  {role:<9} target {b['target_words']:>3} words  "
              f"ceiling {b['ceiling_words']:>3}  "
              f"(n={b['samples']}, {b['font_pt_median']}pt, "
              f"range {b['words_min']}-{b['words_max']}){flag}")
    v = spec["voice"]["by_role"]
    vr = spec["voice_rules"]
    print("\nVOICE (how the template actually writes)")
    for role in ("title", "subhead", "body", "label", "caption"):
        p = v.get(role)
        if not p:
            continue
        print(f"  {role:<9} {p['capitalisation']['dominant']:<9} "
              f"{p['terminal_punctuation']['dominant']:<11} "
              f"fragments {p['shape']['fragment_rate']:.0%}  "
              f"{p['rhythm']['words_per_block_median']}w median")
    for ex in (v.get("title", {}).get("exemplars") or [])[:3]:
        print(f"    title e.g. {ex!r}")
    bs = vr["template_big_statement_rate"]
    print(f"  stacked-fragment declaratives {bs:.0%} -> "
          f"{'permitted at that rate' if vr['big_statement_allowed'] else 'FORBIDDEN in the output'}")
    if vr["banned_punctuation"]:
        print(f"  never use   {', '.join(vr['banned_punctuation'])}")

    g = spec["graphics"]
    print("\nGRAPHICS")
    print(f"  corners     {g['corners']['style']}"
          + (f" at {g['corners']['radius_pct']}% radius" if g['corners']['radius_pct'] else ""))
    print(f"  stroke      {g['stroke']['used_rate']:.0%} of shapes"
          + (f", {g['stroke']['dominant_width_pt']}pt" if g['stroke']['dominant_width_pt'] else ""))
    print(f"  rules       {g['rules']['count']}"
          + (f" at {g['rules']['weight_pt']}pt, {g['rules']['orientation']}"
             if g['rules']['count'] else ""))
    print(f"  images      {g['images']['count']}"
          + (f", {g['images']['dominant_aspect']}, "
             f"{', '.join(g['images']['treatments']) or 'untreated'}"
             if g['images']['count'] else ""))
    print(f"  depth       shadows on {g['effects']['shadow_rate']:.0%} of shapes"
          f"{', gradients present' if g['fills']['gradient_used'] else ', flat fills'}")
    if g["charts"]["count"] or g["tables"]["count"]:
        print(f"  native      {g['charts']['count']} chart(s), "
              f"{g['tables']['count']} table(s)")

    print(f"\nwrote {args.out}")


if __name__ == "__main__":
    main()
