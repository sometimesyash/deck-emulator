---
name: deck-emulator
description: 'Build a new PowerPoint deck inside the design system of an existing one. Use whenever the user supplies a reference or template .pptx and asks for a new presentation built in its style: "make a deck like this one", "use this template", "emulate this design", "here is a deck I like, build mine to match", or when a brand or pitch template must be applied to new content. Decomposes the template into a design spec covering fonts, palette, margins, type scale, motifs, the per-region word budget, the way the template writes, and the way it draws. Measures voice rather than prescribing it: the template governs form (capitalisation, terminal punctuation, sentence shape, block length) while the writer''s own prose governs register (rhythm, person, vocabulary), and the stacked-fragment declarative that makes decks read as AI-written is blocked unless the template genuinely uses it. Extracts the graphical language too, so corner radii, stroke weights, rules, image treatment and depth carry across instead of being invented. Plans content with a content-architect agent, gates it on both word budget and voice, builds with python-pptx, then inspects with a deterministic audit and a separate QA agent that looks at rendered slides. Do NOT use for light edits to an existing deck; that is the pptx skill.'
---

# Deck Emulator

Take a presentation whose design already works, decompose it into a design
system, and build a new deck about a different subject inside that system.

The output is a `.pptx` that looks like the same designer made it, and reads
like the same person wrote it.

Runs on **Scout**, **Agency** and **Cowork**. Everything here is plain Python
plus a text protocol, so it does not depend on any one runtime's tool names.

---

## When to use this

Trigger on: "make a deck in the style of this one", "use this template",
"emulate this design", "here's a deck I like, build mine like it", or any
request that supplies a reference `.pptx` and asks for a new presentation.

Do **not** use this to lightly edit an existing deck. That is the `pptx`
skill's job. This skill is for building a new deck inside a borrowed design
system.

---

## Three things a template decides for you

**1. How much you are allowed to say, and how much you have to.**

Anyone can copy a font and a hex code. The reason emulated decks feel wrong is
often volume. A designer who drew a title slot for two words drew everything
else around two words: the leading, the whitespace, the balance against the
image. Put nine words there and the design is broken even though every colour
is right.

So the extractor measures the **word budget** of every region, and the builder
treats it as a wall.

> **But emptiness is a failure mode too.**
> An earlier version enforced only the ceiling and told the writer "when in
> doubt, use fewer words". With nothing pushing back, a builder optimising
> against the only measured quantity lands on near-empty slides that pass
> every check and look nothing like the template. Measured on a real build:
> 24 words per slide against the template's 54, one image across sixteen
> slides, and the audit passed it.
>
> There is now a **floor as well as a ceiling**. Under 55% of the template's
> density fails. Being under budget is not automatically safe.

**2. How the words are shaped.**

Capitalisation, terminal punctuation, whether headings are claims or labels,
how long a paragraph runs. This is the template's **voice**, and it is measured
rather than prescribed.

The register on top of that form comes from a different place: the writer's own
prose, profiled from their previous work. The template governs form, the writer
governs register, and form wins where they conflict.

> **Never write "Two reasonable people. One permitted answer."**
> Stacked verbless fragments joined by full stops for rhetorical weight is the
> loudest single signal that a machine wrote the deck. Earlier versions of this
> skill actively instructed agents to produce it. It is now detected in the
> template and banned in the output unless the template genuinely does it.

**3. What gets drawn, and how much of it.**

Square corners or soft, outlines or none, cropped photographs or full bleed,
flat or shadowed, rules or whitespace. The **graphical language** is extracted
and the drawing primitives bind to it, so a builder cannot silently invent a
corner radius the template never used.

**Visual richness is measured too.** If the template carries twelve visual
elements per slide and the output carries three, the emulation has become a
text document wearing the template's colours. That now fails.

---

## Architecture

Six stages. Stages 3 and 5 are agents; the rest are deterministic scripts.

```
  1  DECOMPOSE   extract_design.py     template.pptx  ->  designspec.json
  2  VOICEPRINT  voiceprint.py         writer's prose ->  uservoice.json
     voicebrief.py                     both           ->  voicebrief.md
  3  ARCHITECT   content architect     source + spec + voice  ->  plan.json
     ......... gate: word budget AND voice must pass .........
  4  BUILD       your build script     plan + deckkit.py  ->  deck.pptx
  5  INSPECT     audit.py, then QA agent      deck.pptx  ->  defect list
  6  CORRECT     loop back to 4 until the QA agent reports nothing new
```

Two agents, and they must be **different contexts**.

The architect writes the words. The QA agent looks at pictures of the result.
If the same context does both, it sees what it intended rather than what it
made. This is the single most important structural rule in the skill.

---

## Stage 1 — Decompose

```bash
python scripts/extract_design.py TEMPLATE.pptx -o designspec.json
```

