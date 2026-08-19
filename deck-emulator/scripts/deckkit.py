"""deckkit - build slides that obey an extracted design spec.

Import this in a build script. It reads designspec.json and gives you drawing
primitives already bound to the template's fonts, palette, margin, canvas and
graphical language.

The important behaviour:

  * If the template embeds its fonts, Deck() builds ON TOP of the template
    package and strips the original slides. Building from a blank
    Presentation() silently drops embedded fonts and the deck reflows into
    somebody else's fallback face on any other machine.
  * txt() refuses text that busts the role's word ceiling unless you pass
    allow_overflow=True. The budget is a wall, not a suggestion.
  * shape(), line(), rule() and image() default to the template's measured
    graphics: corner radius, stroke weight, dash, image treatment. You can
    override any of them, but you cannot silently invent one, which is what
    made emulated decks drift away from the design they were copying.
  * art() fits images inside a box preserving aspect, so diagrams never
    stretch and never overhang.

Typical use:

    from deckkit import Deck
    d = Deck("designspec.json", template="template.pptx")
    s = d.slide(dark=True)
    d.title(s, "The Problem")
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

A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"

# Preset geometry names as extracted, mapped to what python-pptx can draw.
PRST_TO_MSO = {
    "rect": MSO_SHAPE.RECTANGLE,
    "roundRect": MSO_SHAPE.ROUNDED_RECTANGLE,
    "ellipse": MSO_SHAPE.OVAL,
    "triangle": MSO_SHAPE.ISOSCELES_TRIANGLE,
    "diamond": MSO_SHAPE.DIAMOND,
    "rightArrow": MSO_SHAPE.RIGHT_ARROW,
    "chevron": MSO_SHAPE.CHEVRON,
    "line": MSO_SHAPE.RECTANGLE,
    "flowChartProcess": MSO_SHAPE.RECTANGLE,
    "round1Rect": MSO_SHAPE.ROUND_1_RECTANGLE,
    "round2SameRect": MSO_SHAPE.ROUND_2_SAME_RECTANGLE,
    "snip1Rect": MSO_SHAPE.SNIP_1_RECTANGLE,
    "parallelogram": MSO_SHAPE.PARALLELOGRAM,
    "hexagon": MSO_SHAPE.HEXAGON,
    "pentagon": MSO_SHAPE.REGULAR_PENTAGON,
    "plus": MSO_SHAPE.CROSS,
    "star5": MSO_SHAPE.STAR_5_POINT,
    "leftArrow": MSO_SHAPE.LEFT_ARROW,
    "upArrow": MSO_SHAPE.UP_ARROW,
    "downArrow": MSO_SHAPE.DOWN_ARROW,
}


def _rgb(hex6: str) -> RGBColor:
    hex6 = hex6.lstrip("#")
    return RGBColor(int(hex6[0:2], 16), int(hex6[2:4], 16), int(hex6[4:6], 16))


def words(text: str) -> int:
    return len([w for w in re.split(r"\s+", text.strip()) if w])


class BudgetError(ValueError):
    pass


class GraphicsError(ValueError):
    """Raised when a drawing call contradicts the template's graphics.

    Deliberately mirrors BudgetError. Word count was enforced from the start
    and graphics were not, which is why emulated decks came out with rounded
    cards and drop shadows over hard-edged flat templates.
    """


class Deck:
    def __init__(self, spec_path, template=None, enforce=True, assets=None):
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

        # --- the graphical language. Absent on specs from before graphics
        #     extraction existed, so every read is defensive and the
        #     primitives degrade to plain flat rectangles.
        g = self.spec.get("graphics") or {}
        self.gfx = g
        corners = g.get("corners") or {}
        self.corner_style = corners.get("style", "square")
        self.corner_radius_pct = corners.get("radius_pct", 0.0) or 0.0
        stroke = g.get("stroke") or {}
        self.stroke_pt = stroke.get("dominant_width_pt")
        self.stroke_rate = stroke.get("used_rate", 0.0)
        self.stroke_dash = next(iter(stroke.get("dashes") or {"solid": 1}))
        rules_g = g.get("rules") or {}
        self.rule_pt = rules_g.get("weight_pt") or 0.75
        self.rule_span = rules_g.get("median_length_frac") or 1.0
        img = g.get("images") or {}
        self.image_aspect = img.get("dominant_aspect")
        self.image_treatments = img.get("treatments") or {}
        self.image_rounded = bool(self.image_treatments.get("rounded"))
        self.image_bordered = bool(self.image_treatments.get("bordered"))
        self.scrim_used = bool(img.get("scrim_used"))
        fx = g.get("effects") or {}
        self.shadow_rate = fx.get("shadow_rate", 0.0)
        self.flat = self.shadow_rate < 0.05
        self.gfx_violations = []

        # --- the template's own design assets, if assets.py has been run.
        #     Numbers can describe typography and geometry well enough to
        #     rebuild them. They cannot describe a Greek meander border or a
        #     wave graphic, so imagery has to be carried across as files.
        self.assets = {}
        self.asset_dir = None
        if assets:
            self.load_assets(assets)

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

    def rect(self, s, x, y, w, h, fill=None, line=None, lw=None):
        """Plain rectangle. Prefer shape(), which honours template corners."""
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
            sp.line.width = Pt(lw if lw is not None else (self.stroke_pt or 1.0))
        sp.shadow.inherit = False
        return sp

    # ------------------------------------------------------------- graphics
    def _apply_radius(self, sp, pct=None):
        """Set the corner radius to the template's, in its own units.

        adj on a roundRect is 1/100000 of half the shorter side. Getting this
        from the template rather than accepting PowerPoint's default is most
        of what makes a card look like it belongs to the deck.
        """
        pct = self.corner_radius_pct if pct is None else pct
        if not pct:
            return
        try:
            for gd in sp._element.find(f"{A_NS}spPr").find(
                    f"{A_NS}prstGeom").find(f"{A_NS}avLst"):
                gd.set("fmla", f"val {int(round(pct * 1000))}")
        except Exception:
            pass

    def shape(self, s, x, y, w, h, fill=None, line=None, lw=None,
              prst=None, radius_pct=None, shadow=None, allow_offsystem=False):
        """A shape in the template's own geometry.

        Defaults to the template's dominant corner treatment, so a hard-edged
        design stays hard-edged and a soft one stays soft without the builder
        having to remember which it was.
        """
        if prst is None:
            prst = "roundRect" if self.corner_style == "rounded" else "rect"
        if (prst == "roundRect" and self.corner_style == "square"
                and not allow_offsystem):
            msg = ("rounded shape requested, but every shape in the template "
                   "is hard-cornered. Pass allow_offsystem=True if this is "
                   "deliberate.")
            self.gfx_violations.append(msg)
            raise GraphicsError(msg)

        mso = PRST_TO_MSO.get(prst, MSO_SHAPE.RECTANGLE)
        sp = s.shapes.add_shape(mso, In(x), In(y), In(w), In(h))
        if fill is None:
            sp.fill.background()
        else:
            sp.fill.solid()
            sp.fill.fore_color.rgb = fill

        if line is None and lw is None:
            sp.line.fill.background()
        else:
            sp.line.color.rgb = line if line is not None else self.ink
            sp.line.width = Pt(lw if lw is not None else (self.stroke_pt or 1.0))
            if self.stroke_dash and self.stroke_dash != "solid":
                try:
                    ln = sp._element.find(f"{A_NS}spPr").find(f"{A_NS}ln")
                    d = ln.makeelement(f"{A_NS}prstDash", {"val": self.stroke_dash})
                    ln.append(d)
                except Exception:
                    pass

        want_shadow = self.shadow_rate >= 0.15 if shadow is None else shadow
        sp.shadow.inherit = bool(want_shadow)
        if prst in ("roundRect", "round1Rect", "round2SameRect"):
            self._apply_radius(sp, radius_pct)
        return sp

    def line(self, s, x1, y1, x2, y2, color=None, lw=None, dash=None):
        """A straight line at the template's stroke weight."""
        from pptx.util import Emu
        cx = s.shapes.add_connector(1, In(x1), In(y1), In(x2), In(y2))
        cx.line.color.rgb = color if color is not None else self.ink
        cx.line.width = Pt(lw if lw is not None else (self.stroke_pt or self.rule_pt))
        d = dash or self.stroke_dash
        if d and d != "solid":
            try:
                ln = cx._element.find(f"{A_NS}spPr").find(f"{A_NS}ln")
                ln.append(ln.makeelement(f"{A_NS}prstDash", {"val": d}))
            except Exception:
                pass
        return cx

    def rule(self, s, y, x=None, w=None, color=None, lw=None):
        """A horizontal hairline of the kind the template uses.

        Only reach for this if the template actually has rules. A thin accent
        line under a heading is the clearest tell of a machine-made slide when
        the design never had one, so calling this on a template with no rules
        warns rather than silently obliging.
        """
        if not (self.gfx.get("rules") or {}).get("count"):
            self.gfx_violations.append(
                "rule() called but the template draws no rules. A hairline "
                "under a heading is the commonest machine-made tell.")
        x = self.M if x is None else x
        w = (self.W - 2 * self.M) * self.rule_span if w is None else w
        return self.line(s, x, y, x + w, y, color=color,
                         lw=lw if lw is not None else self.rule_pt)

    def image(self, s, img, x, y, w, h=None, crop_to_aspect=True,
              rounded=None, border=None, scrim=None, scrim_opacity=0.45):
        """Place an image with the template's own treatment.

        Handles the parts that get forgotten: cropping to the aspect the
        designer actually used, matching corner rounding, and laying a scrim
        under text when the template protects its type that way.
        """
        img = str(img)
        aspect = None
        if self.image_aspect and ":" in str(self.image_aspect):
            try:
                a, b = str(self.image_aspect).split(":")
                aspect = float(a) / float(b)
            except (ValueError, ZeroDivisionError):
                aspect = None
        if h is None:
            h = w / aspect if aspect else w * 0.5625

        pic = s.shapes.add_picture(img, In(x), In(y), width=In(w), height=In(h))

        if crop_to_aspect and Image is not None:
            try:
                with Image.open(img) as im:
                    iw, ih = im.size
                want, have = w / h, iw / ih
                if abs(want - have) > 0.01:
                    # Crop rather than stretch. A distorted photograph is the
                    # most visible defect a deck can carry.
                    if have > want:
                        c = (1 - want / have) / 2
                        pic.crop_left = pic.crop_right = c
                    else:
                        c = (1 - have / want) / 2
                        pic.crop_top = pic.crop_bottom = c
            except Exception:
                pass

        if self.image_rounded if rounded is None else rounded:
            try:
                sp_pr = pic._element.find(f"{A_NS}spPr")
                geom = sp_pr.find(f"{A_NS}prstGeom")
                if geom is not None:
                    sp_pr.remove(geom)
                g = sp_pr.makeelement(f"{A_NS}prstGeom", {"prst": "roundRect"})
                av = g.makeelement(f"{A_NS}avLst", {})
                gd = av.makeelement(f"{A_NS}gd", {
                    "name": "adj",
                    "fmla": f"val {int(round((self.corner_radius_pct or 6) * 1000))}"})
                av.append(gd)
                g.append(av)
                sp_pr.insert(0, g)
            except Exception:
                pass

        if self.image_bordered if border is None else border:
            pic.line.color.rgb = self.ink
            pic.line.width = Pt(self.stroke_pt or 1.0)

        if (self.scrim_used if scrim is None else scrim):
            sc = self.rect(s, x, y, w, h, fill=self.ink)
            try:
                sf = sc._element.find(f"{A_NS}spPr").find(f"{A_NS}solidFill")
                clr = sf.find(f"{A_NS}srgbClr")
                clr.append(clr.makeelement(
                    f"{A_NS}alpha",
                    {"val": str(int(round(scrim_opacity * 100000)))}))
            except Exception:
                pass
        return pic

    # --------------------------------------------------------------- assets
    def load_assets(self, manifest):
        """Load the asset library written by assets.py.

        Accepts the manifest path, the directory it wrote, or the parsed dict.
        """
        if isinstance(manifest, (str, Path)):
            p = Path(manifest)
            if p.is_dir():
                # Directory of role subfolders, no manifest alongside.
                self.asset_dir = p
                self.assets = {}
                for sub in sorted(p.iterdir()):
                    if sub.is_dir():
                        self.assets[sub.name] = sorted(
                            str(f) for f in sub.iterdir() if f.is_file())
                return self.assets
            data = json.loads(p.read_text(encoding="utf8"))
            self.asset_dir = p.parent
        else:
            data = manifest

        by_role = {}
        for a in data.get("assets", []):
            if not a.get("reusable"):
                continue
            path = a.get("path")
            if not path and self.asset_dir:
                path = str(Path(self.asset_dir) / a["role"] / a["file"])
            if path and Path(path).exists():
                by_role.setdefault(a["role"], []).append(path)
        self.assets = by_role
        return by_role

    def asset(self, role, i=0):
        """One asset by role: background, border, motif, illustration, icon."""
        group = self.assets.get(role) or []
        return group[i % len(group)] if group else None

    def background(self, s, which=0, path=None):
        """Lay a full-bleed background image behind everything on a slide.

        slide() has already painted a flat rectangle in the template's ground
        colour. That rectangle would cover an image inserted beneath it, and
        anything drawn between the two, so it is removed rather than layered
        against. Anything already on the slide stays above the image.
        """
        img = path or self.asset("background", which)
        if not img:
            return None
        tree = s.shapes._spTree
        for shp in list(s.shapes):
            try:
                if (shp.shape_type == 1 and shp.width >= In(self.W * 0.99)
                        and shp.height >= In(self.H * 0.99)
                        and not getattr(shp, "has_text_frame", False)):
                    tree.remove(shp._element)
                    break
                if (shp.width >= In(self.W * 0.99)
                        and shp.height >= In(self.H * 0.99)
                        and shp._element.tag.split("}")[-1] == "sp"
                        and not (shp.text_frame.text or "").strip()):
                    tree.remove(shp._element)
                    break
            except Exception:
                continue
        pic = s.shapes.add_picture(str(img), 0, 0,
                                   width=In(self.W), height=In(self.H))
        tree.remove(pic._element)
        tree.insert(2, pic._element)
        return pic

    def border(self, s, top=True, bottom=True, height=None, which=0, path=None):
        """Repeat the template's border art across the top and foot.

        Framing furniture like this is most of what makes a deck recognisable
        at a glance, and it is the first thing an emulation drops. Height
        defaults to the art's own aspect at full slide width, because
        squashing a patterned border is worse than omitting it.
        """
        img = path or self.asset("border", which)
        if not img:
            return None
        h = height
        if h is None and Image is not None:
            try:
                with Image.open(img) as im:
                    iw, ih = im.size
                h = self.W * (ih / iw)
            except Exception:
                h = 0.2
        h = h or 0.2
        out = []
        if top:
            out.append(s.shapes.add_picture(str(img), 0, 0,
                                            width=In(self.W), height=In(h)))
        if bottom:
            out.append(s.shapes.add_picture(str(img), 0, In(self.H - h),
                                            width=In(self.W), height=In(h)))
        return h

    def motif(self, s, cx, cy, size, role="illustration", which=0, path=None):
        """Centre a piece of the template's own artwork, fitted to `size`."""
        img = path or self.asset(role, which)
        if not img:
            return None
        return self.art(s, img, cx, cy, size, size)

    def chart_style(self):
        """matplotlib rcParams bound to this template.

        Charts drawn at library defaults are the loudest way a deck announces
        that its graphics were generated elsewhere: wrong palette, wrong
        typeface, a white box sitting on a coloured slide.
        """
        pal = ["#" + c for c in self.palette[:6]] or ["#000000"]
        return {
            "font.family": "sans-serif",
            "font.sans-serif": [self.body_face or "Arial", "Arial"],
            "figure.facecolor": "none",
            "axes.facecolor": "none",
            "savefig.facecolor": "none",
            "savefig.transparent": True,
            "axes.edgecolor": pal[0],
            "axes.labelcolor": pal[0],
            "text.color": pal[0],
            "xtick.color": pal[0],
            "ytick.color": pal[0],
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.spines.left": False,
            "axes.grid": False,
            "axes.prop_cycle": __import__("cycler").cycler(color=pal),
            "legend.frameon": False,
            "figure.dpi": 200,
            "axes.linewidth": self.stroke_pt or 0.8,
        }

    def table(self, s, rows_data, x, y, w, h, header=True):
        """A table in the template's palette and faces."""
        n_r, n_c = len(rows_data), max(len(r) for r in rows_data)
        gt = s.shapes.add_table(n_r, n_c, In(x), In(y), In(w), In(h)).table
        for i, row in enumerate(rows_data):
            for j in range(n_c):
                cell = gt.cell(i, j)
                cell.text = str(row[j]) if j < len(row) else ""
                cell.fill.solid()
                is_head = header and i == 0
                cell.fill.fore_color.rgb = self.ink if is_head else self.paper
                for p in cell.text_frame.paragraphs:
                    for r in p.runs:
                        r.font.size = Pt(12)
                        r.font.name = self.head_face if is_head else self.body_face
                        r.font.bold = is_head
                        r.font.color.rgb = self.paper if is_head else self.ink
        return gt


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
        if self.gfx_violations:
            lines.append(f"graphics warnings: {len(self.gfx_violations)}")
            lines += ["  " + v for v in self.gfx_violations]
        else:
            lines.append("graphics warnings: none")
        if self.gfx:
            lines.append(
                f"graphics bound : {self.corner_style} corners"
                + (f" at {self.corner_radius_pct}%" if self.corner_radius_pct else "")
                + f", stroke {self.stroke_pt or 'none'}pt"
                + f", {'flat' if self.flat else 'shadowed'}")
        return "\n".join(lines)
