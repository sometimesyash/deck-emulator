# Design principles

The long form of the rules in SKILL.md. Read before building.

---

## 1. The word budget is the design

Colour and typeface are the easy half. They are also the half that everyone
copies correctly, which is why correctly-coloured emulations still feel wrong.

A designer drawing a title slot for two words made every other decision around
two words: how much air sits above it, where the eye lands next, how the image
balances against it. Nine words in that slot does not just overflow, it
redistributes the weight of the whole composition.

The extractor gives you `target_words` and `ceiling_words` per role. Target is
where the template actually sits. Ceiling is 20 percent above that and is the
absolute limit.

**Under budget always reads better than over.** A slide at half its word
allowance looks deliberate and confident. A slide five words over looks
cramped, and the viewer feels it before they can name it.

If content will not fit, do not shrink the type. The slide is doing two jobs.
Split it.

---

## 2. One idea per slide

If the title needs "and", it is two slides. If you cannot say in one line why a
slide exists, cut it.

The test: cover the body text and read only the title. If the deck still makes
sense, the structure is sound. If the titles are a list of nouns
("Background", "Approach", "Results"), the deck has no argument.

---

## 3. Every slide earns a visual

A diagram, a chart, a photograph, a filled band, a large number, a table. Not
decoration: the thing that carries the slide.

Title-plus-bullets is not a slide, it is a document someone is reading aloud.

If you cannot name the visual, the slide should be merged or cut. That is why
`check_plan.py` warns when a planned slide has no `visual` field.

---

## 4. Whitespace is content

The commonest instinct when a slide looks empty is to add. Resist it.

The template's emptiness was drawn. If you fill it, you have not emulated the
design, you have overwritten it with your own denser one.

Only treat space as a defect when an element is stranded in it, or when one
region is cramped while another is bare in a way that reads as accident.

---

## 5. Commit to the motif

Whatever the template does distinctively — filled bands as headers, rounded
photo frames, oversized numerals, a rule across the top — do it on every slide
where it applies.

A motif on three slides out of sixteen looks like a mistake. On all sixteen it
looks like a system. Half-commitment is worse than not doing it.

---

## 6. One dominant colour

Roughly 60 to 70 percent of the visual weight goes to one colour, with one
supporting tone and one sharp accent used rarely.

The extractor ranks the palette by weight, so `d.ink` is the dominant colour,
`d.paper` the ground, `d.tint` the support, `d.accent` the sharp one. Use the
accent for one thing per deck. If it appears on every slide it is no longer an
accent, it is a third body colour.

Never give colours equal weight.

---

## 7. Alignment and structure

- Left-align prose. Centre only titles and short labels.
- Never use a literal margin value. Use `d.M` so the frame stays the
  template's.
- Repeated cards must share a top edge and a width. Misaligned repeats are the
  most visible defect in a deck and the easiest to avoid.
- Choose one gap value, 0.3 or 0.5 inch, and use it everywhere.

---

## 8. Type hierarchy must be unmissable

If a title is not obviously about three times the body size, the hierarchy is
not working. Timid size contrast is the mark of an amateur deck.

Use the extracted `type_scale`. It already encodes the ratio the designer used.

---

## 9. Things that mark a deck as machine-made

- **A thin accent rule under every heading.** The single clearest tell.
- Every slide the same layout.
- Every list exactly three items.
- Every sentence roughly the same length.
- Titles that are category labels rather than claims.
- Icons in circles on every row without exception.
- Perfectly balanced two-column layouts on every content slide.

---

## 10. Keeping it human

Uniformity, not ugliness, is what gives a generated deck away. Specifically:

**Vary the rhythm.** Two dense slides then one with six words. A deck evenly
paced from start to finish is exhausting to sit through, even when every
individual slide is fine.

**Let sentence lengths be uneven.** Real prose puts a four-word sentence next
to a twenty-word one. Matched lengths read as generated even when the content
is good.

**Do not enumerate everything.** Not every group of ideas is a three-column
grid. Some ideas are one sentence in the middle of an empty slide, and that
slide will be the one people remember.

**Say the awkward thing.** A slide admitting what is unfinished, what failed,
or what you are still unsure about earns trust for everything else. Decks that
claim total success are not believed.

**Titles should be arguable.** "Two reasonable people. One permitted answer."
invites disagreement. "Problem Analysis" invites nothing.

**Banned constructions**, because they appear in machine prose far more than in
human prose:

- em dashes
- "it's not X, it's Y"
- "leverage", "unlock", "harness", "empower", "seamless", "robust"
- "at its core", "in today's landscape", "the reality is"
- heading-colon-subheading titles
- any sentence that would work unchanged in a deck on a different subject

**The specificity test.** Take any sentence and ask whether it could appear in
someone else's deck about something else. If yes, it is filler. Replace it with
the specific fact it was standing in for.

---

## 11. Charts and diagrams

Match the deck, not the plotting library's defaults.

- Use the extracted palette only. Monochrome if the template is monochrome.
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

## 12. The order of operations

Content first, geometry second, polish last.

Writing to fit a layout produces padded prose. Laying out to fit written
content produces cramped slides. The correct sequence is: architect the words
to budget, then build the geometry around them, then adjust.

This is why the word-budget gate sits before the builder and not after.
