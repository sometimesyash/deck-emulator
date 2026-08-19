"""Recover the graphical language of a template, not just its text.

The original extractor saw two things: picture bounding boxes, and empty
rectangles with a solid fill. Everything else a designer decides - whether
corners are square or rounded and by how much, whether anything carries an
outline and at what weight, whether images are cropped square or run full
bleed, whether text sits on a scrim, whether the deck uses shadows at all -
was invisible. So an emulated deck inherited the palette and the type and then
drew its own graphics in whatever style the builder happened to reach for.

This module reads the DrawingML directly, because most of it is not exposed by
python-pptx's object model.

The output is deliberately prescriptive: deckkit binds its primitives to these
numbers so a builder cannot silently invent a corner radius or a stroke weight
the template never used.
"""
from __future__ import annotations

import re
import statistics
from collections import Counter

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"

EMU_PER_INCH = 914400
EMU_PER_PT = 12700

CHART_URI = "http://schemas.openxmlformats.org/drawingml/2006/chart"
TABLE_URI = "http://schemas.openxmlformats.org/drawingml/2006/table"
DIAGRAM_URI = "http://schemas.openxmlformats.org/drawingml/2006/diagram"

# Ratios worth naming when reporting how images are cropped.
NAMED_ASPECTS = {
    "1:1": 1.0, "4:3": 4 / 3, "3:2": 1.5, "16:9": 16 / 9, "21:9": 21 / 9,
    "3:4": 0.75, "2:3": 0.667, "9:16": 0.5625,
}


def _in(v) -> float:
    return round(float(v) / EMU_PER_INCH, 4) if v is not None else 0.0


def _own(el, *suffixes):
    """Direct child by tag suffix. Avoids .// which leaks into group children."""
    for child in el:
        for s in suffixes:
            if child.tag.endswith("}" + s):
                return child
    return None


def _srgb(el) -> str | None:
    if el is None:
        return None
    c = el.find(f".//{A}srgbClr")
    return c.get("val").upper() if c is not None and c.get("val") else None


def _alpha(el) -> float | None:
    """Fill transparency as a 0-1 opacity, or None when fully opaque."""
    if el is None:
        return None
    a = el.find(f".//{A}alpha")
    if a is not None and a.get("val"):
        return round(int(a.get("val")) / 100000.0, 3)
    return None


def _name_aspect(r: float) -> str:
    best, err = None, 1e9
    for name, v in NAMED_ASPECTS.items():
        e = abs(r - v) / v
        if e < err:
            best, err = name, e
    return best if err <= 0.06 else f"{r:.2f}:1"


# --------------------------------------------------------------------------
# per-shape readers
# --------------------------------------------------------------------------
def read_geometry(sp_pr) -> dict:
    """Preset shape name plus adjustment values.

    The adj on a roundRect is the corner radius as 1/100000 of half the
    shorter side. That single number is most of what makes a deck look soft or
    hard, and copying it is the difference between emulating a design and
    approximating it.
    """
    if sp_pr is None:
        return {"prst": None, "adj": []}
    g = _own(sp_pr, "prstGeom")
    if g is not None:
        adj = []
        av = _own(g, "avLst")
        if av is not None:
            for gd in av:
                m = re.search(r"val\s+(-?\d+)", gd.get("fmla", "") or "")
                if m:
                    adj.append(int(m.group(1)))
        return {"prst": g.get("prst"), "adj": adj}
    if _own(sp_pr, "custGeom") is not None:
        return {"prst": "custom", "adj": []}
    return {"prst": None, "adj": []}


def read_line(sp_pr) -> dict | None:
    """Outline: weight in points, dash pattern, colour. None means no stroke."""
    if sp_pr is None:
        return None
    ln = _own(sp_pr, "ln")
    if ln is None:
        return None
    if _own(ln, "noFill") is not None:
        return None
    w = ln.get("w")
    dash = _own(ln, "prstDash")
    fill = _own(ln, "solidFill")
    if w is None and fill is None and dash is None:
        return None
    return {
        "width_pt": round(int(w) / EMU_PER_PT, 2) if w else None,
        "dash": dash.get("val") if dash is not None else "solid",
        "colour": _srgb(fill),
        "cap": ln.get("cap"),
    }


