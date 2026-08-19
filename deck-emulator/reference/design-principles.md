# Design principles

The long form of the rules in SKILL.md. Read before building.

---

## 1. The word budget is the design, in both directions

Colour and typeface are the easy half. They are also the half that everyone
copies correctly, which is why correctly-coloured emulations still feel wrong.

A designer drawing a title slot for two words made every other decision around
two words: how much air sits above it, where the eye lands next, how the image
balances against it. Nine words in that slot does not just overflow, it
redistributes the weight of the whole composition.

The extractor gives you `target_words` and `ceiling_words` per role. Target is
where the template actually sits. Ceiling is 20 percent above that.

**A slide five words over looks cramped.** The viewer feels it before they can
name it.

**A slide at a third of its allowance looks unfinished.** This half of the
principle used to be missing, and the omission was expensive.

Earlier versions of this document said "under budget always reads better than
over" and "when in doubt, use fewer words". Taken literally by a builder
optimising against the only measured quantity, that produces slides carrying
four words and a rule. Measured on a real build against a rich template: 24
words per slide against the template's 54, one image across sixteen slides,
and every automated check passed.

So there is now a floor at 55 percent of the template's density, enforced in
`check_plan.py` before building and `audit.py` after. Restraint means *saying
one thing properly*. It does not mean saying less than the design has room
for.

If content will not fit, do not shrink the type: the slide is doing two jobs,
so split it. If a slide cannot fill its space, it is not carrying an idea, so
merge it into one that is.

---

## 2. Match the template's visual richness

A template is a budget for imagery, bands, charts and diagram parts just as
much as it is a budget for words.

The extractor reports `graphics.richness`: visual elements per slide, images
per slide, filled bands per slide. A template running twelve elements per
slide is telling you that its slides are *built*, not typeset. Emulating it
with three is not a restrained version of that design, it is a different and
worse deck.

This is the failure the word budget alone could not catch, because a bare deck
is fully compliant with a ceiling. `audit.py` now fails a deck whose richness
falls below 45 percent of the template's, and fails separately when a
template that leans on imagery is emulated with almost none.

The corollary for planning: if the template is rich, every slide in the plan
must name a real visual. `check_plan.py` blocks a plan with unnamed visuals
against a rich template.

---

## 2. Voice is measured, never prescribed

This is the principle that replaced the worst part of version 1.

The skill used to instruct the writing agent: *"Titles are sentences, not
labels. 'Two reasonable people. One permitted answer.' beats 'Problem
Analysis'. A title should be arguable."*

Two things were wrong with that.

It was one person's taste, presented as a rule and applied to every template
regardless of what the template did. Point it at a deck whose headings are
"The Problem", "Business Model", "Next Steps" and it would replace them with
epigrams, and the result read as somebody else's deck however well the colours
matched.

Worse, the exemplar is itself the tell. Two verbless fragments stacked with
full stops for rhetorical weight is the single most recognisable signature of
generated prose. The skill was mandating the exact construction that makes a
deck look machine-made. Measured on a real build: the template used it in 0
percent of blocks, the output in 31 percent.

So: **nothing about phrasing is prescribed here.** Two corpora are measured
and blended.

```
TEMPLATE  ->  FORM      capitalisation, terminal punctuation, sentence shape,
                        block length, whether stacked fragments occur at all
WRITER    ->  REGISTER  rhythm, person, contractions, vocabulary, punctuation
```

**Form wins on conflict.** A register violation reads as a quirk. A form
violation reads as a broken template.

The corollary is uncomfortable and worth stating plainly: if the template
writes flat noun-phrase labels, write flat noun-phrase labels. Do not improve
them. The improvement is what gives the deck away.

Full detail in `reference/voice.md`.

---

## 3. Graphics are part of the system, not decoration

A design system is not a palette and two typefaces. It is also every decision
about what gets drawn: square corners or soft, outlines or none, cropped
photographs or full bleed, flat or shadowed.

Version 1 measured none of this, so emulated decks inherited the colours and
then invented their own graphics. Rounded cards with drop shadows over a
hard-edged flat template is the usual outcome, and it reads as a different
deck at a glance.

`d.shape()`, `d.line()`, `d.rule()` and `d.image()` bind to the extracted
graphics. Use them rather than drawing directly, and the deck cannot drift.

Full detail in `reference/graphics.md`.

---

## 4. One idea per slide

If the title needs "and", it is two slides. If you cannot say in one line why a
slide exists, cut it.

The test: cover the body text and read only the titles. If the deck still makes
sense, the structure is sound.

Note that this is a structural test, not a stylistic one. Whether those titles
are claims or labels is the template's business, not yours.

---

## 5. Every slide earns a visual

A diagram, a chart, a photograph, a filled band, a large number, a table. Not
decoration: the thing that carries the slide.

Title-plus-bullets is not a slide, it is a document someone is reading aloud.

