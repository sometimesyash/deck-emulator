"""deckkit - build slides that obey an extracted design spec.

Import this in a build script. It reads designspec.json and gives you drawing
primitives already bound to the template's fonts, palette, margin and canvas.

The important behaviour:

  * If the template embeds its fonts, Deck() builds ON TOP of the template
    package and strips the original slides. Building from a blank
    Presentation() silently drops embedded fonts and the deck reflows into
    somebody else's fallback face on any other machine.
  * txt() refuses text that busts the role's word ceiling unless you pass
    allow_overflow=True. The budget is a wall, not a suggestion.
  * art() fits images inside a box preserving aspect, so diagrams never
    stretch and never overhang.

Typical use:

    from deckkit import Deck
    d = Deck("designspec.json", template="template.pptx")
    s = d.slide(dark=True)
    d.title(s, "Whose Privacy?")
    d.body(s, "One short paragraph.", x=d.M, y=4.0, w=8.0)
    d.save("out.pptx")
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches as In, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

try:
    from PIL import Image
except ImportError:
    Image = None


def _rgb(hex6: str) -> RGBColor:
    hex6 = hex6.lstrip("#")
    return RGBColor(int(hex6[0:2], 16), int(hex6[2:4], 16), int(hex6[4:6], 16))


def words(text: str) -> int:
    return len([w for w in re.split(r"\s+", text.strip()) if w])


class BudgetError(ValueError):
    pass


class Deck:
    def __init__(self, spec_path, template=None, enforce=True):
        self.spec = json.loads(Path(spec_path).read_text(encoding="utf8"))
        self.enforce = enforce
        self.violations = []

        c = self.spec["canvas"]
        self.W, self.H = c["width_in"], c["height_in"]
        self.M = self.spec["geometry"]["margin_in"]

        f = self.spec["fonts"]
        self.head_face = f["header_face"]
        self.body_face = f["body_face"]
        self.needs_template = f.get("MUST_BUILD_ON_TEMPLATE", False)

        pal = [p["hex"] for p in self.spec["palette"]]
        self.ink = _rgb(pal[0]) if pal else RGBColor(0, 0, 0)
        self.paper = _rgb(next((p for p in pal if p != pal[0]), "FFFFFF"))
        self.tint = _rgb(pal[2]) if len(pal) > 2 else RGBColor(0xEA, 0xEB, 0xEE)
        self.accent = _rgb(pal[3]) if len(pal) > 3 else self.ink
        self.muted = RGBColor(0x9A, 0x9D, 0xA5)
        self.palette = pal

        if self.needs_template and not template:
            raise ValueError(
                "This template embeds its fonts. Pass template=<path to the "
                "template .pptx> so the embedded faces travel with the output. "
                "Building from scratch will lose them.")

        if template:
            self.prs = Presentation(str(template))
            self._strip_slides()
        else:
            self.prs = Presentation()
        self.prs.slide_width = In(self.W)
        self.prs.slide_height = In(self.H)
        self.blank = self._blank_layout()

    # -------------------------------------------------------------- internals
    def _strip_slides(self):
        lst = self.prs.slides._sldIdLst
        for sid in list(lst):
            rId = sid.get("{http://schemas.openxmlformats.org/"
                          "officeDocument/2006/relationships}id")
            self.prs.part.drop_rel(rId)
            lst.remove(sid)

    def _blank_layout(self):
        for lay in self.prs.slide_layouts:
            if lay.name.lower() == "blank":
                return lay
        return self.prs.slide_layouts[-1]

    def budget(self, role):
        return self.spec["word_budget"].get(role)

    def _check(self, role, text, allow_overflow=False):
        b = self.budget(role)
        if not b:
            return
        n = words(text)
        ceil = b["ceiling_words"]
        if n > ceil:
            msg = (f"{role}: {n} words exceeds ceiling {ceil} "
                   f"(template target {b['target_words']}) -> {text[:52]!r}")
            self.violations.append(msg)
            if self.enforce and not allow_overflow:
                raise BudgetError(
                    msg + "\n  Cut it, or split across two blocks. "
                    "If the template really needs more here, pass "
                    "allow_overflow=True and justify it.")

    # ---------------------------------------------------------------- canvas
    def slide(self, dark=False):
        s = self.prs.slides.add_slide(self.blank)
        for shp in list(s.shapes):
            if shp.is_placeholder:
                shp._element.getparent().remove(shp._element)
        bg = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, In(self.W), In(self.H))
        bg.fill.solid()
        bg.fill.fore_color.rgb = self.ink if dark else self.paper
        bg.line.fill.background()
        bg.shadow.inherit = False
        return s

    def rect(self, s, x, y, w, h, fill=None, line=None, lw=1.75):
        sp = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, In(x), In(y), In(w), In(h))
        if fill is None:
            sp.fill.background()
        else:
            sp.fill.solid()
            sp.fill.fore_color.rgb = fill
        if line is None:
            sp.line.fill.background()
        else:
            sp.line.color.rgb = line
            sp.line.width = Pt(lw)
        sp.shadow.inherit = False
        return sp

    def txt(self, s, x, y, w, h, text, size=18, font=None, color=None,
            bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
            spacing=1.2, italic=False, track=None, role=None,
            allow_overflow=False):
        """Place text. `track` is letter-spacing as a fraction of point size."""
        if role:
            self._check(role, text, allow_overflow)
        font = font or self.body_face
        color = color if color is not None else self.ink
        tb = s.shapes.add_textbox(In(x), In(y), In(w), In(h))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = 0
        tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = anchor
        for i, line in enumerate(text.split("\n")):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = align
            p.line_spacing = spacing
            r = p.add_run()
            r.text = line
            fo = r.font
            fo.name = font
            fo.size = Pt(size)
            fo.bold = bold
            fo.italic = italic
            fo.color.rgb = color
            if track:
                r.font._rPr.set("spc", str(int(round(size * track * 100))))
        return tb

    # ------------------------------------------------------- role shorthands
    def _pt(self, role, default):
        b = self.budget(role)
        return (b or {}).get("font_pt_median") or default

    def title(self, s, text, y=None, x=None, w=None, size=None, color=None,
              dark=False, allow_overflow=False):
        return self.txt(
            s, x if x is not None else self.M,
            y if y is not None else self.H * 0.14,
            w or (self.W - 2 * self.M), self.H * 0.22, text,
            size=size or self._pt("title", 54), font=self.head_face,
            color=color if color is not None else (self.paper if dark else self.ink),
            bold=True, spacing=1.02, track=-0.035, role="title",
            allow_overflow=allow_overflow)

    def subhead(self, s, text, x, y, w, size=None, color=None, dark=False,
                allow_overflow=False):
        return self.txt(s, x, y, w, 0.6, text,
                        size=size or self._pt("subhead", 22),
                        font=self.head_face,
                        color=color if color is not None else (self.paper if dark else self.ink),
                        bold=True, track=-0.02, role="subhead",
                        allow_overflow=allow_overflow)

    def body(self, s, text, x, y, w, h=None, size=None, color=None,
             dark=False, allow_overflow=False):
        return self.txt(s, x, y, w, h or 2.0, text,
                        size=size or self._pt("body", 16),
                        font=self.body_face,
                        color=color if color is not None else (self.paper if dark else self.ink),
                        spacing=1.45, role="body",
                        allow_overflow=allow_overflow)

    def label(self, s, text, x, y, w=6.0, size=None, color=None,
              align=PP_ALIGN.LEFT):
        """Small uppercase eyebrow. Tracked out, the way template labels are."""
        return self.txt(s, x, y, w, 0.32, text.upper(),
                        size=size or 11.5, font=self.body_face,
                        color=color if color is not None else self.muted,
                        bold=True, track=0.06, align=align)

    def stat(self, s, value, caption, x, y, w=4.0, dark=False, size=None):
        """Big number with a small caption beneath.

        The template's stat size is often a full-slide hero number. Dropped
        into a narrow column it wraps and collides with its own caption, so
        the size is fitted to the box unless one is given explicitly.
        """
        want = size or self._pt("stat", 30)
        if size is None and value:
            # Rough advance width for bold grotesque caps, in points.
            fits = (w * 72.0) / (len(str(value)) * 0.62)
            want = max(18.0, min(want, fits))
        line_in = want / 72.0 * 1.15
        self.txt(s, x, y, w, line_in + 0.1, str(value), size=want,
                 font=self.head_face,
                 color=self.paper if dark else self.ink, bold=True,
                 track=-0.03, spacing=1.0, role="stat")
        self.txt(s, x, y + line_in + 0.06, w, 0.34, caption, size=13,
                 font=self.body_face, color=self.muted)
        return line_in + 0.4

    # ------------------------------------------------------------------ art
    def art(self, s, img, cx, cy, maxw, maxh):
        """Centre an image on (cx, cy), fitted inside maxw x maxh."""
        img = str(img)
        if Image is None:
            s.shapes.add_picture(img, In(cx - maxw / 2), In(cy - maxh / 2),
                                 width=In(maxw))
            return maxw, maxh
        with Image.open(img) as im:
            iw, ih = im.size
        r = min(maxw / iw, maxh / ih)
        w, h = iw * r, ih * r
        s.shapes.add_picture(img, In(cx - w / 2), In(cy - h / 2), width=In(w))
        return w, h

    def photo_slot(self, s, x, y, w, h, dark=False):
        self.rect(s, x, y, w, h,
                  fill=RGBColor(0x1A, 0x1A, 0x1A) if dark else self.tint)
        self.txt(s, x, y + h / 2 - 0.17, w, 0.34, "PHOTO", size=12,
                 font=self.body_face, color=self.muted, bold=True,
                 align=PP_ALIGN.CENTER, track=0.08)

    # ----------------------------------------------------------------- save
    def save(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.prs.save(str(path))
        return path

    def report(self):
        n = len(self.prs.slides._sldIdLst)
        density = self.spec["density"]["words_per_slide_median"]
        lines = [f"slides written : {n}",
                 f"template density: {density} words/slide median"]
        if self.violations:
            lines.append(f"budget warnings : {len(self.violations)}")
            lines += ["  " + v for v in self.violations]
        else:
            lines.append("budget warnings : none")
        return "\n".join(lines)