def read_fill(sp_pr) -> dict:
    if sp_pr is None:
        return {"type": None}
    for tag, kind in (("solidFill", "solid"), ("gradFill", "gradient"),
                      ("blipFill", "image"), ("pattFill", "pattern"),
                      ("noFill", "none")):
        el = _own(sp_pr, tag)
        if el is not None:
            out = {"type": kind}
            if kind == "solid":
                out["colour"] = _srgb(el)
                out["opacity"] = _alpha(el)
            elif kind == "gradient":
                out["stops"] = [_srgb(s) for s in el.findall(f".//{A}gs")]
            return out
    return {"type": None}


def read_effects(sp_pr) -> list[str]:
    if sp_pr is None:
        return []
    fx = _own(sp_pr, "effectLst")
    if fx is None:
        return []
    return [c.tag.split("}")[-1] for c in fx]


def read_picture(el) -> dict:
    """Crop, recolour and rounding applied to an image.

    Image treatment is the most-copied and least-noticed part of a design
    system. A template that crops every photo to a square and rounds it by
    four percent looks nothing like one that runs them full bleed, even with
    an identical palette.
    """
    out = {"crop": None, "recolour": None, "rounded": False, "radius_pct": None}
    bf = _own(el, "blipFill")
    if bf is not None:
        src = _own(bf, "srcRect")
        if src is not None and src.attrib:
            out["crop"] = {k: round(int(v) / 1000.0, 2)
                           for k, v in src.attrib.items()}
        blip = _own(bf, "blip")
        if blip is not None:
            for child in blip:
                t = child.tag.split("}")[-1]
                if t in ("duotone", "grayscl", "clrChange", "lum", "alphaModFix"):
                    out["recolour"] = t
                    break
    sp_pr = _own(el, "spPr")
    geom = read_geometry(sp_pr)
    if geom["prst"] in ("roundRect", "ellipse", "round2SameRect"):
        out["rounded"] = True
        out["radius_pct"] = round(geom["adj"][0] / 1000.0, 2) if geom["adj"] else 16.67
    out["geometry"] = geom["prst"]
    out["line"] = read_line(sp_pr)
    return out


def read_graphic_frame(el) -> dict:
    gd = el.find(f".//{A}graphicData")
    uri = gd.get("uri") if gd is not None else ""
    if uri == CHART_URI:
        return {"kind": "chart"}
    if uri == TABLE_URI:
        tbl = el.find(f".//{A}tbl")
        rows = len(tbl.findall(f"{A}tr")) if tbl is not None else 0
        cols = len(tbl.findall(f"{A}tblGrid/{A}gridCol")) if tbl is not None else 0
        return {"kind": "table", "rows": rows, "cols": cols}
    if uri == DIAGRAM_URI:
        return {"kind": "diagram"}
    return {"kind": "other"}


# --------------------------------------------------------------------------
# traversal
# --------------------------------------------------------------------------
def collect(shapes, out, slide_w, slide_h):
    for shape in shapes:
        el = shape._element
        tag = el.tag.split("}")[-1]

        if tag == "grpSp" and hasattr(shape, "shapes"):
            try:
                collect(shape.shapes, out, slide_w, slide_h)
                continue
            except Exception:
                pass

        box = {
            "left": _in(shape.left), "top": _in(shape.top),
            "width": _in(shape.width), "height": _in(shape.height),
        }
        box["right"] = round(box["left"] + box["width"], 4)
        box["bottom"] = round(box["top"] + box["height"], 4)
        has_text = bool(getattr(shape, "has_text_frame", False)
                        and (shape.text_frame.text or "").strip())

        if tag == "pic":
            rec = read_picture(el)
            rec.update(box)
            rec["aspect"] = round(box["width"] / box["height"], 3) if box["height"] else None
            rec["full_bleed"] = (box["width"] >= slide_w * 0.92
                                 and box["height"] >= slide_h * 0.92)
            rec["edge_bleed"] = (box["left"] <= 0.02 or box["top"] <= 0.02
                                 or box["right"] >= slide_w - 0.02
                                 or box["bottom"] >= slide_h - 0.02)
            out["images"].append(rec)
            continue

        if tag == "graphicFrame":
            rec = read_graphic_frame(el)
            rec.update(box)
            out["frames"].append(rec)
            continue

        if tag == "cxnSp":
            sp_pr = _own(el, "spPr")
            ln = _own(sp_pr, "ln") if sp_pr is not None else None
            rec = {"line": read_line(sp_pr)}
            if ln is not None:
                for endtag in ("headEnd", "tailEnd"):
                    e = _own(ln, endtag)
                    if e is not None and e.get("type") not in (None, "none"):
                        rec[endtag] = e.get("type")
            rec.update(box)
            out["connectors"].append(rec)
            continue

        if tag != "sp":
            continue

        sp_pr = _own(el, "spPr")
        rec = {
            "geometry": read_geometry(sp_pr),
            "line": read_line(sp_pr),
            "fill": read_fill(sp_pr),
            "effects": read_effects(sp_pr),
            "has_text": has_text,
        }
        rec.update(box)
        out["shapes"].append(rec)


