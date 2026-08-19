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
import json
import os
import re
import shutil
import stat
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
                                "designspec.json", "uservoice.json",
                                "voicebrief.md", "plan.json", "render",
                                "fixture.pptx", "*.tmp")


def _on_rm_error(func, path, _exc):
    """Clear the read-only bit and retry.

    Copying out of a OneDrive or SharePoint folder propagates a ReadOnly
    attribute onto the destination directories, and Windows then refuses to
    remove them. Without this, a second install fails with WinError 5 on a
    machine where the first one worked.
    """
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except Exception:
        pass


def _clear_readonly(root: Path):
    for p in root.rglob("*"):
        try:
            if p.stat().st_mode & stat.S_IWRITE == 0:
                os.chmod(p, stat.S_IWRITE)
        except Exception:
            pass
    try:
        os.chmod(root, stat.S_IWRITE)
    except Exception:
        pass


def _preserve_local_registration(dest_root: Path, dest: Path):
    """Keep Scout's local-skill registry pointing at us.

    ~/.scout/m-skills is not a plain folder. Scout tracks each local skill in
    skills-metadata.json, and deleting the folder during a reinstall makes it
    drop the entry, which silently unregisters the skill even though every
    file is back on disk. So rewrite the entry from SKILL.md's frontmatter
    after copying.
    """
    meta = dest_root / "skills-metadata.json"
    md_path = dest / "SKILL.md"
    if not meta.exists() or not md_path.exists():
        return None
    try:
        md = md_path.read_text(encoding="utf8")
        m = re.match(r"^---\n(.*?)\n---\n+", md, re.S)
        if not m:
            return None
        front, body = m.group(1), md[m.end():]
        dm = re.search(r"description:\s*'(.*)'\s*$", front, re.S)
        desc = dm.group(1).replace("''", "'") if dm else ""

        data = json.loads(meta.read_text(encoding="utf8"))
        entry = next((d for d in data if d.get("name") == NAME), None)
        payload = {
            "id": f"local-{NAME}", "name": NAME, "description": desc,
            "instructions": body.strip(), "enabled": True,
            "createdAt": "", "scope": "local",
        }
        if entry:
            entry.update({k: v for k, v in payload.items()
                          if k != "createdAt" or not entry.get("createdAt")})
        else:
            data.append(payload)
        meta.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                        encoding="utf8")
        return "registry updated"
    except Exception as e:
        return f"registry NOT updated: {e}"


def install(dest_root: Path, force=False) -> str:
    dest = dest_root / NAME
    if dest.resolve() == SKILL.resolve():
        return f"already here      {dest}"
    if dest.exists() and not force:
        _clear_readonly(dest)
        shutil.rmtree(dest, onerror=_on_rm_error)
    dest_root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(SKILL, dest, ignore=IGNORE, dirs_exist_ok=True)
    _clear_readonly(dest)

    # Verify rather than assume. A half-copied skill is worse than none,
    # because the agent loads it and behaves unpredictably.
    missing = []
    for f in SKILL.rglob("*"):
        if f.is_file() and not any(part == "__pycache__" for part in f.parts):
            if f.name in ("install.py",) or f.suffix in (".pyc",):
                continue
            if not (dest / f.relative_to(SKILL)).exists():
                missing.append(str(f.relative_to(SKILL)))
    if missing:
        return f"INCOMPLETE        {dest}  missing: {', '.join(missing[:4])}"

    note = _preserve_local_registration(dest_root, dest)
    return f"installed         {dest}" + (f"  ({note})" if note else "")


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
