# How to use deck-emulator

You have a presentation whose design works. You want a new deck, about
something else, that looks like the same person made it.

---

## The short version

Just ask. In Scout, Agency or Cowork:

> "Build me a deck about the Q3 security review using
> `Downloads/Consulting Pitch Deck.pptx` as the design."

The skill triggers on any request that supplies a reference `.pptx` and asks
for a new presentation. It will handle the rest and come back with questions
only where it needs your judgement.

Other phrasings that trigger it:

- "make a deck in the style of this one"
- "use this template for my talk on X"
- "here's a deck I like, build mine to match"
- "apply our brand template to these notes"

---

## What it actually does

```
1  DECOMPOSE   reads the template, writes designspec.json
2  ARCHITECT   an agent plans your content to the template's word budget
   ......... gate: rejects the plan if it runs long .........
3  BUILD       writes the .pptx on top of the template package
4  INSPECT     a script checks the numbers, then a second agent
               looks at pictures of every slide
5  CORRECT     fixes and re-checks until a full pass is clean
```

Two agents, deliberately in separate contexts. The one that writes the deck
never reviews it, because an author sees what they meant rather than what they
made.

---

## The idea it is built around

Most template emulation copies the font and the hex codes and still feels
wrong. The reason is almost never colour, it is **volume**.

A designer who drew a title slot for two words balanced the whitespace, the
leading and the image against two words. Put nine words there and the design is
broken even though every colour is correct.

So the skill measures how many words each region was drawn to hold, and treats
that as a hard limit.

**Your pitch deck template, measured:**

| Region | Target | Ceiling |
|---|---|---|
| title | 2 words | 3 |
| subhead | 2 words | 3 |
| body | 28 words | 34 |

Whole deck: 58 words per slide.

For comparison, the halfway presentation we built by hand came out at **77
words per slide, with titles averaging 4**. Every typeface and colour matched
the template. It still read as busier than the original. That gap is what the
skill now catches automatically.

---

## Seeing what it read

```bash
cd ~/.scout/skills/deck-emulator/scripts
python extract_design.py YOUR_TEMPLATE.pptx -o spec.json
python specsheet.py spec.json -o specsheet.png
```

`specsheet.png` is a one-page visual of everything it extracted: canvas,
typefaces, palette, word budget, density, motifs. If that sheet looks right,
the emulation will be right. `deck-emulator-example.png` in this folder is the
sheet for your pitch deck template.

---

## Running the pieces by hand

You never need to, but each stage is a normal command.

```bash
# 1. decompose
python extract_design.py TEMPLATE.pptx -o spec.json

# 2. gate a content plan before building anything
python check_plan.py plan.json spec.json

# 3. build (your script imports deckkit)
python build.py

# 4. check
python audit.py out.pptx spec.json
python render.py out.pptx -o render/
```

`audit.py` exits non-zero on anything blocking, so it drops straight into a
build pipeline.

---

## The one thing to watch

If the spec sheet says **FONTS EMBEDDED**, the template carries its typefaces
inside the file. The deck must then be built on top of the template package.

Get this wrong and the deck looks perfect on your machine and wrong on
everyone else's, because PowerPoint quietly substitutes a fallback face. It is
the kind of bug you only find in the room.

Your pitch deck template embeds three faces, and neither Cy Grotesk nor Open
Sans is installed on this machine. The skill checks for this and refuses to
build the wrong way.

---

## Where it is installed

| Runtime | Path |
|---|---|
| Scout | `~/.scout/skills/deck-emulator` |
| Scout (local) | `~/.scout/m-skills/deck-emulator` |
| Agency / Copilot CLI | `~/.copilot/skills/deck-emulator` |
| Cowork | `~/.cowork/skills/deck-emulator` |

To reinstall after edits:

```bash
cd ~/.scout/skills/deck-emulator
python install.py --all
```

To confirm an install works end to end:

```bash
python scripts/selftest.py TEMPLATE.pptx
```

It runs extract, build, budget enforcement and audit, and prints
`SMOKE TEST PASSED`.

---

## Requirements

```bash
pip install python-pptx pillow matplotlib
```

Rendering needs PowerPoint (Windows) or LibreOffice plus `pdftoppm`. You have
PowerPoint, so nothing further is needed.
