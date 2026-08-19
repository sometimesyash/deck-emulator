"""Build a small synthetic .pptx to test the pipeline against.

Exists so the smoke test, and any development work, never needs one of the
user's own decks. The fixture deliberately carries a definite graphical and
verbal identity so the extractors have something to find:

  * Title Case headings with no terminal punctuation, i.e. labels not claims
  * body prose in full sentences with full stops
  * hard-cornered shapes, no outlines, no shadows
  * hairline rules across the top of every slide
  * small uppercase eyebrow labels

If extract_design.py cannot recover that, something is broken.

Usage:
    python fixture.py -o fixture.pptx
"""
from __future__ import annotations

import argparse
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches as In, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE

INK = RGBColor(0x11, 0x11, 0x11)
PAPER = RGBColor(0xFF, 0xFF, 0xFF)
TINT = RGBColor(0xEA, 0xEB, 0xEE)
ACCENT = RGBColor(0xE8, 0x3B, 0x2F)

HEAD = "Arial"
BODY = "Georgia"

SLIDES = [
    ("The Problem", "CONTEXT",
     "Councils hold more data about residents than any other public body. "
     "Most of it was collected for one purpose and is now used for another. "
     "Nobody asked."),
    ("Our Approach", "METHOD",
     "We interviewed fourteen officers across three authorities. "
     "The pattern was consistent. Staff wanted to do the right thing and had "
     "no way to check what that was."),
    ("What We Found", "FINDINGS",
     "Four of the fourteen had read the retention policy. "
     "None could name the lawful basis for the system they used daily. "
     "That is not negligence. It is a training gap nobody owns."),
    ("Business Model", "COMMERCIAL",
     "A per-seat licence sold to information governance teams. "
     "The buyer is the person who currently answers these questions by hand."),
    ("Next Steps", "ROADMAP",
     "A pilot with one authority through the autumn. "
     "We need a data sharing agreement before any of it can start."),
]


def build(out: Path) -> Path:
    prs = Presentation()
    prs.slide_width, prs.slide_height = In(13.333), In(7.5)
    W, H, M = 13.333, 7.5, 0.85
    blank = prs.slide_layouts[6]

    def txt(s, x, y, w, h, text, size, font, color, bold=False, caps=False):
        tb = s.shapes.add_textbox(In(x), In(y), In(w), In(h))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        p = tf.paragraphs[0]
        r = p.add_run()
        r.text = text.upper() if caps else text
        r.font.size, r.font.name, r.font.bold = Pt(size), font, bold
        r.font.color.rgb = color
        return tb

    for i, (title, label, body) in enumerate(SLIDES, 1):
        s = prs.slides.add_slide(blank)

        bg = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, In(W), In(H))
        bg.fill.solid()
        bg.fill.fore_color.rgb = PAPER
        bg.line.fill.background()
        bg.shadow.inherit = False

        # Hairline rule across the top: the motif the extractor should find.
        r = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, In(M), In(0.62),
                               In(W - 2 * M), In(0.012))
        r.fill.solid()
        r.fill.fore_color.rgb = INK
        r.line.fill.background()
        r.shadow.inherit = False

        txt(s, M, 0.3, 4.0, 0.26, label, 10.5, BODY, INK, bold=True, caps=True)
        txt(s, M, 1.15, W - 2 * M, 1.2, title, 44, HEAD, INK, bold=True)
        txt(s, M, 2.75, 7.4, 2.2, body, 15, BODY, INK)

        # A flat, hard-cornered panel. No outline, no shadow.
        panel = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, In(8.7), In(2.75),
                                   In(W - M - 8.7), In(2.2))
        panel.fill.solid()
        panel.fill.fore_color.rgb = TINT
        panel.line.fill.background()
        panel.shadow.inherit = False

        txt(s, 8.95, 3.0, 3.3, 0.3, "Figure", 10.5, BODY, INK,
            bold=True, caps=True)
        txt(s, 8.95, 3.4, 3.3, 1.0, f"{i * 17}%", 40, HEAD, ACCENT, bold=True)

        txt(s, W - M - 0.6, H - 0.62, 0.6, 0.28, f"{i:02d}", 11, BODY, INK)
        txt(s, M, H - 0.62, 4.0, 0.28, "Privacy Review", 11, BODY, INK)

    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("-o", "--out", default="fixture.pptx")
    args = ap.parse_args()
    p = build(Path(args.out))
    print(f"wrote {p}  ({len(SLIDES)} slides)")


if __name__ == "__main__":
    main()
