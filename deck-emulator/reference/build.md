# Building with deckkit

## Setup

```python
import sys
sys.path.insert(0, "<skill>/scripts")
from deckkit import Deck, BudgetError

d = Deck("designspec.json", template="TEMPLATE.pptx")
```

Pass `template=` whenever the spec says `MUST_BUILD_ON_TEMPLATE: true`. The
constructor raises if you forget. `Deck` opens the template, strips its slides
and keeps everything else: theme, embedded fonts, layouts, masters.

`enforce=False` turns budget errors into collected warnings. Use it while
drafting, never for the final build.

---

## What the spec binds

| Attribute | Meaning |
|---|---|
| `d.W`, `d.H` | canvas in inches |
| `d.M` | the template's margin. Never write a literal |
| `d.ink` | dominant colour, usually the text colour |
| `d.paper` | ground colour |
| `d.tint` | supporting fill, usually a light grey panel |
| `d.accent` | sharp accent. Use once per deck |
| `d.muted` | grey for captions and labels |
| `d.head_face`, `d.body_face` | typefaces |

---

## Primitives

```python
s = d.slide(dark=False)                      # new slide, background filled
d.rect(s, x, y, w, h, fill=d.tint)           # filled or outlined rectangle
d.txt(s, x, y, w, h, "text", size=16, ...)   # raw text box
d.art(s, "chart.png", cx, cy, maxw, maxh)    # centred, aspect preserved
d.photo_slot(s, x, y, w, h)                  # grey PHOTO placeholder
```

`d.txt` extras: `font`, `color`, `bold`, `italic`, `align`, `anchor`,
`spacing` (line spacing), `track` (letter spacing as a fraction of point size,
so `-0.035` is tight display type and `0.06` is a spaced-out label), `role`
(enables budget checking), `allow_overflow`.

---

## Role helpers

These already carry the right face, size and tracking, and they enforce the
budget.

```python
d.title(s, "Whose Privacy?", y=2.9, size=78, dark=True)
d.subhead(s, "Person A", x, y, w)
d.body(s, "One tight paragraph.", x, y, w)
d.label(s, "halfway review", x, y)          # small uppercase eyebrow
d.stat(s, "32.9%", "leak rate", x, y)
```

Over-long text raises `BudgetError`. To override:

```python
d.body(s, long_text, x, y, w, allow_overflow=True)
```

Only do this when you can say why the template's budget does not apply. It is
almost never the right call.

---

## Layout patterns

Vary these deliberately. Using one pattern throughout is the most common
reason an emulated deck looks generated.

**Split, text left and art right.** The workhorse.

```python
d.label(s, "the setting", d.M, 1.32)
d.title(s, "Agents now act\non your behalf.", w=8.4)
d.body(s, para, d.M, 5.05, 8.0)
d.art(s, "diagram.png", 14.75, 5.95, 8.5, 8.0)
```

**Stat column.** Numbers stack down one side, chart on the other. Fill the
first block solid to anchor the eye.

```python
for i, (val, lab, sub) in enumerate(stats):
    y = 5.45 + i * 1.30
    d.rect(s, d.M, y, 7.7, 1.14, fill=d.ink if i == 0 else d.tint)
    c = d.paper if i == 0 else d.ink
    d.txt(s, d.M + 0.34, y + 0.22, 2.4, 0.72, val, size=29,
          font=d.head_face, color=c, bold=True, track=-0.03)
```

**Comparison cards.** Outlined box, filled header bar. Inset the bar by 0.06in
on every side or it overhangs the stroked border, which a QA agent will catch.

```python
d.rect(s, x, y, cw, 3.9, fill=None, line=d.ink, lw=2.0)
d.rect(s, x + 0.06, y + 0.06, cw - 0.12, 0.83, fill=d.ink)
```

**Table.** Filled header bar, alternating tinted rows, rule beneath.

**Grid of cards.** Equal width, shared top edge, one gap value throughout.

**Full-bleed or half-bleed image** with text overlaid.

**Closing.** Dark, oversized, almost no words.

---

## Diagrams

Generate with matplotlib in the deck's palette, then place with `d.art`.

```python
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

fig, ax = plt.subplots(figsize=(11, 8))
fig.patch.set_alpha(0)          # transparent, so the slide shows through
ax.patch.set_alpha(0)
ax.axis("off")
...
fig.savefig(path, dpi=210, transparent=True,
            bbox_inches="tight", pad_inches=0.15)
```

Rules that save a QA round trip:

- Only spec colours.
- Put bar values **inside** the bars if a reference line crosses the plot,
  otherwise the line cuts through the labels.
- Give a diagram enough canvas height. `bbox_inches="tight"` crops to content,
  so a cramped figure clips its own bottom row of boxes.
- Distinguish repeated markers by fill, not by position, and add a legend when
  two series share a shape.
- Leave a clear gap between a diagram and any paragraph above it. After
  enlarging art, always re-render.

---

## Full skeleton

```python
import sys
sys.path.insert(0, "<skill>/scripts")
from deckkit import Deck

d = Deck("designspec.json", template="TEMPLATE.pptx")
NAV = "your deck title"

def chrome(s, label, n, dark=False):
    d.label(s, NAV, d.M, 0.52)
    d.label(s, label, d.W - d.M - 9, 0.52, w=9, align=2)   # 2 = right
    d.rect(s, d.M, 0.95, d.W - 2 * d.M, 0.012,
           fill=d.tint if not dark else None)
    d.txt(s, d.W - d.M - 2, d.H - 0.82, 2, 0.35, f"{n:02d}", size=13,
          font=d.head_face, color=d.muted, bold=True, align=2)

s = d.slide(dark=True)
d.title(s, "Whose Privacy?", y=2.9, size=78, dark=True)

s = d.slide()
chrome(s, "the setting", 2)
d.label(s, "the setting", d.M, 1.32)
d.title(s, "Agents now act\non your behalf.", w=8.4)
d.body(s, "One paragraph.", d.M, 5.05, 8.0)
d.art(s, "diagram.png", 14.75, 5.95, 8.5, 8.0)

d.save("out.pptx")
print(d.report())
```

---

## Gotchas

**Work on a copy.** A deck open in PowerPoint holds a lock and python-pptx
raises `PackageNotFoundError`. `render.py` and `audit.py` copy first.

**Set `margin_*` to zero on text frames** when aligning a rule to a text edge,
or the rule sits a few points off. `deckkit` already does.

**`shadow.inherit = False`** on every shape, or the theme adds drop shadows
that clash with a flat design. `deckkit` already does.

**Multi-line titles** need a `\n`, and the line spacing is set to 1.02 so
display type sits tight. Check the render: a title that wraps to two lines can
collide with a rule positioned for one.

**Re-render after every geometry change.** One fix routinely creates another.
