"""One command: build, render, audit, and lay the whole deck out on one sheet.

Written after a correction loop that took thirty minutes of wall clock and
produced almost nothing. The pattern was: change one number, rebuild, render,
open a single slide, notice one defect, repeat. Each cycle cost a render of
the entire deck and revealed one fact.

Two things were wrong with that.

Rendering is the expensive step and it was being paid per defect rather than
per pass. And inspecting one slide at a time hides the defects that only show
up in comparison: a card taller on slide 7 than on slide 12, an eyebrow that
drifts, one slide half as full as its neighbours.

So this runs the whole chain once and returns everything at once, including a
contact sheet of every slide on a single image. Look at the sheet, list every
fix, apply them all, run it again. Two passes instead of twenty.

Usage:
    python iterate.py build.py designspec.json deck.pptx
    python iterate.py build.py designspec.json deck.pptx --uservoice uv.json
    python iterate.py --no-build designspec.json deck.pptx     # inspect only
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def run(cmd, cwd=None, timeout=900):
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd,
                       timeout=timeout)
    return r, time.time() - t0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("build", nargs="?", default=None,
                    help="the build script. Omit with --no-build.")
    ap.add_argument("spec")
    ap.add_argument("deck")
    ap.add_argument("--uservoice", default=None)
    ap.add_argument("--out", default=None,
                    help="render directory (default: <deck>_render)")
    ap.add_argument("--sheet", default=None,
                    help="contact sheet path (default: <deck>_sheet.png)")
    ap.add_argument("--no-build", action="store_true")
    ap.add_argument("--no-render", action="store_true",
                    help="audit only. Fast, but blind to anything visual.")
    ap.add_argument("--cols", type=int, default=4)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    deck = Path(args.deck).resolve()
    spec = Path(args.spec).resolve()
    out = Path(args.out) if args.out else deck.with_name(deck.stem + "_render")
    sheet = Path(args.sheet) if args.sheet else deck.with_name(deck.stem + "_sheet.png")

    print("=" * 68)

    # ---- 1. build
    if not args.no_build:
        if not args.build:
            print("Give a build script, or pass --no-build.")
            sys.exit(2)
        b = Path(args.build).resolve()
        r, dt = run([sys.executable, str(b)], cwd=str(b.parent))
        print(f"BUILD  {dt:5.1f}s  {'ok' if r.returncode == 0 else 'FAILED'}")
        if r.returncode != 0:
            print(r.stdout[-2000:])
            print(r.stderr[-2000:])
            sys.exit(1)
        for line in (r.stdout or "").strip().splitlines():
            print(f"       {line}")

    if not deck.exists():
        print(f"no deck at {deck}")
        sys.exit(1)

    # ---- 2. audit. Cheap, deterministic, and it often explains what you are
    #        about to see on the sheet.
    cmd = [sys.executable, str(HERE / "audit.py"), str(deck), str(spec)]
    if args.uservoice:
        cmd += ["--uservoice", str(Path(args.uservoice).resolve())]
    if args.strict:
        cmd += ["--strict"]
    r_audit, dt = run(cmd)
    print(f"AUDIT  {dt:5.1f}s  "
          f"{'PASSED' if r_audit.returncode == 0 else 'FAILED'}")

    # ---- 3. render and contact sheet
    n_slides = 0
    if not args.no_render:
        from render import render  # noqa: E402
        t0 = time.time()
        try:
            paths = render(deck, out)
            n_slides = len(paths)
            print(f"RENDER {time.time() - t0:5.1f}s  {n_slides} slides")
        except Exception as e:
            print(f"RENDER FAILED: {e}")
            paths = []
        if paths:
            from contactsheet import build_sheet  # noqa: E402
            t0 = time.time()
            try:
                p, grid = build_sheet(paths, sheet, cols=args.cols)
                print(f"SHEET  {time.time() - t0:5.1f}s  {grid} -> {p}")
            except Exception as e:
                print(f"SHEET FAILED: {e}")

    print("=" * 68)
    print(r_audit.stdout.rstrip())
    if r_audit.stderr.strip():
        print(r_audit.stderr.strip()[:800])

    print()
    if not args.no_render and n_slides:
        print(f"Look at {sheet} before changing anything.")
        print("List every defect across the whole deck, fix them together, "
              "then run this again.")
        print("Fixing one at a time costs a full render per defect and hides "
              "the ones that only show up side by side.")
    sys.exit(r_audit.returncode)


if __name__ == "__main__":
    main()
