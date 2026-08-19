"""Accessibility checks: contrast, type size, and reading order.

Two reasons this is a script rather than a note in the QA brief.

It is arithmetic. WCAG contrast is a defined ratio between two relative
luminances, so "is this legible" has an answer rather than an opinion, and a
QA agent looking at a render will miss navy-on-navy that a formula catches
every time.

And the failure is invisible to the author. A builder writing
d.txt(..., color=NAVY) onto a slide whose background it did not check has no
signal that anything is wrong: the code reads fine, the render looks dark, and
nobody notices until it is on a projector in a bright room.

Thresholds are WCAG 2.1 AA, adjusted for the fact that presentation type is
large and viewed at distance:

    normal text  under 18pt regular / 14pt bold   4.5:1
    large text   18pt+ regular, 14pt+ bold        3.0:1

Size floors are practical rather than standardised. There is no WCAG minimum
point size, but text under about 10pt is unreadable past the third row of a
room, and under 7pt it is decorative.
"""
from __future__ import annotations

import re

AA_NORMAL = 4.5
AA_LARGE = 3.0
LARGE_PT = 18.0
LARGE_PT_BOLD = 14.0

# Read from the back of a room, not from a laptop.
MIN_BODY_PT = 10.0
MIN_ANY_PT = 7.0


def _srgb_to_lin(c: float) -> float:
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex6: str) -> float:
    """WCAG relative luminance of an RRGGBB string."""
    h = str(hex6).lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return 0.0
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return (0.2126 * _srgb_to_lin(r) + 0.7152 * _srgb_to_lin(g)
            + 0.0722 * _srgb_to_lin(b))


def contrast(fg: str, bg: str) -> float:
    """WCAG contrast ratio, 1.0 (identical) to 21.0 (black on white)."""
    a, b = luminance(fg), luminance(bg)
    hi, lo = max(a, b), min(a, b)
    return round((hi + 0.05) / (lo + 0.05), 2)


def required(size_pt: float | None, bold: bool) -> float:
    size_pt = size_pt or 12.0
    large = size_pt >= LARGE_PT or (bold and size_pt >= LARGE_PT_BOLD)
    return AA_LARGE if large else AA_NORMAL


def _overlaps(a: dict, b: dict) -> bool:
    return not (a["right"] <= b["left"] or a["left"] >= b["right"]
                or a["bottom"] <= b["top"] or a["top"] >= b["bottom"])


def _area(s: dict) -> float:
    return max(0.0, s["right"] - s["left"]) * max(0.0, s["bottom"] - s["top"])


def backdrop(block: dict, slide: dict, page_bg: str) -> str:
    """What colour actually sits behind a text block.

    The smallest filled shape that contains it wins, because a caption inside
    a navy card on a cream slide is read against the card.

    Ties go to whichever was drawn last. A dark slide is typically a ground
    rectangle in the template's paper colour with a navy one painted straight
    over it: same area, and the one on top is the one the eye sees. Taking the
    first match instead reported cream-on-cream for every dark slide in the
    deck, which is both wrong and the sort of wrong that trains people to
    ignore the check.
    """
    best, best_area = page_bg, None
    for band in slide.get("bands", []):
        if not band.get("fill"):
            continue
        b = {
            "left": band["left"], "top": band["top"],
            "right": band["left"] + band["width"],
            "bottom": band["top"] + band["height"],
        }
        if not _overlaps(block, b):
            continue
        # Require real coverage: a band clipping a corner is not the backdrop.
        ox = min(block["right"], b["right"]) - max(block["left"], b["left"])
        oy = min(block["bottom"], b["bottom"]) - max(block["top"], b["top"])
        if ox * oy < _area(block) * 0.6:
            continue
        a = _area(b)
        if best_area is None or a <= best_area:
            best, best_area = band["fill"], a
    return best


def check(got: dict, spec: dict) -> tuple[list[str], list[str]]:
    """Return (fails, warns) for a deck already measured by extract_design."""
    fails, warns = [], []

    pal = [p["hex"] for p in (got.get("palette") or [])]
    page_bg = pal[0] if pal else "FFFFFF"
    # The ground is the lightest heavy colour, not the most frequent: on a
    # dark deck the dominant colour IS the background, on a light one it is
    # the text.
    heavy = [p["hex"] for p in (got.get("palette") or [])[:4]]
    if heavy:
        page_bg = max(heavy, key=luminance)

    low, tiny, unreadable = [], [], []
    for s in got.get("slides", []):
        for e in s.get("text", []):
            txt = (e.get("text") or "").strip()
            if not txt:
                continue
            size = e.get("font_size")
            bold = bool(e.get("bold"))
            fg = e.get("colour")

            if size is not None:
                if size < MIN_ANY_PT:
                    unreadable.append((s["index"], size, txt[:28]))
                elif size < MIN_BODY_PT and e.get("role") in ("body", "title",
                                                              "subhead"):
                    tiny.append((s["index"], size, e.get("role"), txt[:28]))

            if not fg:
                continue
            bg = backdrop({
                "left": e["left"], "top": e["top"],
                "right": e["right"], "bottom": e["bottom"],
            }, s, page_bg)
            ratio = contrast(fg, bg)
            need = required(size, bold)
            if ratio < need:
                low.append((s["index"], ratio, need, fg, bg,
                            size or 0, txt[:30]))

    if low:
        worst = sorted(low, key=lambda r: r[1])[:6]
        lines = [f"s{i} {r}:1 (needs {n}) #{fg} on #{bg} at {sz}pt: {t!r}"
                 for i, r, n, fg, bg, sz, t in worst]
        blocking = [r for r in low if r[1] < 2.0]
        msg = (f"CONTRAST: {len(low)} text block(s) below WCAG AA:\n        "
               + "\n        ".join(lines))
        if blocking:
            fails.append(msg + f"\n        {len(blocking)} of these are under "
                               f"2:1, i.e. effectively invisible.")
        else:
            warns.append(msg)

    if unreadable:
        fails.append(
            f"TYPE TOO SMALL: {len(unreadable)} block(s) under {MIN_ANY_PT}pt: "
            + "; ".join(f"s{i} {sz}pt {t!r}" for i, sz, t in unreadable[:5])
            + ". Nobody past the front row can read this.")
    if tiny:
        warns.append(
            f"small type: {len(tiny)} prose block(s) under {MIN_BODY_PT}pt: "
            + "; ".join(f"s{i} {sz}pt {r} {t!r}" for i, sz, r, t in tiny[:5]))

    # Hierarchy. If a title is not obviously bigger than the body, the deck
    # reads as a wall of text whatever the colours do.
    ts = spec.get("type_scale") or {}
    got_ts = got.get("type_scale") or {}
    if got_ts.get("title_pt") and got_ts.get("body_pt"):
        t_max = got_ts["title_pt"][1]
        b_med = got_ts["body_pt"][0]
        if b_med and t_max / b_med < 1.8:
            warns.append(
                f"hierarchy: largest title {t_max}pt against body {b_med}pt. "
                f"Timid size contrast reads as an amateur deck; the template "
                f"uses {ts.get('title_pt')} against {ts.get('body_pt')}.")

    return fails, warns
