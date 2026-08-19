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

**1. How much you are allowed to say.**

Anyone can copy a font and a hex code. The reason emulated decks feel wrong is
often volume. A designer who drew a title slot for two words drew everything
else around two words: the leading, the whitespace, the balance against the
image. Put nine words there and the design is broken even though every colour
is right.

So the extractor measures the **word budget** of every region, and the builder
treats it as a wall.

> **When in doubt, use fewer words.**
> Under the budget always reads as confident. Over it always reads as cramped.
> If a slide will not fit, the slide is trying to do two jobs. Split it.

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

**3. What gets drawn.**

Square corners or soft, outlines or none, cropped photographs or full bleed,
flat or shadowed, rules or whitespace. The **graphical language** is extracted
and the drawing primitives bind to it, so a builder cannot silently invent a
corner radius the template never used.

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

**First the script.** It catches what eyes miss.

```bash
python scripts/audit.py out.pptx designspec.json --uservoice uservoice.json
```

Checks embedded fonts survived, typefaces are used, canvas matches, word
density, per-role ceilings, margin bleed, palette drift, **voice drift** and
**graphics drift**. Exits non-zero on anything blocking.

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

1. **Word budget is a wall.** Under, never over.
2. **Voice is measured, never prescribed.** The template owns form, the writer
   owns register, form wins on conflict. Never write the stacked-fragment
   declarative unless the template does.
3. **Graphics are part of the system.** Corners, strokes, rules, image
   treatment and depth are decisions, not defaults.
4. **One idea per slide.** If the title needs "and", it is two slides.
5. **Every slide earns its visual.** Never title-plus-bullets.
6. **Whitespace is content.** The template's emptiness was drawn deliberately.
7. **Repeat the motif.** Half-committing looks like an accident.
8. **One dominant colour.** One support, one sharp accent used sparingly.
9. **Left-align prose.** Centre titles and short labels only.
10. **Size contrast must be obvious.** A title should be clearly three times
    the body.
11. **No accent rules under headings** unless the template has them. The
    clearest tell of a machine-made slide.
12. **Vary the rhythm.** Uniformity, not ugliness, is what gives a generated
    deck away.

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
| Prose reads as AI-written | Voice not measured, or brief paraphrased | Run `voicebrief.py` and paste it verbatim |
| Punchy two-fragment headings everywhere | The old prescribed exemplar | `check_plan.py` blocks these now; regenerate the plan |
| Rounded cards on a hard-edged template | Drew with `rect()` instead of `shape()` | Use the graphics primitives |
| Charts look like they came from elsewhere | matplotlib defaults | `plt.rcParams.update(d.chart_style())` |
| Deck slowly becomes a text document | No visual per slide | `audit.py` warns; add a visual or cut the slide |
| `PackageNotFoundError` | Deck open in PowerPoint | Work on a copy; `render.py` and `audit.py` already do |
| Every slide looks the same | Layout not varied | Alternate dark and light, two-column, full-bleed, stat, quote |
| QA finds nothing, deck still looks off | Builder ran its own QA | QA must be a separate agent with fresh eyes |
| Text sits in the margin | Hardcoded coordinates | Use `d.M`, never a literal |
