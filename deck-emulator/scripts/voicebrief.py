"""Generate the VOICE section of the architect brief.

Deterministic on purpose. The whole failure this fixes was an agent being told
in prose how to write, in words chosen by whoever wrote the skill. Those words
described one person's taste and every deck inherited it.

Here the instructions are computed from two measured corpora, so they describe
the template and the writer rather than the skill author.

    template  ->  FORM      capitalisation, terminal punctuation, block length,
                            whether stacked fragments are permitted at all
    writer    ->  REGISTER  rhythm, person, contractions, vocabulary,
                            punctuation habit

Form wins on conflict. A register violation reads as a quirk. A form violation
reads as a broken template.

Usage:
    python voicebrief.py designspec.json [uservoice.json] [-o voicebrief.md]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from voice import CAPS_INSTRUCTION, TERM_INSTRUCTION, derive_rules

ROLES = ("title", "subhead", "body", "label", "stat", "caption")

# Short forms for the table. The long forms read better in a sentence, but
# in a fixed-width column they wrap and the table stops being scannable.
CAPS_SHORT = {"upper": "ALL CAPS", "title": "Title Case",
              "sentence": "Sentence case", "lower": "all lowercase",
              "none": "mixed"}
TERM_SHORT = {"full_stop": "full stop", "question": "question mark",
              "exclamation": "exclamation", "colon": "colon",
              "ellipsis": "ellipsis", "none": "nothing"}


def render(spec: dict, user: dict | None) -> str:
    tv = spec.get("voice") or {}
    uv = (user or {}).get("overall")
    rules = derive_rules(tv, user)
    L: list[str] = []

    L.append("VOICE. Measured, not prescribed.")
    L.append("")
    L.append("These instructions were computed from the template itself and "
             "from the writer's own prose. They are not house style. Where "
             "they contradict your instincts about good deck writing, follow "
             "them anyway: the instincts are what make decks sound generated.")
    L.append("")
    L.append("PRECEDENCE: " + rules["precedence"])
    L.append("")

    L.append("FORM, from the template. Non-negotiable.")
    L.append("")
    form = rules["form_by_role"]
    if form:
        L.append(f"{'role':<9} {'capitalisation':<15} {'ends with':<15} "
                 f"{'shape':<15} median")
        L.append("-" * 62)
        for role in ROLES:
            f = form.get(role)
            if not f:
                continue
            shape = ("noun phrases" if f["fragment_rate"] >= 0.5
                     else "full sentences")
            L.append(f"{role:<9} "
                     f"{CAPS_SHORT.get(f['capitalisation'], '?'):<15} "
                     f"{TERM_SHORT.get(f['terminal_punctuation'], '?'):<15} "
                     f"{shape:<15} {f['words_median']}w")
        L.append("")
        L.append("  'ends with' is the final character of the block. "
                 "'nothing' means no full stop: adding one is a visible "
                 "departure from the design.")
        L.append("")

    # Real strings beat any description. An agent shown six actual headings
    # matches them; an agent shown an adjective invents its own reading of it.
    L.append("WRITE LIKE THESE. Verbatim from the template. Match their "
             "grammar, length and punctuation, not their subject.")
    L.append("")
    for role in ROLES:
        f = form.get(role)
        if not f or not f.get("exemplars"):
            continue
        L.append(f"  {role}:")
        for ex in f["exemplars"][:6]:
            L.append(f"    {ex!r}")
    L.append("")

    if rules["big_statement_allowed"]:
        L.append(f"STACKED FRAGMENTS: the template uses the short "
                 f"two-part declarative in "
                 f"{rules['template_big_statement_rate']:.0%} of blocks, so it "
                 f"is permitted. Do not exceed that rate.")
    else:
        L.append("BANNED: the stacked-fragment declarative.")
        L.append("")
        L.append("  This is the shape: \"Two reasonable people. One permitted")
        L.append("  answer.\" Two or three verbless pieces stacked with full")
        L.append("  stops for rhetorical weight.")
        L.append("")
        L.append("  The template does not do this anywhere. It is the single")
        L.append("  loudest signal that a machine wrote the deck. Do not write")
        L.append("  it in titles, subheads, openers or closers. State the idea")
        L.append("  once, in the shape the template uses.")
    L.append("")

    if uv:
        r, reg, pun = uv["rhythm"], uv["register"], uv["punctuation_per_100w"]
        name = (user or {}).get("name")
        L.append(f"REGISTER, measured from {name + chr(39) + 's' if name else 'the'} own writing"
                 + ("" if (user or {}).get("usable") else
                    " (THIN SAMPLE: treat as a hint, and lean on the template)"))
        L.append("")
        L.append(f"  Sentences average {r['words_per_sentence_mean']} words, "
                 f"spread {r['words_per_sentence_stdev']}, range "
                 f"{r['words_per_sentence_range']}.")
        L.append(f"  Length variation is {r['length_variation']}. Reproduce the "
                 f"spread, not just the average: matched sentence lengths are "
                 f"what read as generated.")
        L.append("  " + {"first_plural": "Writes as 'we'.",
                         "first_singular": "Writes as 'I'.",
                         "second": "Addresses the reader as 'you'.",
                         "impersonal": "Impersonal. Avoid pronouns."}
                 .get(reg["person"], "Impersonal."))
        L.append(f"  Contractions {reg['contractions_per_100w']} per 100 words: "
                 + ("use them" if reg["contractions_per_100w"] >= 1.0
                    else "spell words out"))
        L.append(f"  Abstraction {reg['nominalisation_per_100w']} "
                 f"nominalisations per 100 words: "
                 + ("matches an abstract register"
                    if reg["nominalisation_per_100w"] >= 6
                    else "concrete, so avoid -tion and -ment nouns"))
        live = ", ".join(f"{k} {v}" for k, v in
                         sorted(pun.items(), key=lambda kv: -kv[1])[:5] if v)
        if live:
            L.append(f"  Punctuation habit per 100 words: {live}")
        vocab = uv["lexicon"]["top_content_words"][:14]
        if vocab:
            L.append(f"  Characteristic words: {', '.join(vocab)}")
        L.append("")
        if (user or {}).get("exemplars"):
            L.append("  Sentences the writer actually wrote. Match this voice:")
            for ex in user["exemplars"][:5]:
                L.append(f"    {ex[:150]!r}")
            L.append("")
        for n in (user or {}).get("notes", []):
            L.append(f"  NOTE {n}")
        if (user or {}).get("notes"):
            L.append("")
    else:
        L.append("REGISTER: no writer voiceprint supplied, so register falls "
                 "back to the template's own. Run voiceprint.py over the "
                 "writer's prior decks or documents for a better result.")
        L.append("")

    if rules["banned_punctuation"]:
        L.append("NEVER USE: " + ", ".join(rules["banned_punctuation"])
                 + ". Neither corpus contains them, so they would be your "
                   "invention, not the design's.")
    allowed = [k for k, v in
               ((tv.get("overall") or {}).get("punctuation_per_100w") or {}).items() if v]
    if allowed:
        L.append("PERMITTED because the template uses them: "
                 + ", ".join(allowed) + ".")
    L.append("")

    banned = rules["banned_phrases"]
    if banned:
        L.append("BANNED VOCABULARY. Absent from both the template and the "
                 "writer, so using them would import a register neither owns:")
        L.append("  " + ", ".join(f'"{p}"' for p in banned[:34]))
        L.append("")
    used = set((tv.get("overall") or {}).get("machine_tells") or {})
    if used:
        L.append("Allowed despite being common in generated prose, because "
                 "the template genuinely uses them: "
                 + ", ".join(sorted(used)) + ".")
        L.append("")

    L.append("THE TEST BEFORE YOU RETURN")
    L.append("")
    L.append("  For every block, ask: could this sentence appear unchanged in "
             "a deck about something else? If yes it is filler. Replace it "
             "with the specific fact it was standing in for.")
    L.append("  Then check each title against the FORM table above, "
             "character by character. Capitalisation and final punctuation "
             "are the two things a reader notices without knowing they "
             "noticed.")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("spec")
    ap.add_argument("uservoice", nargs="?", default=None)
    ap.add_argument("-o", "--out", default=None)
    args = ap.parse_args()

    spec = json.loads(Path(args.spec).read_text(encoding="utf8"))
    if "voice" not in spec:
        print("This designspec has no voice block. Re-run extract_design.py; "
              "it is from an older version of the skill.")
        sys.exit(1)
    user = (json.loads(Path(args.uservoice).read_text(encoding="utf8"))
            if args.uservoice else None)

    text = render(spec, user)
    if args.out:
        Path(args.out).write_text(text, encoding="utf8")
        print(text)
        print(f"\nwrote {args.out}")
    else:
        print(text)


if __name__ == "__main__":
    main()
