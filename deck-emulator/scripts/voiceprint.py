"""Profile how the WRITER writes, from their own prose.

The template supplies form: capitalisation, terminal punctuation, how long a
block is allowed to be. It cannot supply register, because register belongs to
a person. Rhythm, person, contractions, vocabulary and punctuation habit are
what make a deck sound like someone wrote it, and a template borrowed from a
stranger cannot tell you any of them.

So this reads material the user actually wrote and builds a voiceprint. Feed it
old decks, documents, notes, anything in their own words.

Usage:
    python voiceprint.py SAMPLES... -o uservoice.json [--name "Your Name"]

SAMPLES may be files (.pptx .docx .txt .md) or folders, mixed freely.

Quality beats quantity, but under roughly 300 words the statistics are noise,
and the script says so rather than pretending otherwise.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from voice import MACHINE_TELLS, exemplars, profile_blocks

SUFFIXES = {".pptx", ".docx", ".txt", ".md", ".markdown", ".rst"}
MIN_WORDS = 300

# Things that are in a document but are not the author writing: headers,
# labels, filenames, code. Including them drags every statistic toward the
# telegraphic and produces a voiceprint that is mostly furniture.
SKIP_RE = re.compile(
    r"^(?:\W*$|#{1,6}\s|\||```|\s*[-*+]\s*$|https?://|\d+\s*$"
    r"|[A-Z0-9 _.-]{0,40}\.(?:py|js|ts|json|md|txt|pptx|docx|xlsx)\s*$)")


def _clean(t: str) -> str:
    t = re.sub(r"`{1,3}[^`]*`{1,3}", " ", t)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"[*_#>]{1,3}", "", t)
    return " ".join(t.split())


def from_pptx(path: Path) -> list[str]:
    try:
        from pptx import Presentation
    except ImportError:
        print(f"  skip {path.name}: python-pptx not installed")
        return []
    out = []
    try:
        prs = Presentation(str(path))
    except Exception as e:
        print(f"  skip {path.name}: {e}")
        return []

    def walk(shapes):
        for sh in shapes:
            try:
                if getattr(sh, "shape_type", None) == 6 and hasattr(sh, "shapes"):
                    walk(sh.shapes)
                    continue
            except Exception:
                pass
            if getattr(sh, "has_text_frame", False):
                t = _clean(sh.text_frame.text or "")
                if t:
                    out.append(t)

    for slide in prs.slides:
        walk(slide.shapes)
        # Speaker notes are the purest sample in any deck: written to be
        # spoken, never designed, so they carry the author's real rhythm.
        try:
            if slide.has_notes_slide:
                n = _clean(slide.notes_slide.notes_text_frame.text or "")
                if n:
                    out.append(n)
        except Exception:
            pass
    return out


def from_docx(path: Path) -> list[str]:
    try:
        import docx
    except ImportError:
        # Fall back to reading the XML directly rather than failing: the
        # dependency is optional and a .docx is just a zip of XML.
        import zipfile
        from xml.etree import ElementTree as ET
        W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        try:
            with zipfile.ZipFile(path) as z:
                root = ET.fromstring(z.read("word/document.xml"))
        except Exception as e:
            print(f"  skip {path.name}: {e}")
            return []
        out = []
        for p in root.iter(f"{W}p"):
            t = _clean("".join(n.text or "" for n in p.iter(f"{W}t")))
            if t:
                out.append(t)
        return out
    try:
        d = docx.Document(str(path))
    except Exception as e:
        print(f"  skip {path.name}: {e}")
        return []
    return [_clean(p.text) for p in d.paragraphs if p.text.strip()]


def from_text(path: Path) -> list[str]:
    try:
        raw = path.read_text(encoding="utf8", errors="ignore")
    except Exception as e:
        print(f"  skip {path.name}: {e}")
        return []
    out = []
    for para in re.split(r"\n\s*\n", raw):
        lines = [l for l in para.splitlines() if not SKIP_RE.match(l.strip())]
        t = _clean(" ".join(lines))
        if t:
            out.append(t)
    return out


def read_any(path: Path) -> list[str]:
    s = path.suffix.lower()
    if s == ".pptx":
        return from_pptx(path)
    if s == ".docx":
        return from_docx(path)
    if s in SUFFIXES:
        return from_text(path)
    return []


def gather(inputs: list[str]) -> list[str]:
    blocks: list[str] = []
    for raw in inputs:
        p = Path(raw).expanduser()
        if p.is_dir():
            files = sorted(f for f in p.rglob("*") if f.suffix.lower() in SUFFIXES)
        elif p.exists():
            files = [p]
        else:
            print(f"  skip {raw}: not found")
            continue
        for f in files:
            got = read_any(f)
            if got:
                print(f"  read {f.name}: {len(got)} blocks")
                blocks.extend(got)
    return blocks


def build(blocks: list[str], name: str | None = None) -> dict:
    # Prose only. One-liners are titles and labels: they belong to the design,
    # not to the writer, and they would flatten every rhythm statistic.
    prose = [b for b in blocks if len(b.split()) >= 8]
    prof = profile_blocks(prose)
    total = sum(len(b.split()) for b in prose)

    notes = []
    if total < MIN_WORDS:
        notes.append(
            f"THIN SAMPLE: {total} words. Under {MIN_WORDS} the rhythm and "
            f"punctuation figures are noise. Add more of your own writing, or "
            f"the architect will fall back to the template's register.")
    if prof and prof["rhythm"]["length_variation"] < 0.3:
        notes.append(
            "Sentence lengths in the sample are unusually uniform. If this "
            "material was itself machine-written, the voiceprint will teach "
            "the deck to sound machine-written. Prefer things you typed.")
    if prof and prof.get("machine_tells"):
        notes.append(
            "Sample contains phrases usually seen in generated prose: "
            + ", ".join(sorted(prof["machine_tells"]))
            + ". They will not be banned in the output, since you appear to "
              "use them.")

    return {
        "name": name,
        "sources": {"blocks": len(blocks), "prose_blocks": len(prose),
                    "words": total},
        "usable": total >= MIN_WORDS,
        "overall": prof,
        "exemplars": exemplars(prose, 8),
        "notes": notes,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("samples", nargs="+",
                    help="files or folders of your own writing")
    ap.add_argument("-o", "--out", default="uservoice.json")
    ap.add_argument("--name", default=None,
                    help="your name, recorded for reference only")
    args = ap.parse_args()

    blocks = gather(args.samples)
    if not blocks:
        print("\nNothing readable found. Supported: "
              + ", ".join(sorted(SUFFIXES)))
        sys.exit(1)

    vp = build(blocks, args.name)
    Path(args.out).write_text(json.dumps(vp, indent=2, default=str),
                              encoding="utf8")

    p = vp["overall"]
    print(f"\n{vp['sources']['words']} words of prose across "
          f"{vp['sources']['prose_blocks']} blocks")
    if p:
        r, reg = p["rhythm"], p["register"]
        print(f"  sentences   {r['words_per_sentence_mean']} words mean, "
              f"spread {r['words_per_sentence_stdev']} "
              f"(variation {r['length_variation']})")
        print(f"  person      {reg['person']}")
        print(f"  contractions {reg['contractions_per_100w']} per 100 words")
        print(f"  abstraction {reg['nominalisation_per_100w']} "
              f"nominalisations per 100 words")
        pun = sorted(p["punctuation_per_100w"].items(),
                     key=lambda kv: -kv[1])[:4]
        print(f"  punctuation " + ", ".join(f"{k} {v}" for k, v in pun if v))
    for n in vp["notes"]:
        print(f"  NOTE {n}")
    print(f"\nwrote {args.out}")
    if not vp["usable"]:
        print("Usable but thin. Pass it anyway; the blend degrades gracefully.")


if __name__ == "__main__":
    main()
