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

TOL_DENSITY = 1.35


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

    if isinstance(plan, dict):
        plan = plan.get("slides", [])

    fails, warns = [], []
    per_slide = []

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

    if per_slide:
        med = int(statistics.median(per_slide))
        t_med = spec["density"]["words_per_slide_median"]
        limit = t_med * TOL_DENSITY
        if med > limit:
            fails.append(
                f"DECK TOO WORDY: {med} words/slide median against the "
                f"template's {t_med} (ceiling {limit:.0f}). "
                f"Cut about {med - t_med} words per slide.")
        elif med > t_med:
            warns.append(f"density {med} words/slide vs template {t_med}, "
                         f"inside tolerance but the template is tighter")
        hottest = max(range(len(per_slide)), key=lambda i: per_slide[i])
        if per_slide[hottest] > spec["density"]["words_per_slide_max"]:
            warns.append(
                f"slide {plan[hottest].get('n', hottest + 1)} carries "
                f"{per_slide[hottest]} words, more than any template slide "
                f"({spec['density']['words_per_slide_max']})")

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
