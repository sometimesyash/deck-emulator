---
name: deck-emulator
description: 'Build a new PowerPoint deck inside the design system of an existing one. Use whenever the user supplies a reference or template .pptx and asks for a new presentation built in its style: "make a deck like this one", "use this template", "emulate this design", "here is a deck I like, build mine to match", or when a brand or pitch template must be applied to new content. Decomposes the template into a design spec (fonts, palette, margins, type scale, motifs, and the per-region word budget), plans content to that budget with a content-architect agent, builds with python-pptx, then inspects with a deterministic audit and a separate QA agent that looks at rendered slides. Enforces the template word count so emulated decks do not end up denser than the design they copy. Do NOT use for light edits to an existing deck; that is the pptx skill.'
---

# Deck Emulator

Take a presentation whose design already works, decompose it into a design
system, and build a new deck about a different subject inside that system.

The output is a `.pptx` that looks like the same designer made it.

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

## The one rule that matters

**A template is not a look. It is a set of decisions about how much you are
allowed to say.**

Anyone can copy a font and a hex code. The reason emulated decks feel wrong is
almost never colour, it is volume. A designer who drew a title slot for two
words drew everything else around two words: the leading, the whitespace, the
balance against the image. Put nine words there and the design is broken even
though every colour is right.

So the extractor measures the **word budget** of every region, and the builder
treats it as a wall.

> **When in doubt, use fewer words.**
> Under the budget always reads as confident. Over it always reads as cramped.
> If a slide will not fit, the slide is trying to do two jobs. Split it.

---

## Architecture

Five stages. Stages 2 and 4 are agents; the rest are deterministic scripts.

```
  1  DECOMPOSE   extract_design.py     template.pptx  ->  designspec.json
  2  ARCHITECT   content architect     source material + spec  ->  plan.json
     ................ gate: word budget must pass ................
  3  BUILD       your build script     plan + deckkit.py  ->  deck.pptx
  4  INSPECT     audit.py, then QA agent      deck.pptx  ->  defect list
  5  CORRECT     loop back to 3 until the QA agent reports nothing new
```

Two agents, and they must be **different contexts**.

The architect writes the words. The QA agent looks at pictures of the result.
If the same context does both, it sees what it intended rather than what it
made. This is the single most important structural rule in the skill, and it
is why the QA step is an agent and not just a checklist.

---

## Stage 1 — Decompose

```bash
python scripts/extract_design.py TEMPLATE.pptx -o designspec.json
```

Prints a summary and writes the full spec. Read the summary before going on.

It recovers: canvas size, embedded fonts, header and body typefaces, palette
ranked by visual weight, the margin the designer actually used, column edges,
type scale, motifs, words-per-slide density, and a per-role word budget with a
target and a hard ceiling.

**Check one line above all others:**

```
embedded    True  -> MUST build on template package
```

If that says `True`, the template carries its fonts inside the file. You
**must** construct the output on top of the template package and strip its
slides. `deckkit.Deck` does this when you pass `template=`. Build from a blank
`Presentation()` and the fonts are silently gone: it will look right on your
machine and wrong on everyone else's.

Roles the extractor assigns: `title`, `subhead`, `body`, `stat`, `label`,
`caption`, `contact`, `nav`, `chrome`. Chrome is repeated furniture such as
nav and page numbers; it is measured separately so it cannot drag the prose
budget down.

Read `reference/decompose.md` for what to do when the numbers look wrong.

**See what it read.** Renders the spec as a one-page visual: canvas,
typefaces, palette swatches, word budget as bars, density, motifs. If the
sheet looks right, the emulation will be right.

```bash
python scripts/specsheet.py designspec.json -o specsheet.png
```

---

## Stage 2 — Architect the content (AGENT)

Launch a **content architect** sub-agent. Full brief in
`reference/agents.md`. Give it the design spec, the source material, and the
budget table.

It returns a `plan.json`: one entry per slide, every text block already cut to
budget, with a role and a word count.

**Gate before building:**

```bash
python scripts/check_plan.py plan.json designspec.json
```

Do not proceed while this fails. Fixing prose is cheap; fixing prose after it
has been poured into 16 slides of geometry is not.

---

## Stage 3 — Build

Write a build script that imports `deckkit`:

```python
from deckkit import Deck

d = Deck("designspec.json", template="TEMPLATE.pptx")

s = d.slide(dark=True)
d.label(s, "halfway review", d.M, 2.3)
d.title(s, "Whose Privacy?", y=2.9, size=78, dark=True)
d.body(s, "One tight paragraph.", d.M, 7.7, 9.9, dark=True)

d.save("out.pptx")
print(d.report())
```

`deckkit` binds every primitive to the extracted spec: `d.M` is the template's
margin, `d.ink` / `d.paper` / `d.tint` / `d.accent` are its palette in order of
weight, and the role helpers use its type scale.

`d.title()`, `d.subhead()`, `d.body()` and `d.stat()` raise `BudgetError` on
over-long text. That is deliberate. To override, pass `allow_overflow=True`
and be able to say why.

Full API and layout patterns in `reference/build.md`.

---