# --------------------------------------------------------------------------
# aggregation
# --------------------------------------------------------------------------
def summarise(raw: dict, slide_w: float, slide_h: float, n_slides: int) -> dict:
    shapes, images = raw["shapes"], raw["images"]
    frames, connectors = raw["frames"], raw["connectors"]

    # Background rectangles are not part of the shape vocabulary; every deck
    # has them and counting them buries the real signal.
    drawn = [s for s in shapes
             if not (s["width"] >= slide_w * 0.98 and s["height"] >= slide_h * 0.98)]

    vocab = Counter(s["geometry"]["prst"] for s in drawn if s["geometry"]["prst"])

    radii = [s["geometry"]["adj"][0] / 1000.0 for s in drawn
             if s["geometry"]["prst"] in ("roundRect", "round1Rect", "round2SameRect")
             and s["geometry"]["adj"]]
    n_round = sum(1 for s in drawn if s["geometry"]["prst"] and "ound" in s["geometry"]["prst"])
    n_square = sum(1 for s in drawn if s["geometry"]["prst"] == "rect")
    corner_style = "rounded" if n_round > n_square else "square"

    stroked = [s for s in drawn if s["line"]]
    weights = Counter(round(s["line"]["width_pt"], 2) for s in stroked
                      if s["line"] and s["line"]["width_pt"])
    dashes = Counter(s["line"]["dash"] for s in stroked if s["line"])
    line_colours = Counter(s["line"]["colour"] for s in stroked
                           if s["line"] and s["line"]["colour"])

    # A rule divides. It has to be genuinely thin AND genuinely long: a
    # hairline drawn across a slide to separate one region from another.
    #
    # The earlier threshold accepted anything spanning 15% of the slide, which
    # swept up decorative accent bars. On a real template that produced
    # "38 rules at 3.6pt" from bars 1.7in long and 0.05in thick, and the
    # builder then hung one under every heading. A thin accent rule under a
    # heading is the loudest machine-made tell there is, so mis-detecting one
    # actively causes the defect the skill is meant to prevent.
    def _is_rule(s):
        thin_h = s["height"] <= 0.06
        thin_w = s["width"] <= 0.06
        if s["geometry"]["prst"] in ("line", "straightConnector1"):
            return True
        if thin_h and s["width"] >= slide_w * 0.45:
            return True
        if thin_w and s["height"] >= slide_h * 0.45:
            return True
        return False

    def _is_accent_bar(s):
        """Short thin bar: decoration, not division.

        Worth counting separately so a template that uses them keeps them,
        without licensing d.rule() to draw dividers that were never there.
        """
        if _is_rule(s):
            return False
        thin_h = s["height"] <= 0.12 and s["width"] >= s["height"] * 3
        thin_w = s["width"] <= 0.12 and s["height"] >= s["width"] * 3
        return bool(thin_h or thin_w)

    rules = [s for s in drawn if _is_rule(s)]
    accent_bars = [s for s in drawn if _is_accent_bar(s)]

    # Border art repeats in the same place on every slide. It is furniture,
    # not a dividing rule, so it must not set the rule weight either.
    bar_positions = Counter((round(s["left"], 1), round(s["top"], 1),
                             round(s["width"], 1)) for s in accent_bars)
    repeated = {k for k, n in bar_positions.items() if n >= max(2, n_slides * 0.4)}
    border_art = [s for s in accent_bars
                  if (round(s["left"], 1), round(s["top"], 1),
                      round(s["width"], 1)) in repeated]

    rule_weights = [r["line"]["width_pt"] for r in rules
                    if r["line"] and r["line"]["width_pt"]]
    rule_heights = [min(r["height"], r["width"]) for r in rules
                    if min(r["height"], r["width"]) <= 0.06]

    fills = Counter(s["fill"]["type"] for s in drawn if s["fill"]["type"])
    opacities = [s["fill"]["opacity"] for s in drawn
                 if s["fill"].get("opacity") is not None]
    effects = Counter(e for s in drawn for e in s["effects"])

    aspects = [i["aspect"] for i in images if i["aspect"]]
    treatments = Counter()
    for i in images:
        if i["rounded"]:
            treatments["rounded"] += 1
        if i["crop"]:
            treatments["cropped"] += 1
        if i["recolour"]:
            treatments[i["recolour"]] += 1
        if i["line"]:
            treatments["bordered"] += 1
        if not any((i["rounded"], i["crop"], i["recolour"], i["line"])):
            treatments["untreated"] += 1

    placement = Counter()
    for i in images:
        if i["full_bleed"]:
            placement["full_bleed"] += 1
        elif i["edge_bleed"]:
            placement["edge_bleed"] += 1
        elif i["width"] >= slide_w * 0.45:
            placement["half_or_wider"] += 1
        else:
            placement["column"] += 1

    # Text sitting on top of an image is a compositional decision, and whether
    # it is protected by a scrim is the part that gets forgotten.
    over, scrim = 0, 0
    for i in images:
        for s in shapes:
            if not s["has_text"]:
                continue
            if (s["left"] < i["right"] and s["right"] > i["left"]
                    and s["top"] < i["bottom"] and s["bottom"] > i["top"]):
                over += 1
                break
        for s in drawn:
            if s["has_text"] or s["fill"]["type"] != "solid":
                continue
            op = s["fill"].get("opacity")
            if op is not None and op < 0.95 and (
                    s["left"] < i["right"] and s["right"] > i["left"]
                    and s["top"] < i["bottom"] and s["bottom"] > i["top"]):
                scrim += 1
                break

    chart_frames = [f for f in frames if f["kind"] == "chart"]
    table_frames = [f for f in frames if f["kind"] == "table"]

    dom_weight = weights.most_common(1)[0][0] if weights else None
    if dom_weight is None and rule_heights:
        dom_weight = round(statistics.median(rule_heights) * 72, 2)

    # --- VISUAL RICHNESS. The measure that was missing.
    #
    # The word budget gave the builder a wall (too many words) and no floor.
    # Optimising against it alone produces slides that are technically
    # compliant and visually empty. So count what actually carries a slide:
    # imagery, charts, tables, filled bands, decorative art, diagram parts.
    bands = [s for s in drawn
             if s["fill"]["type"] in ("solid", "gradient")
             and not s["has_text"]
             and s["width"] * s["height"] >= (slide_w * slide_h) * 0.02
             and not _is_rule(s) and not _is_accent_bar(s)]
    elements = (len(images) + len(frames) + len(bands) + len(accent_bars)
                + len(connectors) + len(rules))
    slides_with_image = len({round(i["top"], 1) for i in images}) if images else 0

    return {
        "shape_vocabulary": dict(vocab.most_common(12)),
        "corners": {
            "style": corner_style,
            "radius_pct": round(statistics.median(radii), 2) if radii else 0.0,
            "rounded_shapes": n_round,
            "square_shapes": n_square,
        },
        "richness": {
            "visual_elements": elements,
            "per_slide": round(elements / n_slides, 2) if n_slides else 0.0,
            "images_per_slide": round(len(images) / n_slides, 2) if n_slides else 0.0,
            "bands_per_slide": round(len(bands) / n_slides, 2) if n_slides else 0.0,
            "decorative_per_slide": round(len(accent_bars) / n_slides, 2) if n_slides else 0.0,
            "border_art": len(border_art),
        },
        "stroke": {
            "used_rate": round(len(stroked) / len(drawn), 3) if drawn else 0.0,
            "dominant_width_pt": dom_weight,
            "widths_pt": dict(weights.most_common(6)),
            "dashes": dict(dashes),
            "colours": [c for c, _ in line_colours.most_common(4)],
        },
        "rules": {
            "count": len(rules),
            "per_slide": round(len(rules) / n_slides, 2) if n_slides else 0.0,
            "weight_pt": round(statistics.median(rule_weights), 2) if rule_weights
            else (round(statistics.median(rule_heights) * 72, 2) if rule_heights else None),
            "median_length_frac": round(
                statistics.median([r["width"] / slide_w for r in rules]), 2) if rules else None,
            "orientation": "horizontal" if sum(
                1 for r in rules if r["width"] >= r["height"]) >= len(rules) / 2 else "vertical",
            "accent_bars": len(accent_bars),
            "border_art": len(border_art),
        },
        "fills": {
            "mix": dict(fills),
            "gradient_used": fills.get("gradient", 0) > 0,
            "transparency_used": bool(opacities),
            "opacities": sorted(set(opacities))[:6],
        },
        "effects": {
            "mix": dict(effects),
            "shadow_rate": round(
                sum(v for k, v in effects.items() if "Shdw" in k) / len(drawn), 3)
            if drawn else 0.0,
        },
        "images": {
            "count": len(images),
            "per_slide": round(len(images) / n_slides, 2) if n_slides else 0.0,
            "aspects": [_name_aspect(a) for a in aspects][:12],
            "dominant_aspect": _name_aspect(
                statistics.median(aspects)) if aspects else None,
            "treatments": dict(treatments),
            "placement": dict(placement),
            "text_over_image": over,
            "scrim_used": scrim > 0,
            "left_edges_in": sorted({round(i["left"], 2) for i in images})[:8],
            "widths_in": sorted({round(i["width"], 2) for i in images})[:8],
        },
        "charts": {"count": len(chart_frames)},
        "tables": {
            "count": len(table_frames),
            "shapes": [[f.get("rows"), f.get("cols")] for f in table_frames][:6],
        },
        "diagrams": {"count": sum(1 for f in frames if f["kind"] == "diagram")},
        "connectors": {
            "count": len(connectors),
            "arrowheads": dict(Counter(
                v for c in connectors for k, v in c.items()
                if k in ("headEnd", "tailEnd"))),
        },
    }


