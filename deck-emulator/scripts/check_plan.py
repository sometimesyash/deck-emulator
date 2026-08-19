"""Gate a content plan against the template's word budget.

Run between the content architect and the builder. Fixing prose is cheap.
Fixing prose after it has been poured into sixteen slides of geometry is not.

Usage:
    python check_plan.py plan.json designspec.json [--fix-hint]

Exit 1 if any block busts its ceiling or the deck runs wordier than the
template. Exit 0 otherwise.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from voice import (CAPS_INSTRUCTION, TERM_INSTRUCTION, caps_style,
                   is_big_statement, is_fragment, sentences, terminal_punct)

TOL_DENSITY = 1.35
FLOOR_DENSITY = 0.55


def words(text: str) -> int:
    return len([w for w in re.split(r"\s+", str(text).strip()) if w])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("plan")
    ap.add_argument("spec")
    ap.add_argument("--fix-hint", action="store_true",
                    help="print a suggested trim for each offending block")
    args = ap.parse_args()

    plan = json.loads(Path(args.plan).read_text(encoding="utf8"))
    spec = json.loads(Path(args.spec).read_text(encoding="utf8"))
    budget = spec["word_budget"]
    vrules = spec.get("voice_rules") or {}
    form = vrules.get("form_by_role") or {}
    bs_allowed = vrules.get("big_statement_allowed", False)
    banned_phrases = [p.lower() for p in (vrules.get("banned_phrases") or [])]
    banned_punct = vrules.get("banned_punctuation") or []

    if isinstance(plan, dict):
        plan = plan.get("slides", [])

    fails, warns = [], []
    per_slide = []
    bs_hits = []

    for slide in plan:
        n = slide.get("n", "?")
        total = 0
        for b in slide.get("blocks", []):
            role = b.get("role", "body")
            text = b.get("text", "")
            actual = words(text)
            total += actual

            claimed = b.get("words")
            if claimed is not None and abs(int(claimed) - actual) > 1:
                warns.append(f"slide {n} {role}: plan says {claimed} words, "
                             f"text is actually {actual}")

            # ---- voice conformance, checked before a single shape is drawn.
            #      This is the cheapest possible moment to catch it: prose is
            #      free to rewrite now and expensive to rewrite once it has
            #      been poured into geometry.
            f = form.get(role)
            if f and str(text).strip():
                want_cap = f["capitalisation"]
                got_cap = caps_style(text)
                if (want_cap in ("title", "upper", "sentence")
                        and got_cap != want_cap and actual >= 2):
                    warns.append(
                        f"slide {n} {role}: {CAPS_INSTRUCTION.get(got_cap, got_cap)}, "
                        f"template uses {CAPS_INSTRUCTION.get(want_cap, want_cap)} "
                        f"-> {text[:52]!r}")

                want_term = f["terminal_punctuation"]
                got_term = terminal_punct(text)
                if want_term == "none" and got_term == "full_stop":
                    warns.append(
                        f"slide {n} {role}: ends with a full stop, template "
                        f"blocks carry no terminal punctuation -> {text[:52]!r}")
                elif (want_term == "full_stop" and got_term == "none"
                      and actual >= 6):
                    warns.append(
                        f"slide {n} {role}: no full stop, template blocks end "
                        f"with one -> {text[:52]!r}")

                if f["fragment_rate"] >= 0.7 and actual >= 3:
                    sents = sentences(text)
                    if sents and not any(is_fragment(s) for s in sents):
                        warns.append(
                            f"slide {n} {role}: full sentence where the "
                            f"template writes noun phrases -> {text[:52]!r}")

            if not bs_allowed and is_big_statement(text):
                bs_hits.append(f"slide {n} {role}: {text[:64]!r}")

            low = str(text).lower()
            hit = [p for p in banned_phrases if p in low]
            if hit:
                fails.append(
                    f"slide {n} {role}: uses {', '.join(repr(h) for h in hit)}, "
                    f"absent from both the template and the writer. "
                    f"Say the specific thing instead.")
            if "em dashes" in banned_punct and "\u2014" in str(text):
                warns.append(f"slide {n} {role}: em dash, unused in the source")
            if "semicolons" in banned_punct and ";" in str(text):
                warns.append(f"slide {n} {role}: semicolon, unused in the source")

            spec_b = budget.get(role)
            if not spec_b:
                continue
            ceil = spec_b["ceiling_words"]
            if actual > ceil:
                msg = (f"slide {n} {role}: {actual} words, ceiling {ceil} "
                       f"(target {spec_b['target_words']})\n"
                       f"        {text[:90]!r}")
                if args.fix_hint:
                    keep = " ".join(str(text).split()[:spec_b["target_words"]])
                    msg += f"\n        try: {keep!r}"
                fails.append(msg)

        per_slide.append(total)
        if not slide.get("visual"):
            warns.append(f"slide {n}: no visual named. A slide with no visual "
                         f"is a bullet list. Cut it or merge it.")

    if bs_hits:
        fails.append(
            "STACKED-FRAGMENT DECLARATIVES, which the template never uses. "
            "This is the loudest signal that a machine wrote the deck. "
            "Rewrite each as one statement in the template's own shape:\n"
            + "\n".join(f"        {h}" for h in bs_hits[:8]))

    if per_slide:
        med = int(statistics.median(per_slide))
        t_med = spec["density"]["words_per_slide_median"]
        limit = t_med * TOL_DENSITY
        floor = t_med * FLOOR_DENSITY
        if med > limit:
            fails.append(
                f"DECK TOO WORDY: {med} words/slide median against the "
                f"template's {t_med} (ceiling {limit:.0f}). "
                f"Cut about {med - t_med} words per slide.")
        elif med < floor:
            fails.append(
                f"DECK TOO SPARSE: {med} words/slide median against the "
                f"template's {t_med} (floor {floor:.0f}). Under budget is "
                f"not automatically safe. This plan says far less per slide "
                f"than the design it copies, which reads as thin rather than "
                f"confident. Add about {t_med - med} words per slide of real "
                f"content, or merge slides so each carries a full idea.")
        elif med > t_med:
            warns.append(f"density {med} words/slide vs template {t_med}, "
                         f"inside tolerance but the template is tighter")

        barren = [(plan[i].get("n", i + 1), w) for i, w in enumerate(per_slide)
                  if w <= max(4, t_med * 0.15)]
        if barren:
            msg = ("near-empty slides: "
                   + ", ".join(f"s{n} ({w} words)" for n, w in barren[:6])
                   + ". A slide with four words on it is an empty slide, not "
                     "a restrained one. Give it a real idea or cut it.")
            (fails if len(barren) >= 2 else warns).append(msg)

        hottest = max(range(len(per_slide)), key=lambda i: per_slide[i])
        if per_slide[hottest] > spec["density"]["words_per_slide_max"]:
            warns.append(
                f"slide {plan[hottest].get('n', hottest + 1)} carries "
                f"{per_slide[hottest]} words, more than any template slide "
                f"({spec['density']['words_per_slide_max']})")

    # A rich template needs a plan that names a real visual on every slide.
    rich = ((spec.get("graphics") or {}).get("richness") or {})
    if rich.get("per_slide", 0) >= 1.5:
        weak = [s.get("n", "?") for s in plan
                if not str(s.get("visual", "")).strip()]
        if weak:
            fails.append(
                f"{len(weak)} slide(s) name no visual ({', '.join(str(w) for w in weak[:8])}), "
                f"against a template carrying {rich['per_slide']} visual "
                f"elements per slide. Name what carries each slide, or merge "
                f"it into one that has something.")

    for w in warns:
        print(f"  WARN {w}")
    for f in fails:
        print(f"  FAIL {f}")

    print()
    if per_slide:
        print(f"{len(per_slide)} slides, "
              f"{int(statistics.median(per_slide))} words/slide median, "
              f"template runs {spec['density']['words_per_slide_median']}")
    if fails:
        print(f"\nPLAN REJECTED: {len(fails)} blocking, {len(warns)} warnings")
        print("Send it back to the architect. Do not start building.")
        sys.exit(1)
    print(f"\nPLAN ACCEPTED with {len(warns)} warnings")


if __name__ == "__main__":
    main()