If you cannot name the visual, the slide should be merged or cut. That is why
`check_plan.py` warns when a planned slide has no `visual` field, and why
`audit.py` warns when the built deck comes out materially barer than the
template it copied.

---

## 6. Whitespace is content, emptiness is not

The commonest instinct when a slide looks empty is to add. Resist it.

The template's emptiness was drawn. If you fill it, you have not emulated the
design, you have overwritten it with your own denser one.

**But there is a difference between composed space and an unfinished slide**,
and conflating the two is how a deck ends up with sixteen slides carrying four
words each.

Composed whitespace has something to be composed around: a large number, a
photograph, a filled band, one sentence that earns the room. A slide with a
title, a subtitle and nothing else is not using whitespace, it is missing
content. `audit.py` flags slides under 15 percent of the template's
words-per-slide for exactly this reason.

Treat space as a defect when an element is stranded in it, when one region is
cramped while another is bare, or when nothing on the slide is large or
interesting enough to justify the room around it.

---

## 7. Commit to the motif

Whatever the template does distinctively, do it on every slide where it
applies. Motifs are now derived from measurement rather than guessed at, so
the list in `designspec.json` is specific to the template in front of you.

A motif on three slides out of sixteen looks like a mistake. On all sixteen it
looks like a system. Half-commitment is worse than not doing it.

---

## 8. One dominant colour

Roughly 60 to 70 percent of the visual weight goes to one colour, with one
supporting tone and one sharp accent used rarely.

The extractor ranks the palette by weight, so `d.ink` is the dominant colour,
`d.paper` the ground, `d.tint` the support, `d.accent` the sharp one. Use the
accent for one thing per deck. If it appears on every slide it is no longer an
accent, it is a third body colour.

---

## 9. Alignment and structure

- Left-align prose. Centre only titles and short labels.
- Never use a literal margin value. Use `d.M` so the frame stays the
  template's.
- Repeated cards must share a top edge and a width. Misaligned repeats are the
  most visible defect in a deck and the easiest to avoid.
- Choose one gap value, 0.3 or 0.5 inch, and use it everywhere.

---

## 10. Type hierarchy must be unmissable

If a title is not obviously about three times the body size, the hierarchy is
not working. Timid size contrast is the mark of an amateur deck.

Use the extracted `type_scale`. It already encodes the ratio the designer used.

---

## 11. Things that mark a deck as machine-made

Structural and graphical tells. The verbal ones are handled by measurement, so
they are not listed here as taste.

- **A thin accent rule under every heading**, on a template that has no rules.
  The single clearest tell, which is why `audit.py` treats it as blocking.
- Rounded corners and drop shadows on a flat, hard-edged design.
- Charts in matplotlib's default palette on a monochrome deck.
- Every slide the same layout.
- Every list exactly three items.
- Icons in circles on every row without exception.
- Perfectly balanced two-column layouts on every content slide.
- Stretched photographs. Cropping is free; distortion is unmissable.

---

## 12. Keeping it human

Uniformity, not ugliness, is what gives a generated deck away.

**Vary the rhythm.** Two dense slides then one with six words. A deck evenly
paced from start to finish is exhausting to sit through, even when every
individual slide is fine.

**Let sentence lengths be uneven.** Real prose puts a four-word sentence next
to a twenty-word one. This is measurable: the coefficient of variation of
sentence length sits around 0.5 to 0.8 in human writing and near 0.25 in
generated writing. The audit checks it.

**Do not enumerate everything.** Not every group of ideas is a three-column
grid. Some ideas are one sentence in the middle of an empty slide, and that
slide will be the one people remember.

**The specificity test.** Take any sentence and ask whether it could appear in
someone else's deck about something else. If yes, it is filler. Replace it
with the specific fact it was standing in for.

This is the only writing instruction left in this file, because it is about
whether a sentence carries information rather than about whether it sounds
good. Everything else comes from the measurement.

---

## 13. Charts and diagrams

Match the deck, not the plotting library's defaults.

- Start from `d.chart_style()`, which returns rcParams bound to the palette
  and the template's body face.
- Transparent background so the slide colour shows through.
- Kill the top and right spines, and usually the left.
- Put data labels inside bars when a reference line crosses the plot area,
  otherwise labels and line collide.
- No legend when two direct labels will do.
- Render at high DPI and let PowerPoint scale down.
- Use `d.art()` to place them. It preserves aspect ratio, so nothing stretches
  and nothing overhangs.

After enlarging any diagram, re-render and re-check. Growing art to fill space
is the most common cause of a new overlap.

---

## 14. The order of operations

Content first, geometry second, polish last.

Writing to fit a layout produces padded prose. Laying out to fit written
content produces cramped slides. The correct sequence is: measure the voice,
architect the words to budget in that voice, then build the geometry around
them, then adjust.

This is why both the word-budget gate and the voice gate sit before the
builder and not after.