Prints a summary and writes the full spec. Read the summary before going on.

It recovers: canvas size, embedded fonts, header and body typefaces, palette
ranked by visual weight, the margin the designer actually used, column edges,
type scale, motifs, words-per-slide density, a per-role word budget, **the
template's voice**, and **its graphical language**.

**Check one line above all others:**

```
embedded    True  -> MUST build on template package
```

If that says `True`, the template carries its fonts inside the file. You
**must** construct the output on top of the template package and strip its
slides. `deckkit.Deck` does this when you pass `template=`. Build from a blank
`Presentation()` and the fonts are silently gone: it will look right on your
machine and wrong on everyone else's.

Then read the two new blocks:

```
VOICE (how the template actually writes)
  title     title     none        fragments 80%  2w median
  body      sentence  full_stop   fragments 29%  27w median
    title e.g. 'The Problem'
  stacked-fragment declaratives 0% -> FORBIDDEN in the output

GRAPHICS
  corners     square
  stroke      0% of shapes
  rules       5 at 0.86pt, horizontal
  images      9, 4:3, cropped
  depth       shadows on 0% of shapes, flat fills
```

Roles: `title`, `subhead`, `body`, `stat`, `label`, `caption`, `contact`,
`nav`, `chrome`. Chrome is repeated furniture; it is measured separately so it
cannot drag the prose budget down.

Read `reference/decompose.md` when the numbers look wrong.

**See what it read.** Renders the spec as a one-page visual:

```bash
python scripts/specsheet.py designspec.json -o specsheet.png
```

---

## Stage 2 — Profile the writer's voice

The template supplies form. It cannot supply register, because register belongs
to a person.

```bash
python scripts/voiceprint.py ~/decks ~/notes/*.md -o uservoice.json --name "Your Name"
python scripts/voicebrief.py designspec.json uservoice.json -o voicebrief.md
```

Feed `voiceprint.py` things the writer actually typed: old decks, memos, long
emails, notes. Speaker notes in old decks are the best single source, because
they were written to be spoken and never designed. Accepts `.pptx`, `.docx`,
`.txt`, `.md`, and folders.

Do not feed it text a model wrote. The script warns when the sample looks
machine-generated, because a voiceprint taken from machine output teaches the
deck to sound like machine output.

**Both steps are optional.** Skip them and `voicebrief.py` still produces a
correct brief, taking register from the template as well as form. Supplying a
voiceprint is what stops the deck sounding like nobody in particular.

Full detail in `reference/voice.md`.

---

## Stage 3 — Architect the content (AGENT)

Launch a **content architect** sub-agent. Full brief in `reference/agents.md`.
Give it the design spec, the source material, the budget table, and the entire
contents of `voicebrief.md`.

It returns a `plan.json`: one entry per slide, every text block already cut to
budget and already in the template's voice, with a role and a word count.

**Gate before building:**

```bash
python scripts/check_plan.py plan.json designspec.json
```

This now blocks on voice as well as volume: stacked-fragment declaratives,
vocabulary absent from both corpora, capitalisation and terminal punctuation
that contradict the template, and sentence shapes the template does not use.

Do not proceed while it fails. Fixing prose is cheap; fixing prose after it has
been poured into 16 slides of geometry is not.

---

## Stage 4 — Build

```python
from deckkit import Deck

d = Deck("designspec.json", template="TEMPLATE.pptx")

s = d.slide(dark=True)
d.label(s, "halfway review", d.M, 2.3)
d.title(s, "The Problem", y=2.9, dark=True)
d.body(s, "One tight paragraph.", d.M, 7.7, 9.9, dark=True)

d.save("out.pptx")
print(d.report())
```

`deckkit` binds every primitive to the extracted spec. `d.M` is the template's
margin, `d.ink` / `d.paper` / `d.tint` / `d.accent` are its palette in order of
weight, the role helpers use its type scale, and the graphics helpers use its
drawn language:

| call | bound to |
|---|---|
| `d.shape()` | corner style and radius, stroke, shadow rate |
| `d.line()` / `d.rule()` | stroke weight and dash |
| `d.image()` | aspect, crop, rounding, border, scrim |
| `d.chart_style()` | matplotlib rcParams from palette and body face |
| `d.table()` | palette and both typefaces |

`d.title()`, `d.subhead()`, `d.body()` and `d.stat()` raise `BudgetError` on
over-long text. `d.shape()` and `d.rule()` raise or warn via `GraphicsError`
when asked for something off-system. Both are deliberate. To override, pass
`allow_overflow=True` or `allow_offsystem=True` and be able to say why.

Full API in `reference/build.md`, graphics detail in `reference/graphics.md`.

---

## Stage 5 — Inspect

**Run the whole loop in one command.** Build, audit, render and contact sheet:

