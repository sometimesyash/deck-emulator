# deck-emulator

Build a new PowerPoint deck inside the design system of an existing one.

Give it a template you like and some source material. It reads the template's
fonts, palette, margins, type scale, motifs, word budget, **the way it writes**
and **the way it draws**, plans your content to fit, builds the deck, then
checks its own work with a script and a separate QA agent.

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
pip install python-docx      # optional, for voice profiling from .docx
```

Rendering needs PowerPoint (Windows) or LibreOffice plus `pdftoppm`.

### Optional: confirm the install

```bash
python scripts/selftest.py
```

Not part of building a deck. It generates its own synthetic template, so it
never touches your files, and runs the whole chain: extract, voice profiling,
the voice brief, both gates, budget and graphics enforcement, build and audit.
Prints `SMOKE TEST PASSED`.

Pass a `.pptx` to test against a real template instead. It works on a copy.

---

## Use

Just ask, in whichever runtime:

> "Build me a deck about the Q3 security review using
> `Downloads/Consulting Pitch Deck.pptx` as the design."

It also triggers on "make a deck in the style of this one", "use this
template", "apply our brand template to these notes", and similar.

To have it sound like you rather than like nobody in particular, point it at
some of your own writing first:

```bash
python scripts/voiceprint.py ~/decks ~/notes -o uservoice.json
```

---

## Why it exists

Most template emulation copies the font and the hex codes and still comes out
wrong. Three reasons, in order of how often they bite.

**Volume.** A designer who drew a title slot for two words balanced the
whitespace, the leading and the image against two words. Put nine words there
and the design is broken even though every colour is correct. Measured against
a hand-built deck from the same template: 83 words per slide against the
template's 58, titles averaging four words against two.

**Voice.** Version 1 of this skill told the writing agent that titles should be
arguable, and gave it an example: *"Two reasonable people. One permitted
answer."* That is the stacked-fragment declarative, the single most
recognisable signature of machine-written prose, and the skill was mandating
it. Measured on a real build: the template used the construction in **0%** of
blocks, the output in **31%**. It now measures the template's actual voice and
blends it with the writer's own, and blocks the construction unless the
template genuinely uses it.

**Graphics.** Version 1 saw picture bounding boxes and filled rectangles and
nothing else. So emulated decks inherited the palette and then invented their
own graphics: rounded cards with drop shadows over a hard-edged flat template.
It now extracts corner radii, stroke weights, rules, image treatment, depth and
native charts, and the drawing primitives bind to them.

---

## What it does

```
1  DECOMPOSE   extract_design.py   template.pptx -> designspec.json
                                   (fonts, palette, budget, voice, graphics)
2  VOICEPRINT  voiceprint.py       your prose    -> uservoice.json
   voicebrief.py                   both          -> voicebrief.md
3  ARCHITECT   content agent       source + spec + voice -> plan.json
   ...... gate: check_plan.py rejects wordy or off-voice plans ......
4  BUILD       your script + deckkit  plan -> deck.pptx
5  INSPECT     audit.py, then a QA agent on rendered slides
6  CORRECT     loop until a full pass finds nothing new
```

Two agents, deliberately in **separate contexts**. The one that writes the deck
never reviews it, because an author sees what they meant rather than what they
made. On a real build, self-review passed a slide that a fresh QA agent
immediately failed for a box overhanging its panel.

---

## Voice: measured, not prescribed

```
TEMPLATE -> FORM      capitalisation, terminal punctuation, sentence shape,
                      block length, whether stacked fragments occur at all
WRITER   -> REGISTER  rhythm, person, contractions, vocabulary, punctuation
```

**Form wins on conflict.** A register violation reads as a quirk. A form
violation reads as a broken template.

The uncomfortable corollary, stated plainly: if the template writes flat
noun-phrase labels like "The Problem" and "Business Model", the deck writes
flat noun-phrase labels. Do not improve them. The improvement is the tell.

Vocabulary and punctuation bans are derived, not fixed. A phrase is banned only
when it appears in neither the template nor your own writing, so a template
that genuinely says "leverage" keeps saying it.

Detail in `reference/voice.md`.

---

## Seeing what it read

```bash
python scripts/extract_design.py TEMPLATE.pptx -o spec.json
python scripts/specsheet.py spec.json -o sheet.png
```

`sheet.png` is a one-page visual of the extraction: canvas, typefaces, palette
swatches, the word budget as bars, density, the voice table with the
template's own headings quoted, the graphical language, and motifs. If the
sheet looks right, the emulation will be right.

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
reference/voice.md              how voice is measured and blended
reference/graphics.md           the graphical language, and how to apply it
reference/build.md              deckkit API, layout patterns, diagrams
reference/agents.md             the two agent briefs, verbatim
reference/design-principles.md  the long form
scripts/extract_design.py       template -> design spec
scripts/voice.py                voice measurement library
scripts/voiceprint.py           your prose -> voiceprint
scripts/voicebrief.py           spec + voiceprint -> the VOICE brief section
scripts/graphics.py             graphical language extraction
scripts/deckkit.py              drawing library bound to the spec
scripts/check_plan.py           word-budget and voice gate
scripts/render.py               pptx -> PNGs
scripts/audit.py                built deck vs spec
scripts/specsheet.py            spec -> visual sheet
scripts/fixture.py              synthetic template for the smoke test
scripts/selftest.py             optional end-to-end test
```

Built August 2026 by Yash Narain.
