"""Package deck-emulator for an Agency / Cowork skills directory.

That layout is not the flat one Scout uses. A skill there is a small plugin
package:

    skills/deck-emulator/
      .claude-plugin/plugin.json
      agency.json
      skill.json
      README.md
      scripts/            <- at the package root
      reference/
      skills/deck-emulator/SKILL.md

Note SKILL.md sits two levels down while scripts sit at the root, so the
relative paths that work in the flat layout do not resolve here. Agency
exposes the package root as $env:AGENCY_SKILLS_DIR/<name>, and the existing
skills in that directory reference their scripts through it, so the copied
SKILL.md is rewritten to match.

Usage:
    python package_agency.py --target C:\\Users\\me\\Agency-Cowork\\skills
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
from pathlib import Path

SKILL = Path(__file__).resolve().parent
NAME = SKILL.name
ENV = "$env:AGENCY_SKILLS_DIR/" + NAME

IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "install.py",
                                "package_agency.py", "designspec.json",
                                "uservoice.json", "voicebrief.md", "plan.json",
                                "render", "fixture.pptx", "*.tmp")

SKILL_JSON = {
    "name": NAME,
    "bundled": False,
    "version": "2.0.0",
    "description": "Build a new deck inside an existing template's design "
                   "system, matching its word budget, its measured writing "
                   "voice and its graphical language",
    "userDataPaths": [],
    "userConfigPaths": [],
}

AGENCY_JSON = {"category": "productivity", "engines": ["claude", "copilot"]}

PLUGIN_JSON = {
    "name": NAME,
    "version": "2.0.0",
    "description": "Emulate a PowerPoint template's design system, word "
                   "budget, writing voice and graphical language",
    "author": {"name": "Yash Narain", "email": ""},
}


def _clear_readonly(root: Path):
    for p in list(root.rglob("*")) + [root]:
        try:
            os.chmod(p, stat.S_IWRITE)
        except Exception:
            pass


def _on_rm_error(func, path, _exc):
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except Exception:
        pass


def rewrite_paths(md: str) -> str:
    """Point script and reference paths at the package root.

    Only touches paths inside commands and file listings. Prose mentions of a
    filename on its own are left alone.
    """
    md = re.sub(r"(?<![\w/$])(?:\./)?scripts/([A-Za-z_]+\.py)",
                rf"{ENV}/scripts/\1", md)
    md = re.sub(r"(?<![\w/$])(?:\./)?reference/([a-z-]+\.md)",
                rf"{ENV}/reference/\1", md)
    # The file-manifest block lists paths as documentation, not as commands.
    # Rewriting them there makes the listing unreadable, so put it back.
    def restore(m):
        return m.group(0).replace(ENV + "/", "")
    md = re.sub(r"```\n(?:.*\n)*?```", lambda m: restore(m)
                if "this file" in m.group(0) or "cross-runtime install" in m.group(0)
                else m.group(0), md)
    return md


def build(target_root: Path) -> Path:
    pkg = target_root / NAME
    if pkg.exists():
        _clear_readonly(pkg)
        shutil.rmtree(pkg, onerror=_on_rm_error)
    pkg.mkdir(parents=True, exist_ok=True)

    for sub in ("scripts", "reference"):
        src = SKILL / sub
        if src.exists():
            shutil.copytree(src, pkg / sub, ignore=IGNORE)
    for f in ("README.md", "example-specsheet.png"):
        if (SKILL / f).exists():
            shutil.copy2(SKILL / f, pkg / f)

    nested = pkg / "skills" / NAME
    nested.mkdir(parents=True, exist_ok=True)
    md = (SKILL / "SKILL.md").read_text(encoding="utf8")
    (nested / "SKILL.md").write_text(rewrite_paths(md), encoding="utf8")

    (pkg / ".claude-plugin").mkdir(exist_ok=True)
    for path, data in ((pkg / "skill.json", SKILL_JSON),
                       (pkg / "agency.json", AGENCY_JSON),
                       (pkg / ".claude-plugin" / "plugin.json", PLUGIN_JSON)):
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")

    _clear_readonly(pkg)
    return pkg


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--target", required=True,
                    help="the Agency/Cowork skills directory")
    args = ap.parse_args()

    root = Path(args.target).expanduser().resolve()
    if not root.exists():
        raise SystemExit(f"{root} does not exist")

    pkg = build(root)
    n = sum(1 for f in pkg.rglob("*") if f.is_file())
    print(f"packaged {NAME} -> {pkg}")
    print(f"  {n} files")
    for f in sorted(pkg.rglob("*")):
        if f.is_file() and f.suffix in (".json", ".md") and f.parent == pkg:
            print(f"  {f.relative_to(pkg)}")
    print(f"  skills/{NAME}/SKILL.md  (paths rewritten to "
          f"$env:AGENCY_SKILLS_DIR)")


if __name__ == "__main__":
    main()