def derive_motifs(g: dict) -> list[dict]:
    """Turn measurements into instructions a builder can act on.

    The previous version hardcoded five motif checks. These are read off the
    numbers instead, so a template with a graphical habit nobody anticipated
    still gets it carried across.
    """
    out = []
    c = g["corners"]
    if c["style"] == "rounded" and c["radius_pct"]:
        out.append({"name": "rounded_corners", "count": c["rounded_shapes"],
                    "note": f"Shapes are rounded at {c['radius_pct']}% radius. "
                            f"Use d.shape(); it applies this automatically. "
                            f"Square corners will read as a different deck."})
    elif c["square_shapes"] >= 3 and c["rounded_shapes"] == 0:
        out.append({"name": "square_corners", "count": c["square_shapes"],
                    "note": "Every shape is hard-cornered. Do not introduce "
                            "rounded rectangles or pills anywhere."})

    s = g["stroke"]
    if s["used_rate"] <= 0.08:
        out.append({"name": "no_outlines", "count": 0,
                    "note": "The template draws almost nothing with an "
                            "outline. Separate elements with fill and "
                            "whitespace, not borders."})
    elif s["dominant_width_pt"]:
        out.append({"name": "hairline_strokes", "count": len(s["widths_pt"]),
                    "note": f"Outlines run at {s['dominant_width_pt']}pt"
                            + (f", dashes: {', '.join(s['dashes'])}"
                               if len(s["dashes"]) > 1 else "")
                            + ". Use d.line() rather than a literal weight."})

    r = g["rules"]
    if r["count"] >= 3:
        out.append({"name": "hairline_rules", "count": r["count"],
                    "note": f"{r['orientation'].capitalize()} rules at "
                            f"{r['weight_pt']}pt spanning about "
                            f"{r['median_length_frac']} of the slide, roughly "
                            f"{r['per_slide']} per slide. Reuse via d.rule()."})
    elif r["count"] == 0:
        out.append({"name": "no_rules", "count": 0,
                    "note": "The template draws NO dividing rules. Do not add "
                            "one, and never put a thin accent line under a "
                            "heading: it is the clearest single tell of a "
                            "machine-made slide."})
    if r.get("border_art"):
        out.append({"name": "border_art", "count": r["border_art"],
                    "note": f"{r['border_art']} decorative bars repeat in the "
                            f"same position across slides. This is framing "
                            f"furniture, part of the deck's identity. "
                            f"Reproduce it on every slide, but do NOT treat it "
                            f"as licence to rule under headings."})
    elif r.get("accent_bars", 0) >= 3:
        out.append({"name": "accent_bars", "count": r["accent_bars"],
                    "note": f"{r['accent_bars']} short decorative bars used as "
                            f"accents rather than dividers. Keep them short "
                            f"and deliberate."})

    rich = g.get("richness") or {}
    if rich.get("per_slide", 0) >= 3:
        out.append({"name": "visually_dense", "count": rich["visual_elements"],
                    "note": f"The template carries about "
                            f"{rich['per_slide']} visual elements per slide "
                            f"({rich.get('images_per_slide', 0)} images, "
                            f"{rich.get('bands_per_slide', 0)} filled bands). "
                            f"This is a RICH design. A sparse emulation of it "
                            f"is not restraint, it is a different and worse "
                            f"deck. Every slide needs real visual content."})

    im = g["images"]
    if im["count"]:
        treat = ", ".join(f"{k} x{v}" for k, v in im["treatments"].items())
        out.append({"name": "image_treatment", "count": im["count"],
                    "note": f"Images run at {im['dominant_aspect']} "
                            f"({treat}). Placement: "
                            f"{', '.join(f'{k} x{v}' for k, v in im['placement'].items())}. "
                            f"d.image() applies this."})
        if im["text_over_image"]:
            out.append({"name": "text_on_image", "count": im["text_over_image"],
                        "note": "Text is set over imagery"
                                + (" on a translucent scrim. Reproduce the "
                                   "scrim or the text will not hold."
                                   if im["scrim_used"] else
                                   " with no scrim, so the images chosen must "
                                   "be quiet enough to carry it.")})

    if g["effects"]["shadow_rate"] >= 0.15:
        out.append({"name": "shadows", "count": 0,
                    "note": f"Shadows appear on {g['effects']['shadow_rate']:.0%} "
                            f"of shapes. Match it."})
    elif g["effects"]["shadow_rate"] == 0:
        out.append({"name": "flat", "count": 0,
                    "note": "No shadows, glows or soft edges anywhere. The "
                            "design is flat. Adding depth breaks it."})

    if g["fills"]["gradient_used"]:
        out.append({"name": "gradients", "count": g["fills"]["mix"].get("gradient", 0),
                    "note": "Gradient fills are part of the language here."})
    if g["charts"]["count"]:
        out.append({"name": "native_charts", "count": g["charts"]["count"],
                    "note": "Template uses native PowerPoint charts. Match "
                            "their styling with d.chart_style()."})
    if g["tables"]["count"]:
        out.append({"name": "tables", "count": g["tables"]["count"],
                    "note": f"Tables at {g['tables']['shapes']} (rows, cols)."})
    if g["connectors"]["count"] >= 2:
        out.append({"name": "connectors", "count": g["connectors"]["count"],
                    "note": f"Connectors used for diagrams. Arrowheads: "
                            f"{g['connectors']['arrowheads'] or 'none'}."})
    return out


def extract_graphics(prs, slide_w: float, slide_h: float) -> tuple[dict, list[dict]]:
    raw = {"shapes": [], "images": [], "frames": [], "connectors": []}
    n = 0
    for slide in prs.slides:
        n += 1
        try:
            collect(slide.shapes, raw, slide_w, slide_h)
        except Exception:
            continue
    g = summarise(raw, slide_w, slide_h, max(n, 1))
    return g, derive_motifs(g)