```bash
python scripts/iterate.py build.py designspec.json out.pptx
```

This exists because the alternative is a correction loop that costs a full
render per defect. Change a number, rebuild, render, open one slide, spot one
problem, repeat. Twenty cycles to fix what one pass could have found.

It prints timings, the full audit, and lays every slide onto a single contact
sheet:

```
BUILD    2.4s  ok
AUDIT    2.0s  PASSED
RENDER  13.7s  16 slides
SHEET    1.6s  4x4 -> out_sheet.png
```

**Look at the sheet before changing anything.** A sheet shows the defects that
only exist in comparison: a card taller on one slide than another, an eyebrow
that drifts, a slide half as full as its neighbours, a motif used three times
out of sixteen so it reads as an accident. Inspecting slides one at a time
hides all of these.

List every defect across the whole deck, fix them together, then run again.

Individual steps still exist when you want them:

```bash
python scripts/audit.py out.pptx designspec.json --uservoice uservoice.json
python scripts/render.py out.pptx -o render/
python scripts/contactsheet.py render/ -o sheet.png --cols 4
```

The audit checks embedded fonts survived, typefaces are used, canvas matches,
word density **against a ceiling and a floor**, per-role ceilings, near-empty
slides, margin bleed, palette drift, **voice drift**, **graphics drift**,
**visual coverage**, **motif conformance**, **leftover placeholder text** and
**accessibility**. Exits non-zero on anything blocking.

### Accessibility

Contrast and type size are arithmetic, so they are checked here rather than
left to an agent looking at a render. Navy text on a navy panel is invisible
on a projector and entirely plausible in the code that produced it.

- WCAG 2.1 AA contrast: 4.5:1 for normal text, 3.0:1 for large (18pt+, or
  14pt+ bold)
- Anything under 2:1 is treated as invisible and **fails**
- Text under 7pt **fails**; prose under 10pt warns
- Timid title-to-body size contrast warns

The backdrop for each block is the smallest filled shape that actually covers
it, so a caption inside a navy card is judged against the card rather than
against the slide.

Blocking failures are defects a reviewer would see:

| Blocking | Why |
|---|---|
| `TOO WORDY` / `TOO SPARSE` | density outside the template's range in either direction |
| `VISUALLY BARE` | far fewer visual elements per slide than the template |
| `IMAGERY MISSING` | template leans on imagery, the deck does not |
| `PLACEHOLDER TEXT` | `PHOTO`, `Lorem`, `TBD` reaching a build |
| rules where the template has none | the accent-line tell |
| shadows on a flat design | depth breaks a flat system |
| stacked-fragment declaratives | the machine-prose tell |

Warnings are cosmetic drift, worth a look but not blocking.

`--lenient` downgrades everything to a warning for inspecting work in
progress. Never use it to sign a deck off.

**Then the agent.** It catches what scripts miss.

```bash
python scripts/render.py out.pptx -o render/
```

Then launch a **QA agent** with the brief in `reference/agents.md`, pointing it
at the rendered images. The brief now includes graphical conformance, and
explicitly tells the agent not to comment on writing, which is checked
elsewhere against measurements it cannot see.

---

## Stage 6 — Correct, then repeat

Fix, re-render, re-inspect. One fix frequently creates another: enlarging a
diagram to fill space pushes it into a paragraph.

**Do not declare done until a full pass finds nothing new.** One clean pass
after the last change, not the pass that prompted it.

---

## Design principles to preserve

Long form in `reference/design-principles.md`.

1. **Word budget is a wall with a floor.** Not over, but not far under either.
   Emptiness is a failure mode, not a safe default.
2. **Match the template's visual richness.** A rich design emulated sparsely
   is a text document wearing its colours.
3. **Voice is measured, never prescribed.** The template owns form, the writer
   owns register, form wins on conflict. Never write the stacked-fragment
   declarative unless the template does.
4. **Graphics are part of the system.** Corners, strokes, rules, image
   treatment and depth are decisions, not defaults.
5. **One idea per slide.** If the title needs "and", it is two slides.
6. **Every slide earns its visual.** Never title-plus-bullets.
7. **Whitespace is content**, but four words and a rule is not whitespace, it
   is an empty slide.
8. **Repeat the motif.** Half-committing looks like an accident.
9. **One dominant colour.** One support, one sharp accent used sparingly.
10. **Left-align prose.** Centre titles and short labels only.
11. **Size contrast must be obvious.** A title should be clearly three times
    the body.
12. **No accent rules under headings** unless the template has them. The
    clearest tell of a machine-made slide.
13. **Vary the rhythm.** Uniformity, not ugliness, is what gives a generated
    deck away.
14. **No placeholder text in a build.** `PHOTO` boxes are for drafts.

---

## Files

