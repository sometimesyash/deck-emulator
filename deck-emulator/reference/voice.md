# Voice

The part of an emulated deck that gives it away is not the colour and not the
layout. It is that the writing sounds like a machine produced it.

This is the reference for how the skill measures voice instead of prescribing
one.

---

## What went wrong in version 1

The skill told the writing agent, verbatim:

> Titles are sentences, not labels. "Two reasonable people. One permitted
> answer." beats "Problem Analysis". A title should be arguable.

That instruction appeared in three files, including the architect brief that
actually wrote the deck. It has two problems.

**It is one person's taste presented as a rule.** Whoever wrote the skill liked
aphoristic headings. Every deck the skill produced inherited that preference no
matter what the template did. Run it against a pitch template whose headings
are "The Problem", "Business Model", "Next Steps" and it would replace them
with epigrams. The colours matched and the deck still read as somebody else's.

**The exemplar is itself the tell.** "Two reasonable people. One permitted
answer." is the stacked-fragment declarative: two or three verbless pieces
joined by full stops for rhetorical weight. It is the single most recognisable
signature of generated prose. The skill was instructing agents to produce the
exact construction that makes a deck look machine-made.

Measured on a real deck this skill built: the template used the construction in
**0%** of blocks, the output used it in **31%**.

---

## What replaced it

Nothing is prescribed. Two corpora are measured and blended.

```
  TEMPLATE  ->  FORM
                capitalisation, terminal punctuation, sentence shape,
                block length, whether stacked fragments occur at all

  WRITER    ->  REGISTER
                rhythm, person, contractions, vocabulary, punctuation habit
```

**Precedence: form from the template, register from the writer. Form wins.**

A register violation reads as a quirk. A form violation reads as a broken
template. If the template writes Title Case labels with no full stop, the deck
writes Title Case labels with no full stop, whatever the writer's own habits
are. Within that constraint, the writer's rhythm and vocabulary take over.

---

## Stage 1a: profile the template

Runs automatically inside `extract_design.py`. Adds two blocks to the spec:

- `voice` — raw measurements, overall and per role, with verbatim exemplars
- `voice_rules` — the derived instructions, already in plain English

The summary prints:

```
VOICE (how the template actually writes)
  title     title     none        fragments 80%  2w median
  body      sentence  full_stop   fragments 29%  27w median
    title e.g. 'The Problem'
    title e.g. 'Our Approach'
  stacked-fragment declaratives 0% -> FORBIDDEN in the output
```

Read the exemplars. They are worth more than any of the statistics: an agent
shown six real headings matches them, an agent shown an adjective invents its
own reading of it.

---

## Stage 1b: profile the writer

```bash
python scripts/voiceprint.py SAMPLES... -o uservoice.json --name "Your Name"
```

`SAMPLES` may be files or folders, mixed: `.pptx`, `.docx`, `.txt`, `.md`.

**What to feed it.** Things the writer actually typed. Old decks, memos, long
emails, notes, blog drafts. Speaker notes in old decks are the single best
source, because they were written to be spoken and never designed.

**What not to feed it.** Anything written by a model. The script warns when
sentence-length variation is suspiciously low or when it finds phrases typical
of generated prose, because a voiceprint taken from machine output will teach
the deck to sound like machine output.

Under about 300 words the statistics are noise. The script says so and the
blend falls back to the template's own register.

`--name` is recorded for reference only. It is not written into any deck.

---

## Stage 1c: build the brief

```bash
python scripts/voicebrief.py designspec.json uservoice.json -o voicebrief.md
```

Deterministic. Emits the VOICE section to paste into the architect brief:

- a FORM table, one row per role
- verbatim exemplars to match
- the stacked-fragment ruling, permitted or banned, with the measured rate
- the REGISTER paragraph from the writer's prose
- punctuation and vocabulary bans, **derived** rather than assumed

`uservoice.json` is optional. Without it the brief is still correct, it simply
takes register from the template too, and says so.

---

## Derived bans, not fixed ones

Version 1 carried a fixed list: never use em dashes, never say "leverage",
never write heading-colon-subheading.

That is wrong whenever the template does those things. Banning a construction
the design uses moves the output *away* from the design.

So each candidate is measured in both corpora:

| template | writer | outcome |
|---|---|---|
| absent | absent | **banned** — it would be the agent's invention |
| present | either | **permitted**, and the brief says why |
| absent | present | **permitted** — it is the writer's own habit |

The same logic covers punctuation. If neither corpus contains a semicolon, the
brief bans semicolons. If the template is full of them, they stay.

---

## What is measured

Per role, and overall:

**Form**
- capitalisation: `upper` / `title` / `sentence` / `lower`, plus consistency
- terminal punctuation: full stop, question mark, none, and the mix
- fragment rate: verbless noun phrases against full clauses
- stacked-fragment rate: the construction described above
- sentential rate: full clause carrying terminal punctuation

**Register**
- words per sentence: mean, standard deviation, and the coefficient of
  variation. This last is the uniformity tell. Human prose sits around 0.5 to
  0.8. Generated prose clusters near 0.25, because every sentence comes out
  the same length.
- person: we / I / you / impersonal
- contractions per 100 words
- nominalisation rate, i.e. how abstract the register is
- punctuation rates per 100 words, mark by mark
- numeral style: `%` against "percent", digits against words
- lexicon: characteristic content words, type-token ratio

Everything is countable and dependency-free. No tagger, no model. The signals
that actually separate human prose from generated prose all happen to be
things you can count.

---

## Stage 4: voice drift

`audit.py` re-profiles the built deck and compares it. Blocking failures:

- stacked-fragment declaratives above the template's own rate
- phrases the reference corpora never use

Warnings:

- capitalisation or terminal punctuation diverging per role
- fragment rate off by more than 40 points
- sentence lengths too uniform against the reference
- person drifting from the writer's

`check_plan.py` runs the same checks on the plan, before anything is built.
That is the cheap moment to catch it: prose is free to rewrite before it has
been poured into geometry.

Pass `--uservoice uservoice.json` to both so register is judged against the
writer rather than the template.

---

## The one instruction that survived

Everything about "arguable titles" and "saying the awkward thing" is gone. It
was taste. One test survived, because it is about specificity rather than
style:

> Could this sentence appear unchanged in a deck about something else?
> If yes, it is filler. Replace it with the specific fact it stood in for.

That is not a house style. It applies whatever voice the template turns out to
have.
