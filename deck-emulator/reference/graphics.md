# Graphics

Colour and typeface are the easy half of a design system. The other half is
everything drawn: whether corners are square or soft, whether anything carries
an outline, whether photographs are cropped square or run to the edge, whether
the design has depth or is deliberately flat.

Version 1 of this skill measured none of it. It saw picture bounding boxes and
solid-filled rectangles, and guessed at five hardcoded motifs. So an emulated
deck inherited the palette and the type, and then drew its own graphics in
whatever style the builder happened to reach for. Rounded cards with drop
shadows over a hard-edged flat template is the usual result, and it reads as a
different deck however well the colours match.

---

## What is recovered

`extract_design.py` writes a `graphics` block. All of it comes from reading the
DrawingML directly, because most is not exposed by python-pptx's object model.

### Shape vocabulary

Every `prstGeom` preset with a frequency. Full-slide backgrounds are excluded:
every deck has them and counting them buries the signal.

### Corners

The `adj` on a `roundRect` is the corner radius as 1/100000 of half the shorter
side. That one number is most of what makes a deck look soft or hard.

```json
"corners": {"style": "square", "radius_pct": 0.0,
            "rounded_shapes": 0, "square_shapes": 14}
```

`d.shape()` applies it automatically, and raises `GraphicsError` if you ask for
a rounded shape on a template that has none.

### Stroke discipline

Whether outlines are used at all, at what weight, in what dash, in what
colour. A template that separates elements with fill and whitespace looks
nothing like one that boxes everything, and `used_rate` is the number that
tells you which you are copying.

### Rules

Hairlines: long, thin, drawn to divide rather than to contain. Counted
separately from filled bands, with weight, orientation and typical span.

The threshold is deliberately strict: a rule must be under 0.06in thick and
span at least 45 percent of the slide. An earlier, looser test accepted
anything spanning 15 percent, which swept up decorative accent bars. On a real
template that reported "38 rules at 3.6pt" from bars 1.7in long, and the
builder then hung one under every heading. Mis-detecting a rule actively
causes the defect the skill exists to prevent, so short bars are now counted
as `accent_bars` instead, and bars repeating in the same position across
slides are counted as `border_art`.

This matters in both directions. A template that rules every slide needs those
rules reproduced. A template with none must not acquire them, because a thin
accent line under every heading is the clearest single tell of a machine-made
slide. `audit.py` treats that as blocking.

### Visual richness

The measure that was missing, and the reason a bare deck used to pass.

```json
"richness": {"visual_elements": 248, "per_slide": 12.4,
             "images_per_slide": 5.5, "bands_per_slide": 3.7,
             "decorative_per_slide": 2.85}
```

Counts imagery, charts, tables, filled bands, decorative art, connectors and
rules. A template at twelve elements per slide is telling you its slides are
built rather than typeset. Emulating it at three is a different, worse deck,
and `audit.py` now fails it rather than mentioning it.

### Image treatment

The most-copied and least-noticed part of any design system.

```json
"images": {"dominant_aspect": "4:3",
           "treatments": {"cropped": 9, "rounded": 3},
           "placement": {"full_bleed": 2, "column": 7},
           "text_over_image": 4, "scrim_used": true}
```

Aspect ratios, crop rectangles, corner rounding, borders, duotone and greyscale
recolouring, whether text is set over imagery, and whether a translucent scrim
protects it. `d.image()` applies all of it.

### Depth

Shadows, glows, soft edges, gradients, fill transparency. Usually the finding
is that there are none, and that is exactly the finding you need: adding depth
to a flat design breaks it more visibly than any colour error.

### Native objects

Charts, tables, SmartArt diagrams and connectors, with table dimensions and
arrowhead styles.

---

## Derived motifs

The old motif list was five hardcoded checks. Motifs are now read off the
measurements, so a template with a graphical habit nobody anticipated still
gets it carried across. Each motif is written as an instruction, not an
observation:

```
rounded_corners   Shapes are rounded at 8.0% radius. Use d.shape(); it applies
                  this automatically. Square corners will read as a different deck.

no_outlines       The template draws almost nothing with an outline. Separate
                  elements with fill and whitespace, not borders.

flat              No shadows, glows or soft edges anywhere. The design is flat.
                  Adding depth breaks it.
```

---

## Building with it

Every primitive defaults to the template. You can override any of them; you
cannot silently invent one.

| call | bound to |
|---|---|
| `d.shape(s, x, y, w, h, fill=...)` | corner style and radius, stroke weight, dash, shadow rate |
| `d.line(s, x1, y1, x2, y2)` | stroke weight and dash |
| `d.rule(s, y)` | rule weight and typical span; warns if the template has no rules |
| `d.image(s, path, x, y, w)` | aspect, crop, rounding, border, scrim |
| `d.chart_style()` | matplotlib rcParams from the palette and body face |
| `d.table(s, rows, x, y, w, h)` | palette and both typefaces |

`GraphicsError` mirrors `BudgetError`. Word count was enforced from the start
and graphics were not, which is precisely why emulated decks drifted.

```python
d.shape(s, 1, 2, 3, 2, fill=d.tint)                     # template's corners
d.shape(s, 1, 2, 3, 2, prst="roundRect",
        allow_offsystem=True)                            # deliberate exception
```

### Charts

```python
import matplotlib.pyplot as plt
plt.rcParams.update(d.chart_style())
```

Transparent background, palette colours, template body face, spines stripped.
A chart at library defaults is the loudest way a deck announces that its
graphics came from somewhere else.

### Images

```python
d.image(s, "photo.jpg", x=d.M, y=2.4, w=5.6)
```

Crops to the template's aspect rather than stretching, because a distorted
photograph is the most visible defect a deck can carry. Applies rounding,
border and scrim if the template uses them.

---

## Graphics drift in the audit

`audit.py` re-measures the built deck. Blocking:

- corner style inverted against the template
- shadows on a flat design
- dividing rules added where the template has none
- **visual richness below 45 percent of the template's**
- **imagery below 35 percent of the template's, or absent entirely**
- **decorative border art the template repeats on every slide, reproduced
  nowhere**
- **placeholder text such as `PHOTO` or `Lorem` surviving into the build**

Warnings:

- corner radius off by more than 4 points
- outline rate or stroke weight diverging
- gradients where the template has none
- image aspect not matching
- text over imagery with no scrim where the template uses one
- filled bands barely used where the template treats them as signature

The blocking set exists because these were once all warnings, and a deck came
back "AUDIT PASSED with 8 warnings" carrying a `PHOTO` placeholder, one image
across sixteen slides, and half the template's density. A cosmetic aspect-ratio
mismatch and "this deck is visually empty" cannot be the same class of finding.
