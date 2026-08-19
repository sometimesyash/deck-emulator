"""End-to-end smoke test for the deck-emulator skill.

Proves the whole chain: extract -> build with deckkit -> audit.
Run from the scripts directory with a template path.

    python _smoke.py TEMPLATE.pptx
"""
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from deckkit import Deck, BudgetError  # noqa: E402

HERE = Path(__file__).parent
tpl = Path(sys.argv[1]).resolve()
work = Path(tempfile.mkdtemp(prefix="de-smoke-"))
spec = work / "designspec.json"
out = work / "smoke.pptx"

print("1. extract")
subprocess.run([sys.executable, str(HERE / "extract_design.py"), str(tpl),
                "-o", str(spec)], check=True)

print("\n2. build")
d = Deck(spec, template=tpl)
print(f"   canvas {d.W}x{d.H}  margin {d.M}  head {d.head_face!r}")

s = d.slide(dark=True)
d.label(s, "smoke test", d.M, 2.3)
d.title(s, "Whose Privacy?", y=2.9, size=78, dark=True)
d.body(s, "A short opening line, well inside budget.", d.M, 7.6, 9.0, dark=True)

s = d.slide()
d.label(s, "the gap", d.M, 1.32)
d.title(s, "Two reasonable people.", w=9.0)
d.body(s, "Your agent explains why you missed a deadline. It knows you were "
          "caring for a sick parent.", d.M, 4.6, 8.0)
d.rect(s, d.M, 7.0, 8.0, 1.1, fill=d.tint)
d.stat(s, "32.9%", "leak rate", d.M + 10.0, 4.6)

print("   budget enforcement:", end=" ")
try:
    d.title(s, "This title is deliberately far too long for the template")
    print("FAILED to raise")
    sys.exit(1)
except BudgetError:
    print("raised as expected")

d.save(out)
print("  ", d.report().replace("\n", "\n   "))

print("\n3. audit")
r = subprocess.run([sys.executable, str(HERE / "audit.py"), str(out),
                    str(spec)], capture_output=True, text=True)
print(r.stdout.strip())
if r.stderr.strip():
    print("stderr:", r.stderr.strip()[:400])

print(f"\nartefacts in {work}")
print("SMOKE TEST PASSED" if r.returncode == 0 else "SMOKE TEST: audit failed")
sys.exit(r.returncode)