```
SKILL.md                        this file
install.py                      copy into Scout, Agency and Cowork
reference/decompose.md          reading the spec, fixing bad extraction
reference/voice.md              how voice is measured and blended
reference/graphics.md           the graphical language, and how to apply it
reference/build.md              deckkit API, layout patterns, diagrams
reference/agents.md             architect brief and QA brief, verbatim
reference/design-principles.md  the long form
scripts/extract_design.py       template -> designspec.json
scripts/voice.py                voice measurement library
scripts/voiceprint.py           writer's prose -> uservoice.json
scripts/voicebrief.py           spec + voiceprint -> the VOICE brief section
scripts/graphics.py             graphical language extraction
scripts/deckkit.py              spec-bound drawing library
scripts/check_plan.py           gate: plan.json against budget and voice
scripts/render.py               pptx -> PNGs (PowerPoint COM, soffice fallback)
scripts/audit.py                built deck vs spec, deterministic checks
scripts/accessibility.py        contrast, type size, hierarchy
scripts/assets.py               pull the template's own design imagery
scripts/iterate.py              build + audit + render + sheet, one command
scripts/contactsheet.py         every slide on one image, for QA
scripts/specsheet.py            designspec.json -> a visual one-page sheet
scripts/fixture.py              synthetic test template, for the smoke test
scripts/selftest.py             optional end-to-end regression test
```

---

## Dependencies

```bash
pip install python-pptx pillow
pip install matplotlib          # only if generating diagrams
pip install python-docx         # only if profiling voice from .docx
```

Rendering needs **either** PowerPoint (Windows) **or** LibreOffice plus
`pdftoppm` or `pymupdf`. `render.py` tries them in order.

---

## Installing across runtimes

```bash
python install.py --list     # show which runtimes are present
python install.py            # install into every runtime found
python install.py --all      # create the directories too
```

| Runtime | Directory |
|---|---|
| Scout (bundled) | `~/.scout/skills/` |
| Scout (local) | `~/.scout/m-skills/` |
| Agency / Copilot CLI | `~/.copilot/skills/` |
| Cowork | `~/.cowork/skills/` |

Restart the agent, or ask it to list skills, to pick it up.

---

## Optional: the smoke test

**Not part of building a deck.** Skip it entirely for normal use. It exists to
verify an installation, or to check nothing broke after editing the skill.

```bash
python scripts/selftest.py                  # synthetic fixture, no template needed
python scripts/selftest.py TEMPLATE.pptx    # against a real template
```

With no argument it generates its own fixture via `fixture.py`, so it never
needs one of your decks and never writes to one. It runs extract, voice
profiling, the voice brief, budget enforcement, graphics binding and audit,
then prints `SMOKE TEST PASSED`.

Run it when: installing for the first time, upgrading, or after changing
anything in `scripts/`. Do not run it as part of a deck build.

---

## Failure modes seen in the wild

| Symptom | Cause | Fix |
|---|---|---|
| Fonts right locally, wrong elsewhere | Built from blank `Presentation()` | Pass `template=` to `Deck` |
| Deck feels cramped though colours match | Word budget ignored | Re-run the architect with the budget as a hard limit |
| **Deck feels thin and unfinished** | **Only the ceiling enforced, so the builder optimised toward emptiness** | **The density floor and richness checks now block this. Add real content, or merge slides** |
| **Sixteen slides each carrying four words** | **"Under budget is always safe" taken literally** | **It is not. Every slide needs a full idea** |
| **A `PHOTO` box in the finished deck** | **`photo_slot()` left in from drafting** | **Blocking now. Replace with a real image via `d.image()`** |
| **Accent rule under every heading** | **Decorative bars mis-detected as rules** | **Fixed in detection; audit blocks rules the template lacks** |
| Prose reads as AI-written | Voice not measured, or brief paraphrased | Run `voicebrief.py` and paste it verbatim |
| Punchy two-fragment headings everywhere | The old prescribed exemplar | `check_plan.py` blocks these now; regenerate the plan |
| Rounded cards on a hard-edged template | Drew with `rect()` instead of `shape()` | Use the graphics primitives |
| Charts look like they came from elsewhere | matplotlib defaults | `plt.rcParams.update(d.chart_style())` |
| Deck slowly becomes a text document | No visual per slide | Blocking now via visual coverage |
| `PackageNotFoundError` | Deck open in PowerPoint | Work on a copy; `render.py` and `audit.py` already do |
| Every slide looks the same | Layout not varied | Alternate dark and light, two-column, full-bleed, stat, quote |
| QA finds nothing, deck still looks off | Builder ran its own QA | QA must be a separate agent with fresh eyes |
| Audit passes but the deck is bad | Everything graded as a warning | Severity model reworked; real defects block |
| Text sits in the margin | Hardcoded coordinates | Use `d.M`, never a literal |
