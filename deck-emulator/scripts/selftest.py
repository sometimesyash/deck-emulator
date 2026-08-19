"""OPTIONAL end-to-end smoke test for the deck-emulator skill.

This is not part of building a deck. Skip it entirely for normal use.

Run it when:
  * installing the skill for the first time
  * upgrading it
  * after editing anything in scripts/

With no argument it generates its own synthetic template via fixture.py, so it
never needs one of the user's own decks and never writes to one.

    python selftest.py                  # synthetic fixture
    python selftest.py TEMPLATE.pptx    # against a real template (read only)
    python selftest.py --keep           # leave the artefacts on disk

Exits 0 and prints SMOKE TEST PASSED when the whole chain works.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from deckkit import BudgetError, Deck, GraphicsError  # noqa: E402

SAMPLE_PROSE = """
I spent most of last week reading retention policies. They are not written for
the people who have to follow them.

Here is the thing that surprised me. Every officer I spoke to wanted to get
this right. None of them had a way to check whether they were. That gap is not
a training problem, it is a tooling problem, and we have been calling it the
wrong name for years.

We built a first pass in three days. It is rough. It answers one question well
and about six questions badly, which is roughly the right ratio at this stage.

The pilot starts in September if the sharing agreement lands. If it does not
land we will run on synthetic records instead and lose some of the value but
none of the learning.
"""

# The construction the skill used to recommend and now forbids. The gate must
# reject it, and this deck fixture has a 0% rate of it, so a regression here
# means the detector or the gate has broken.
BAD_PLAN = [
    {"n": 1, "purpose": "open", "layout": "title", "tone": "dark",
     "visual": "filled band",
     "blocks": [{"role": "title",
                 "text": "Two reasonable people. One permitted answer.",
                 "words": 6}]},
    {"n": 2, "purpose": "problem", "layout": "two-column", "tone": "light",
     "visual": "bar chart",
     "blocks": [{"role": "body",
                 "text": "We leverage a holistic approach to unlock seamless "
                         "compliance at its core.", "words": 13}]},
]

GOOD_PLAN = [
    {"n": 1, "purpose": "open", "layout": "title", "tone": "dark",
     "visual": "filled band",
     "blocks": [{"role": "title", "text": "The Problem", "words": 2},
                {"role": "body",
                 "text": "Councils hold more data about residents than any "
                         "other public body. Most of it was collected for one "
                         "purpose and is now used for another.", "words": 25}]},
    {"n": 2, "purpose": "finding", "layout": "two-column", "tone": "light",
     "visual": "bar chart",
     "blocks": [{"role": "title", "text": "What We Found", "words": 3},
                {"role": "body",
                 "text": "Four of the fourteen officers had read the retention "
                         "policy. None could name the lawful basis for the "
                         "system they used every day.", "words": 25}]},
]

# A plan that busts no ceiling and says almost nothing. This passed every
# check in the previous version and produced a deck of near-empty slides.
SPARSE_PLAN = [
    {"n": n, "purpose": "x", "layout": "title", "tone": "light",
     "visual": "filled band",
     "blocks": [{"role": "title", "text": "Tech Local", "words": 2},
                {"role": "body", "text": "Grassroots support.", "words": 2}]}
    for n in range(1, 5)
]

PASS, FAIL = "  ok  ", "  FAIL"
problems: list[str] = []


def step(n, title):
    print(f"\n{n}. {title}")


def check(cond, ok_msg, fail_msg):
    if cond:
        print(f"{PASS} {ok_msg}")
    else:
        print(f"{FAIL} {fail_msg}")
        problems.append(fail_msg)
    return cond


def run(script, *args, expect=0):
    r = subprocess.run([sys.executable, str(HERE / script), *map(str, args)],
                       capture_output=True, text=True)
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("template", nargs="?", default=None,
                    help="a .pptx to test against. Omit to use the synthetic "
                         "fixture, which is the safer default.")
    ap.add_argument("--keep", action="store_true",
                    help="leave the working directory on disk")
    args = ap.parse_args()

    work = Path(tempfile.mkdtemp(prefix="de-smoke-"))
    spec = work / "designspec.json"

    step(1, "template")
    if args.template:
        tpl = Path(args.template).resolve()
        if not tpl.exists():
            print(f"{FAIL} {tpl} not found")
            sys.exit(2)
        # Never work on the user's original: an open deck holds a lock, and a
        # test has no business touching source material.
        safe = work / tpl.name
        shutil.copy2(tpl, safe)
        tpl = safe
        print(f"{PASS} copied {Path(args.template).name}, working on the copy")
    else:
        tpl = work / "fixture.pptx"
        r = run("fixture.py", "-o", tpl)
        if not check(r.returncode == 0 and tpl.exists(),
                     "synthetic fixture built", f"fixture.py failed: {r.stderr[:300]}"):
            sys.exit(1)

    step(2, "extract")
    r = run("extract_design.py", tpl, "-o", spec)
    if not check(r.returncode == 0 and spec.exists(),
                 "designspec written", f"extract failed: {r.stderr[:400]}"):
        sys.exit(1)
    S = json.loads(spec.read_text(encoding="utf8"))
    check("voice" in S and S["voice"].get("by_role"),
          f"voice profiled for {len(S.get('voice', {}).get('by_role', {}))} roles",
          "no voice block in the spec")
    check("graphics" in S and S["graphics"].get("corners"),
          f"graphics profiled: {S.get('graphics', {}).get('corners', {}).get('style')} corners",
          "no graphics block in the spec")
    check(bool(S.get("voice_rules", {}).get("rules")),
          f"{len(S.get('voice_rules', {}).get('rules', []))} voice rules derived",
          "no derived voice rules")
    body = S["word_budget"].get("body")
    if body:
        check(body["target_words"] >= 3,
              f"body budget {body['target_words']}w looks like prose",
              f"body budget is {body['target_words']}w, roles are misclassified")

    step(3, "voiceprint and brief")
    sample = work / "sample.md"
    sample.write_text(SAMPLE_PROSE, encoding="utf8")
    uv = work / "uservoice.json"
    r = run("voiceprint.py", sample, "-o", uv)
    check(r.returncode == 0 and uv.exists(), "voiceprint written",
          f"voiceprint failed: {r.stderr[:300]}")
    brief = work / "voicebrief.md"
    r = run("voicebrief.py", spec, uv, "-o", brief)
    text = brief.read_text(encoding="utf8") if brief.exists() else ""
    check(r.returncode == 0 and "FORM, from the template" in text,
          "voice brief generated", f"voicebrief failed: {r.stderr[:300]}")
    if not S["voice_rules"]["big_statement_allowed"]:
        check("BANNED: the stacked-fragment declarative" in text,
              "stacked-fragment construction banned in the brief",
              "brief does not ban the stacked-fragment construction")

    step(4, "plan gate")
    bad = work / "bad.json"
    bad.write_text(json.dumps(BAD_PLAN), encoding="utf8")
    r = run("check_plan.py", bad, spec)
    check(r.returncode != 0, "AI-flavoured plan rejected",
          "gate ACCEPTED a plan full of machine tells")
    if not S["voice_rules"]["big_statement_allowed"]:
        check("STACKED-FRAGMENT" in r.stdout,
              "stacked-fragment declarative named as the reason",
              "gate rejected but not for the stacked-fragment construction")
    check("leverage" in r.stdout or "unlock" in r.stdout,
          "derived vocabulary ban fired",
          "banned vocabulary not caught")

    good = work / "good.json"
    good.write_text(json.dumps(GOOD_PLAN), encoding="utf8")
    r = run("check_plan.py", good, spec)
    check(r.returncode == 0, "on-voice plan accepted",
          f"gate REJECTED a conforming plan:\n{r.stdout[:500]}")

    sparse = work / "sparse.json"
    sparse.write_text(json.dumps(SPARSE_PLAN), encoding="utf8")
    r = run("check_plan.py", sparse, spec)
    check(r.returncode != 0 and "TOO SPARSE" in r.stdout,
          "near-empty plan rejected by the density floor",
          "gate ACCEPTED a plan of near-empty slides. The floor is the fix "
          "for a builder optimising toward silence.")

    step(4.5, "richness measured")
    rich = (S.get("graphics") or {}).get("richness") or {}
    check(rich.get("per_slide", 0) > 0,
          f"template richness {rich.get('per_slide')} elements/slide",
          "no richness measured, so a bare emulation cannot be caught")
    rl = S["graphics"]["rules"]
    check(rl["count"] == 0 or rl.get("median_length_frac", 0) >= 0.4,
          f"rule detection sane: {rl['count']} rules, "
          f"{rl.get('accent_bars', 0)} accent bars",
          f"short decorative bars counted as rules ({rl['count']} at "
          f"{rl.get('median_length_frac')} span), which licenses accent "
          f"lines under headings")

    step(5, "build")
    d = Deck(spec, template=tpl)
    print(f"       canvas {d.W}x{d.H}  margin {d.M}  head {d.head_face!r}")
    print(f"       corners {d.corner_style}  flat={d.flat}")

    # The fixture carries a rule and a filled panel on every slide, so a
    # conforming build has to as well. Writing this deliberately: the first
    # version of this test built two nearly bare slides and the new richness
    # check failed it, correctly.
    s = d.slide(dark=True)
    d.label(s, "smoke test", d.M, d.H * 0.3)
    d.title(s, "The Problem", y=d.H * 0.4, dark=True)
    d.body(s, "Councils hold more data about residents than any other public "
              "body. Most of it was collected for one purpose and is now used "
              "for another.", d.M, d.H * 0.62, d.W * 0.62, dark=True)
    d.shape(s, d.W * 0.7, d.H * 0.36, d.W * 0.22, d.H * 0.34, fill=d.tint)
    d.rule(s, d.H * 0.28)

    s = d.slide()
    d.title(s, "What We Found")
    d.body(s, "Four of the fourteen officers had read the retention policy. "
              "None could name the lawful basis for the system they used "
              "every day.", d.M, d.H * 0.42, d.W * 0.5)
    d.shape(s, d.M, d.H * 0.78, d.W * 0.3, 0.6, fill=d.tint)
    d.shape(s, d.W * 0.58, d.H * 0.4, d.W * 0.34, d.H * 0.3, fill=d.tint)
    d.stat(s, "29%", "had read it", d.W * 0.6, d.H * 0.45, w=d.W * 0.3)
    d.rule(s, d.H * 0.28)

    print("       budget enforcement:", end=" ")
    try:
        d.title(s, "This title is deliberately far too long for any template "
                   "budget to accept under any circumstances at all")
        print("NOT RAISED")
        problems.append("BudgetError not raised on an over-long title")
    except BudgetError:
        print("BudgetError raised as expected")

    print("       graphics enforcement:", end=" ")
    if d.corner_style == "square":
        try:
            d.shape(s, 1, 1, 1, 1, fill=d.tint, prst="roundRect")
            print("NOT RAISED")
            problems.append("GraphicsError not raised on an off-system corner")
        except GraphicsError:
            print("GraphicsError raised as expected")
    else:
        print("skipped, template is rounded")

    out = work / "smoke.pptx"
    d.save(out)
    check(out.exists() and out.stat().st_size > 0, f"deck written, "
          f"{out.stat().st_size // 1024} KB", "deck not written")
    print("      " + d.report().replace("\n", "\n       "))

    step(6, "audit")
    r = run("audit.py", out, spec, "--uservoice", uv)
    print("       " + (r.stdout.strip() or "(no output)").replace("\n", "\n       "))
    if r.stderr.strip():
        print("       stderr: " + r.stderr.strip()[:400])
    check(r.returncode == 0, "audit passed",
          "audit reported blocking failures on a deliberately conforming deck")

    step(7, "audit catches a bad deck")
    # A deck that busts nothing and says nothing, with scaffolding left in.
    # Every one of these passed the previous audit.
    bad_pptx = work / "bad.pptx"
    d2 = Deck(spec, template=tpl, enforce=False)
    for i in range(4):
        s2 = d2.slide()
        d2.title(s2, "Tech Local")
        d2.body(s2, "Grassroots support.", d2.M, d2.H * 0.5, d2.W * 0.4)
    s2 = d2.slide()
    d2.photo_slot(s2, d2.M, d2.H * 0.3, d2.W * 0.3, d2.H * 0.4)
    d2.save(bad_pptx)

    r = run("audit.py", bad_pptx, spec)
    out_t = r.stdout
    check(r.returncode != 0, "bare deck rejected",
          "audit PASSED a deck of near-empty slides with a placeholder in it")
    check("TOO SPARSE" in out_t, "density floor fired",
          "density floor did not fire on a deck at a fraction of the budget")
    check("PLACEHOLDER" in out_t, "placeholder detection fired",
          "a PHOTO placeholder survived into a build unreported")

    r = run("audit.py", bad_pptx, spec, "--lenient")
    check(r.returncode == 0 and "lenient" in r.stdout,
          "--lenient downgrades failures for work in progress",
          "--lenient did not behave as an escape hatch")

    print()
    if args.keep:
        print(f"artefacts kept in {work}")
    else:
        shutil.rmtree(work, ignore_errors=True)

    if problems:
        print(f"SMOKE TEST FAILED: {len(problems)} problem(s)")
        for p in problems:
            print(f"  - {p}")
        sys.exit(1)
    print("SMOKE TEST PASSED")


if __name__ == "__main__":
    main()
