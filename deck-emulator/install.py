"""Install deck-emulator into whichever agent runtimes are present.

Scout, Agency and Cowork each look for skills in their own directory. The
skill itself is runtime-agnostic (plain Python plus markdown), so installing
is a copy.

    python install.py            # install into every runtime found
    python install.py --list     # show what would happen
    python install.py --target C:\\path\\to\\skills
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent
NAME = SKILL.name

TARGETS = {
    "Scout (bundled)": Path.home() / ".scout" / "skills",
    "Scout (local)": Path.home() / ".scout" / "m-skills",
    "Agency / Copilot CLI": Path.home() / ".copilot" / "skills",
    "Cowork": Path.home() / ".cowork" / "skills",
}

IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "install.py",
                                "designspec.json", "render", "*.tmp")


def install(dest_root: Path, force=False) -> str:
    dest = dest_root / NAME
    if dest.resolve() == SKILL.resolve():
        return f"already here      {dest}"
    if dest.exists():
        if not force:
            shutil.rmtree(dest)
    dest_root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(SKILL, dest, ignore=IGNORE, dirs_exist_ok=True)
    return f"installed         {dest}"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--list", action="store_true",
                    help="show targets without copying")
    ap.add_argument("--target", help="install into this directory as well")
    ap.add_argument("--all", action="store_true",
                    help="create runtime directories even if absent")
    args = ap.parse_args()

    targets = dict(TARGETS)
    if args.target:
        targets["explicit"] = Path(args.target).expanduser().resolve()

    done = 0
    for label, root in targets.items():
        exists = root.exists()
        if args.list:
            print(f"{'present' if exists else 'absent ':<8} {label:<22} {root}")
            continue
        if not exists and not args.all and label != "explicit":
            print(f"skipped (absent)  {label:<22} {root}")
            continue
        try:
            print(f"{install(root):<18} {label}")
            done += 1
        except Exception as e:
            print(f"FAILED            {label}: {e}")

    if not args.list:
        print(f"\n{done} runtime(s) updated.")
        if done:
            print("Restart the agent, or ask it to list skills, to pick it up.")


if __name__ == "__main__":
    main()