## Stage 4 — Inspect

**First the script.** It catches what eyes miss.

```bash
python scripts/audit.py out.pptx designspec.json
```

Checks embedded fonts survived, typefaces are actually used, canvas matches,
word density against the template, per-role ceilings, margin bleed, and
palette drift. Exits non-zero on anything blocking.

**Then the agent.** It catches what scripts miss.

```bash
python scripts/render.py out.pptx -o render/
```

Then launch a **QA agent** with the brief in `reference/agents.md`, pointing it
at the rendered images. The brief is written to make the agent hunt rather than
confirm, and to stop it flagging deliberate whitespace as a defect.

---

## Stage 5 — Correct, then repeat

Fix, re-render, re-inspect. One fix frequently creates another: enlarging a
diagram to fill space pushes it into a paragraph.

**Do not declare done until a full pass finds nothing new.** One clean pass
after the last change, not the pass that prompted it.

---

## Design principles to preserve

These survive the transplant. They are the difference between a deck that
emulates a design and one that wears it as a costume. Long form in
`reference/design-principles.md`.

1. **Word budget is a wall.** Under, never over.
2. **One idea per slide.** If the title needs "and", it is two slides.
3. **Every slide earns its visual.** A diagram, a chart, a photo, a filled
   band, a big number. Never title-plus-bullets.
4. **Whitespace is content.** Do not fill space just because it is empty. The
   template's emptiness was drawn deliberately.
5. **Repeat the motif.** Whatever the template does distinctively, do it
   throughout. Half-committing looks like an accident.
6. **One dominant colour.** Roughly 60 to 70 percent of visual weight, one
   support, one sharp accent used sparingly.
7. **Left-align prose.** Centre titles and short labels only.
8. **Size contrast must be obvious.** If a title is not clearly three times the
   body, the hierarchy is not doing its job.
9. **No accent rules under headings.** The clearest tell of a machine-made
   slide. Use whitespace or a colour block.
10. **Keep it human.** See below.

---

## Keeping it human

The failure mode of a generated deck is not ugliness, it is uniformity. Every
slide the same shape, every heading the same length, every list three items
long because three feels balanced. Read `reference/design-principles.md` before
building, but the short version:

- **Vary the rhythm.** Two dense slides then one with six words on it. A deck
  that is evenly paced throughout is exhausting to sit through.
- **Let sentences be uneven.** Real writing has a four-word sentence next to a
  twenty-word one. Matched lengths read as generated.
- **Do not enumerate everything.** Not every group is a three-column grid. Some
  ideas are one sentence in the middle of an empty slide.
- **Avoid the tells.** Em dashes, "it's not X, it's Y", "leverage", "unlock",
  "at its core", heading-colon-subheading, and any sentence that could preface
  any deck on any subject.
- **Say the awkward thing.** Real presentations admit what is unfinished. That
  is what makes an audience trust the rest.
- **Titles are sentences, not labels.** "Two reasonable people. One permitted
  answer." beats "Problem Analysis".

---

## Files

```
SKILL.md                        this file
install.py                      copy into Scout, Agency and Cowork
reference/decompose.md          reading the spec, fixing bad extraction
reference/build.md              deckkit API, layout patterns, diagrams
reference/agents.md             architect brief and QA brief, verbatim
reference/design-principles.md  the long form on keeping it human
scripts/extract_design.py       template -> designspec.json
scripts/deckkit.py              spec-bound drawing library
scripts/check_plan.py           gate: plan.json against the word budget
scripts/render.py               pptx -> PNGs (PowerPoint COM, soffice fallback)
scripts/audit.py                built deck vs spec, deterministic checks
scripts/specsheet.py            designspec.json -> a visual one-page sheet
scripts/selftest.py             end-to-end regression test
```

---

## Dependencies

```bash
pip install python-pptx pillow
pip install matplotlib          # only if generating diagrams
```

Rendering needs **either** PowerPoint (Windows) **or** LibreOffice plus
`pdftoppm` or `pymupdf`. `render.py` tries them in order.

---

## Installing across runtimes

The skill is plain Python and markdown, so installing is a copy.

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

Verify an install end to end:

```bash
python scripts/selftest.py TEMPLATE.pptx
```

That runs extract, build, budget enforcement and audit, and prints
`SMOKE TEST PASSED`.

---

## Failure modes seen in the wild

| Symptom | Cause | Fix |
|---|---|---|
| Fonts right locally, wrong elsewhere | Built from blank `Presentation()` | Pass `template=` to `Deck` |
| Deck feels cramped though colours match | Word budget ignored | Re-run the architect with the budget as a hard limit |
| `PackageNotFoundError` | Deck open in PowerPoint | Work on a copy; `render.py` and `audit.py` already do |
| Every slide looks the same | Layout not varied | Alternate dark and light, two-column, full-bleed, stat, quote |
| QA finds nothing, deck still looks off | Builder ran its own QA | QA must be a separate agent with fresh eyes |
| Diagram overlaps a paragraph | Art grown without re-checking | Re-render after every geometry change |
| Text sits in the margin | Hardcoded coordinates | Use `d.M`, never a literal |
