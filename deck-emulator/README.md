# deck-emulator

Build a new PowerPoint deck inside the design system of an existing one.

Give it a template you like and some source material. It reads the template's
fonts, palette, margins, type scale, motifs and word budget, plans your content
to fit, builds the deck, then checks its own work with a script and a separate
QA agent.

Works on **Scout**, **Agency** and **Cowork**. Plain Python and markdown, so it
does not depend on any one runtime's tools.

---

## Install

Unzip somewhere, then:

```bash
cd deck-emulator
python install.py --list     # see which runtimes are on this machine
python install.py            # install into each one found
python install.py --all      # create the directories too
```

| Runtime | Path |
|---|---|
| Scout | `~/.scout/skills/deck-emulator` |
| Scout (local skills) | `~/.scout/m-skills/deck-emulator` |
| Agency / Copilot CLI | `~/.copilot/skills/deck-emulator` |
| Cowork | `~/.cowork/skills/deck-emulator` |

Restart the agent, or ask it to list skills, to pick it up.

Requirements:

```bash
pip install python-pptx pillow matplotlib
```

Rendering needs PowerPoint (Windows) or LibreOffice plus `pdftoppm`.

Confirm the install works end to end:

```bash
python scripts/selftest.py SOME_TEMPLATE.pptx
```

It runs extract, build, budget enforcement and audit, and should print
`SMOKE TEST PASSED`.

---

## Use

Just ask, in whichever runtime:

> "Build me a deck about the Q3 security review using
> `Downloads/Consulting Pitch Deck.pptx` as the design."

It also triggers on "make a deck in the style of this one", "use this
template", "apply our brand template to these notes", and similar.

---

## Why it exists

Most template emulation copies the font and the hex codes and still comes out
wrong. The reason is almost never colour, it is **volume**.

A designer who drew a title slot for two words balanced the whitespace, the
leading and the image against two words. Put nine words there and the design is
broken even though every colour is correct.

So the skill measures how many words each region was drawn to hold, and treats
that as a hard limit. Running it against a deck built by hand from the same
template: 83 words per slide against the template's 58, titles averaging four
words against two. Every typeface and colour matched. It still read as busier
than the original.

---

## What it does

```
1  DECOMPOSE   extract_design.py     template.pptx -> designspec.json
2  ARCHITECT   content agent         source + spec -> plan.json
   ............ gate: check_plan.py rejects a wordy plan ............
3  BUILD       your script + deckkit  plan -> deck.pptx
4  INSPECT     audit.py, then a QA agent on rendered slides
5  CORRECT     loop until a full pass finds nothing new
```

Two agents, deliberately in **separate contexts**. The one that writes the deck
never reviews it, because an author sees what they meant rather than what they
made. On a real build, self-review passed a slide that a fresh QA agent
immediately failed for a box overhanging its panel.

---

## Seeing what it read

```bash
python scripts/extract_design.py TEMPLATE.pptx -o spec.json
python scripts/specsheet.py spec.json -o sheet.png
```

`sheet.png` is a one-page visual of the extraction: canvas, typefaces, palette
swatches, the word budget as bars, density, motifs. If the sheet looks right,
the emulation will be right.

---

## The one thing to watch

If the spec says **FONTS EMBEDDED**, the template carries its typefaces inside
the file and the deck must be built on top of the template package. Get this
wrong and it looks perfect on your machine and wrong on everyone else's,
because PowerPoint quietly substitutes a fallback face.

`deckkit.Deck` handles this when you pass `template=`, and refuses to build
without it.

---

## Contents

```
SKILL.md                        what the agent reads
install.py                      cross-runtime install
reference/decompose.md          reading the spec, fixing bad extraction
reference/build.md              deckkit API, layout patterns, diagrams
reference/agents.md             the two agent briefs, verbatim
reference/design-principles.md  the long form, including keeping it human
scripts/extract_design.py       template -> design spec
scripts/deckkit.py              drawing library bound to the spec
scripts/check_plan.py           word-budget gate
scripts/render.py               pptx -> PNGs
scripts/audit.py                built deck vs spec
scripts/specsheet.py            spec -> visual sheet
scripts/selftest.py             end-to-end test
```

Built August 2026 by Yash Narain.
