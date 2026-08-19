# Reading the design spec

`extract_design.py` writes `designspec.json` and prints a summary. This is what
each part means and what to do when it looks wrong.

---

## The line that decides everything

```
embedded    True  -> MUST build on template package
```

`True` means the template carries its typefaces inside the `.pptx`. You must
build on top of the template package. `deckkit.Deck(..., template=...)` does
this: it opens the template, removes its slides, and keeps the theme, masters,
layouts and embedded font data.

Build from a blank `Presentation()` instead and PowerPoint silently substitutes
a fallback face. It renders correctly on the machine that has the fonts
installed and wrongly everywhere else, which is the worst kind of bug because
you will not see it.

Verify after building:

```bash
python scripts/audit.py out.pptx designspec.json
```

The first check is exactly this.

---

## Word budget

The reason this skill exists.

```
  title     target   2 words  ceiling   3  (n=10, 70.3pt, range 1-3)
  subhead   target   2 words  ceiling   3  (n=21, 22.9pt, range 1-6)
  body      target  28 words  ceiling  34  (n=34, 15.9pt, range 1-40)
```

- **target** — where the template actually sits. Aim here.
- **ceiling** — 20 percent above target. A wall.
- **n** — how many blocks were measured. Under about 4, treat as a hint.
- **range** — min to max observed.
- **[bimodal]** — the role held both stub blocks and real prose. The target is
  taken from the upper cluster, because targeting the raw median would tell
  you to put three words where the designer left room for thirty.

---

## Density

```
density     58 words/slide median, 208 max
```

The single most useful number. `audit.py` allows 35 percent above the median
before failing. Above that the deck is denser than the design it claims to
emulate, and it will feel wrong no matter how correct the colours are.

For reference, a first pass at a real deck came in at 77 against a template's
58. Every colour and typeface matched. It still read as busier than the
original, and the fix was cutting words, not adjusting layout.

---

## Roles

| Role | What it catches |
|---|---|
| `title` | largest type on the slide |
| `subhead` | secondary headings, card headers |
| `body` | prose |
| `stat` | large, short, mostly numeric |
| `label` | small uppercase eyebrows and column headers |
| `caption` | small text under art |
| `contact` | URLs and email addresses |
| `nav` | small uppercase near the top edge |
| `chrome` | short text repeating across the deck |

Classification is heuristic: font size relative to the slide, position, case,
and word count. It is right often enough to be useful and wrong often enough
that you should sanity-check it with `--verbose`.

**Chrome matters.** Nav, page numbers and footers repeat on every slide. If
they counted as content, a one-word nav item would drag the prose target from
28 words down to 3. The extractor excludes any block of six words or fewer that
appears on 40 percent or more of slides. The six-word limit is deliberate:
repeated *long* blocks are placeholder prose, and their length is exactly the
designer's intent for that region.

---

## Geometry

```
margin      0.93 in
```

The smallest left or right edge the designer returned to more than once, not
the median of all edges. Most blocks sit inside the grid, so a median describes
the interior rather than the frame.

Always use `d.M`. Never write the number.

`column_left_edges_in` lists recurring left edges: the underlying column grid.

---

## Palette

Ranked by visual weight, not raw frequency. A filled band counts more than a
word because it occupies more of the eye.

```
palette     #000000, #FFFFFF, #EAEBEE, #FF3B3B
```

Maps to `d.ink`, `d.paper`, `d.tint`, `d.accent`. The accent is often used once
or twice in the whole template. Use it that sparingly.

---

## Motifs

Detected patterns worth carrying over: dark and light slide alternation, filled
bands used as headers and callouts, uppercase labels, full-bleed images,
persistent chrome.

Whatever appears here should appear throughout your deck. A motif used on three
slides out of sixteen looks like an accident.

---

## When extraction looks wrong

**Everything is one role.** The template uses uniform type sizes. Read
`--verbose`, group by hand, and write the budget yourself.

**Body target is tiny (1 to 3 words) with a wide range.** Short blocks are
being classified as body. Check `--verbose`. If the template's real prose is
30-plus words, override the target manually.

**Margin looks too large.** Usually a full-bleed element skewing the edges.
Check `column_left_edges_in` for the true text column.

**No fonts detected.** Everything inherits from the master. Open the template,
click the title, read the face from the ribbon, and set it in the spec by hand.

The spec is a JSON file. Editing it is a legitimate move when the heuristics
misread a template. Change the numbers and re-run the audit.
