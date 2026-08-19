"""Measure how a body of text actually uses words.

This module exists because the commonest way an emulated deck gives itself
away is not colour and not layout. It is register: the deck sounds like a
machine wrote it, whatever the template looks like.

The fix is to stop prescribing a house style and start measuring two real
corpora:

  * extract_design.py profiles the TEMPLATE, per role. That yields the FORM -
    capitalisation, terminal punctuation, block length, and whether the design
    tolerates staccato fragments at all.
  * voiceprint.py profiles the WRITER's own prose. That yields the REGISTER -
    rhythm, person, contractions, vocabulary, punctuation habits.

Neither is prescriptive alone. derive_rules() blends them, and the precedence
is fixed and deliberate:

    the template owns form, the writer owns register.

Everything here is heuristic and dependency-free on purpose. No POS tagger, no
model. The signals that actually separate human prose from generated prose -
capitalisation discipline, sentence-length variance, terminal punctuation,
pronoun person - are all countable.
"""
from __future__ import annotations

import re
import statistics
from collections import Counter

# --------------------------------------------------------------------------
# word lists
# --------------------------------------------------------------------------

# Words that stay lowercase inside a Title Cased heading. Used to decide
# whether a heading is Title Case or Sentence case without being fooled by
# "The Cost of Delay" versus "The cost of delay".
TITLE_MINOR = {
    "a", "an", "and", "as", "at", "but", "by", "for", "from", "in", "into",
    "nor", "of", "off", "on", "onto", "or", "over", "per", "so", "the", "to",
    "up", "via", "vs", "with", "yet",
}

# Presence of any of these marks a finite clause. Absence in a short block
# means it is almost certainly a noun phrase, i.e. a label rather than a
# sentence. Crude, but it separates "Problem Analysis" from "The pilot failed"
# without a parser.
CLAUSE_MARKERS = {
    "is", "are", "was", "were", "be", "been", "being", "am",
    "has", "have", "had", "do", "does", "did",
    "will", "would", "can", "could", "shall", "should", "may", "might", "must",
    "isn't", "aren't", "wasn't", "weren't", "hasn't", "haven't", "hadn't",
    "don't", "doesn't", "didn't", "won't", "wouldn't", "can't", "cannot",
    "couldn't", "shouldn't", "needs", "need", "gets", "get", "got", "goes",
    "go", "went", "comes", "come", "came", "makes", "make", "made", "takes",
    "take", "took", "gives", "give", "gave", "shows", "show", "showed",
    "means", "mean", "meant", "says", "say", "said", "sees", "see", "saw",
    "knows", "know", "knew", "wants", "want", "works", "work", "worked",
    "runs", "run", "ran", "costs", "cost", "fails", "fail", "failed",
    "grew", "grow", "grows", "fell", "falls", "fall", "rose", "rise", "rises",
    "lets", "let", "keeps", "keep", "kept", "puts", "put", "finds", "find",
    "found", "built", "build", "builds", "there's", "here's", "it's",
    "we're", "they're", "you're", "i'm", "that's", "what's",
}

STOPWORDS = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an",
    "and", "any", "are", "as", "at", "be", "because", "been", "before",
    "being", "below", "between", "both", "but", "by", "can", "did", "do",
    "does", "doing", "down", "during", "each", "few", "for", "from",
    "further", "had", "has", "have", "having", "he", "her", "here", "hers",
    "herself", "him", "himself", "his", "how", "i", "if", "in", "into", "is",
    "it", "its", "itself", "just", "me", "more", "most", "my", "myself",
    "no", "nor", "not", "now", "of", "off", "on", "once", "only", "or",
    "other", "our", "ours", "ourselves", "out", "over", "own", "same", "she",
    "should", "so", "some", "such", "than", "that", "the", "their", "theirs",
    "them", "themselves", "then", "there", "these", "they", "this", "those",
    "through", "to", "too", "under", "until", "up", "very", "was", "we",
    "were", "what", "when", "where", "which", "while", "who", "whom", "why",
    "will", "with", "you", "your", "yours", "yourself", "yourselves",
}

# Phrases that appear far more often in generated prose than in human prose.
# NOT a ban list. The rates are measured in both corpora and derive_rules()
# bans only what neither corpus uses, so a template that genuinely says
# "leverage" is allowed to keep saying it.
MACHINE_TELLS = [
    "at its core", "in today's", "in the world of", "the reality is",
    "it's not just", "is not just", "not just about", "more than just",
    "leverage", "leveraging", "unlock", "unlocking", "harness", "harnessing",
    "empower", "empowering", "seamless", "seamlessly", "robust", "delve",
    "landscape", "game-changer", "game changer", "cutting-edge",
    "best-in-class", "world-class", "holistic", "synergy", "synergies",
    "paradigm", "revolutionize", "revolutionise", "transformative",
    "elevate", "supercharge", "unparalleled", "testament to", "navigate the",
    "tapestry", "underscore", "underscores", "pivotal", "crucial",
    "myriad", "plethora", "realm of", "usher in", "at the forefront",
    "ever-evolving", "fast-paced", "deep dive", "moving forward",
]

NOMINAL_SUFFIXES = ("tion", "sion", "ment", "ity", "ness", "ance", "ence",
                    "ism", "ability", "isation", "ization")

CONTRACTION_RE = re.compile(r"\b\w+['\u2019](s|t|re|ve|ll|d|m)\b", re.I)
ABBREV_RE = re.compile(
    r"\b(?:mr|mrs|ms|dr|prof|st|jr|sr|vs|etc|e\.g|i\.e|fig|no|approx|inc|ltd"
    r"|co|corp|dept|est|min|max|avg|q[1-4]|u\.s|u\.k)\.$", re.I)

WORD_RE = re.compile(r"[A-Za-z][A-Za-z'\u2019-]*")


# --------------------------------------------------------------------------
# primitives
# --------------------------------------------------------------------------
def words(text: str) -> list[str]:
    return [w for w in re.split(r"\s+", str(text).strip()) if w]


def alpha_words(text: str) -> list[str]:
    return WORD_RE.findall(str(text))


def sentences(text: str) -> list[str]:
    """Split into sentences, tolerating the abbreviations that break naive splits.

    Newlines count as boundaries: slide text is frequently a stack of lines
    with no terminal punctuation at all, and treating that as one long
    sentence would wreck every length statistic downstream.
    """
    out = []
    for line in re.split(r"[\n\r]+", str(text)):
        line = line.strip()
        if not line:
            continue
        parts = re.split(r"(?<=[.!?])[\"'\u201d\u2019)]?\s+", line)
        buf = ""
        for p in parts:
            buf = f"{buf} {p}".strip() if buf else p
            if ABBREV_RE.search(buf):
                continue
            out.append(buf)
            buf = ""
        if buf:
            out.append(buf)
    return [s for s in out if s.strip()]


def caps_style(text: str) -> str:
    """upper | title | sentence | lower | none"""
    t = str(text).strip()
    if not t or not any(c.isalpha() for c in t):
        return "none"
    if not any(c.islower() for c in t):
        return "upper"
    aw = alpha_words(t)
    if not aw:
        return "none"
    first_alpha = next((c for c in t if c.isalpha()), "")
    if first_alpha.islower():
        return "lower"
    significant = [w for w in aw[1:] if w.lower() not in TITLE_MINOR]
    if significant:
        capped = sum(1 for w in significant if w[0].isupper())
        if capped / len(significant) >= 0.7:
            return "title"
    return "sentence"


def terminal_punct(text: str) -> str:
    """full_stop | question | exclamation | colon | ellipsis | none"""
    t = str(text).strip()
    if not t:
        return "none"
    if t.endswith("...") or t.endswith("\u2026"):
        return "ellipsis"
    return {".": "full_stop", "?": "question", "!": "exclamation",
            ":": "colon"}.get(t[-1], "none")


def has_clause_marker(sent: str) -> bool:
    toks = {w.lower().strip(".,;:!?\"'()") for w in words(sent)}
    if toks & CLAUSE_MARKERS:
        return True
    # A regular past tense or third-person verb is a clause marker too, but
    # only bother looking when the block is long enough to be prose.
    if len(toks) >= 5:
        for w in toks:
            if len(w) > 4 and (w.endswith("ed") or w.endswith("ing")):
                return True
    return False


def is_fragment(sent: str) -> bool:
    return not has_clause_marker(sent)


def is_big_statement(text: str) -> bool:
    """The staccato multi-fragment declarative.

    "Two reasonable people. One permitted answer." is the canonical shape:
    two or more very short pieces, most of them verbless, stacked with full
    stops for weight. It is the single loudest tell that a machine wrote the
    deck, and until now this skill actively instructed agents to produce it.

    Detected rather than banned outright, because a handful of templates do
    genuinely write this way, and if the template does, the emulation should.
    """
    sents = sentences(text)
    if len(sents) < 2:
        return False
    lens = [len(words(s)) for s in sents]
    if sum(lens) > 16 or max(lens) > 7:
        return False
    frags = sum(1 for s in sents if is_fragment(s))
    return frags >= len(sents) / 2


def is_sentential(text: str) -> bool:
    """A full clause carrying terminal punctuation: an aphorism, not a label."""
    sents = sentences(text)
    if not sents:
        return False
    return (any(has_clause_marker(s) for s in sents)
            and terminal_punct(text) in ("full_stop", "question", "exclamation"))


def _rate(n: int, total: int) -> float:
    return round(n / total, 3) if total else 0.0


def _per100(n: int, n_words: int) -> float:
    return round(n * 100.0 / n_words, 2) if n_words else 0.0


def _dominant(counter: Counter) -> str | None:
    return counter.most_common(1)[0][0] if counter else None


# --------------------------------------------------------------------------
# the profile
# --------------------------------------------------------------------------
def profile_blocks(texts: list[str]) -> dict | None:
    """Measure one homogeneous group of text: a role, or a whole corpus."""
    texts = [str(t).strip() for t in texts if str(t).strip()]
    if not texts:
        return None

    joined = " ".join(texts)
    all_words = words(joined)
    n_words = len(all_words)
    lowered = joined.lower()

    caps = Counter(caps_style(t) for t in texts)
    term = Counter(terminal_punct(t) for t in texts)

    sent_lens, n_frag, n_sent = [], 0, 0
    n_frag_sub, n_sent_sub = 0, 0
    for t in texts:
        # Role classification is imperfect: short labels regularly land in the
        # body bucket. Counting them would report prose as 86% verbless. So
        # fragment rate is measured twice, and derive_rules() reads the
        # substantive figure for any role that actually carries prose.
        substantive = len(words(t)) >= 8
        for s in sentences(t):
            n_sent += 1
            sent_lens.append(len(words(s)))
            frag = is_fragment(s)
            if frag:
                n_frag += 1
            if substantive:
                n_sent_sub += 1
                if frag:
                    n_frag_sub += 1

    block_lens = [len(words(t)) for t in texts]
    mean_len = statistics.mean(sent_lens) if sent_lens else 0.0
    stdev_len = statistics.pstdev(sent_lens) if len(sent_lens) > 1 else 0.0

    aw = [w.lower() for w in alpha_words(joined)]
    content = [w for w in aw if w not in STOPWORDS and len(w) > 2]

    person = Counter()
    for w in aw:
        if w in ("we", "our", "ours", "us"):
            person["first_plural"] += 1
        elif w in ("i", "my", "mine", "me"):
            person["first_singular"] += 1
        elif w in ("you", "your", "yours"):
            person["second"] += 1

    tells = {p: lowered.count(p) for p in MACHINE_TELLS if p in lowered}

    return {
        "blocks": len(texts),
        "words": n_words,
        "sentences": n_sent,

        "capitalisation": {
            "dominant": _dominant(caps),
            "mix": dict(caps),
            "consistency": _rate(caps.most_common(1)[0][1], len(texts)) if caps else 0.0,
        },
        "terminal_punctuation": {
            "dominant": _dominant(term),
            "mix": dict(term),
            "full_stop_rate": _rate(term.get("full_stop", 0), len(texts)),
            "question_rate": _rate(term.get("question", 0), len(texts)),
            "none_rate": _rate(term.get("none", 0), len(texts)),
        },
        "shape": {
            "fragment_rate": _rate(n_frag, n_sent),
            "fragment_rate_substantive": _rate(n_frag_sub, n_sent_sub),
            "substantive_sentences": n_sent_sub,
            "sentential_rate": _rate(sum(1 for t in texts if is_sentential(t)), len(texts)),
            "big_statement_rate": _rate(sum(1 for t in texts if is_big_statement(t)), len(texts)),
            "sentences_per_block": round(n_sent / len(texts), 2),
        },
        "rhythm": {
            "words_per_sentence_mean": round(mean_len, 1),
            "words_per_sentence_stdev": round(stdev_len, 1),
            # Coefficient of variation is the uniformity tell. Human prose sits
            # around 0.5 to 0.8. Generated prose clusters near 0.25 because
            # every sentence comes out the same length.
            "length_variation": round(stdev_len / mean_len, 2) if mean_len else 0.0,
            "words_per_sentence_range": [min(sent_lens), max(sent_lens)] if sent_lens else None,
            "words_per_block_median": int(statistics.median(block_lens)) if block_lens else 0,
            "words_per_block_range": [min(block_lens), max(block_lens)] if block_lens else None,
        },
        "register": {
            "person": _dominant(person) or "impersonal",
            "person_mix": dict(person),
            "impersonal_rate": _rate(n_words - sum(person.values()), n_words),
            "contractions_per_100w": _per100(len(CONTRACTION_RE.findall(joined)), n_words),
            "mean_word_length": round(
                statistics.mean([len(w) for w in aw]), 2) if aw else 0.0,
            "long_word_rate": _rate(sum(1 for w in aw if len(w) >= 9), len(aw)),
            "nominalisation_per_100w": _per100(
                sum(1 for w in aw if w.endswith(NOMINAL_SUFFIXES) and len(w) > 6),
                n_words),
        },
        "numerals": {
            "digits_per_100w": _per100(len(re.findall(r"\b\d", joined)), n_words),
            "percent_symbol": joined.count("%"),
            "percent_word": lowered.count("percent") + lowered.count("per cent"),
            "currency": len(re.findall(r"[$\u00a3\u20ac]\s?\d", joined)),
            "abbreviated_magnitude": len(re.findall(r"\d\s?(?:k|m|bn|bs?n)\b", lowered)),
        },
        "punctuation_per_100w": {
            "em_dash": _per100(joined.count("\u2014"), n_words),
            "en_dash": _per100(joined.count("\u2013"), n_words),
            "hyphen": _per100(len(re.findall(r"\w-\w", joined)), n_words),
            "colon": _per100(joined.count(":"), n_words),
            "semicolon": _per100(joined.count(";"), n_words),
            "comma": _per100(joined.count(","), n_words),
            "ampersand": _per100(joined.count("&"), n_words),
            "question": _per100(joined.count("?"), n_words),
            "exclamation": _per100(joined.count("!"), n_words),
            "parenthesis": _per100(joined.count("("), n_words),
            "ellipsis": _per100(joined.count("...") + joined.count("\u2026"), n_words),
            "slash": _per100(len(re.findall(r"\w/\w", joined)), n_words),
        },
        "lexicon": {
            "top_content_words": [w for w, _ in Counter(content).most_common(25)],
            "type_token_ratio": round(len(set(content)) / len(content), 3) if content else 0.0,
        },
        "machine_tells": tells,
    }


def exemplars(texts: list[str], n: int = 6) -> list[str]:
    """Verbatim samples spanning the length range.

    Worth more to a writing agent than any amount of description. Chosen to
    span shortest to longest rather than taken off the top, so the agent sees
    the actual range the designer wrote to.
    """
    uniq, seen = [], set()
    for t in texts:
        t = " ".join(str(t).split())
        k = t.lower()
        if t and k not in seen:
            seen.add(k)
            uniq.append(t)
    if len(uniq) <= n:
        return uniq
    uniq.sort(key=lambda s: len(words(s)))
    idx = [round(i * (len(uniq) - 1) / (n - 1)) for i in range(n)]
    return [uniq[i] for i in sorted(set(idx))]


def profile(entries: list[dict], role_key="role", text_key="text") -> dict:
    """Profile a template: overall, then per role, with exemplars attached."""
    texts = [e[text_key] for e in entries if str(e.get(text_key, "")).strip()]
    out = {"overall": profile_blocks(texts), "by_role": {}}

    by_role: dict[str, list[str]] = {}
    for e in entries:
        t = str(e.get(text_key, "")).strip()
        if t:
            by_role.setdefault(e.get(role_key, "body"), []).append(t)

    for role, group in by_role.items():
        p = profile_blocks(group)
        if p:
            p["exemplars"] = exemplars(group)
            out["by_role"][role] = p
    return out


# --------------------------------------------------------------------------
# the blend
# --------------------------------------------------------------------------
CAPS_INSTRUCTION = {
    "upper": "ALL CAPS",
    "title": "Title Case",
    "sentence": "Sentence case",
    "lower": "all lowercase",
    "none": "no consistent capitalisation",
}

TERM_INSTRUCTION = {
    "full_stop": "end with a full stop",
    "question": "end with a question mark",
    "exclamation": "end with an exclamation mark",
    "colon": "end with a colon",
    "ellipsis": "end with an ellipsis",
    "none": "carry no terminal punctuation",
}


def derive_rules(template_voice: dict, user_voice: dict | None = None) -> dict:
    """Blend measured template form with measured writer register.

    Precedence is not negotiable and is the point of the whole module:

      FORM comes from the template. Capitalisation, terminal punctuation,
      block length, and whether staccato fragments are permitted at all are
      properties of the design. Overriding them breaks the emulation.

      REGISTER comes from the writer. Rhythm, person, contractions, vocabulary
      and punctuation habit are properties of a human, and they are what stop
      the deck reading as generated.

    Where they collide, form wins, because a register violation reads as a
    quirk and a form violation reads as a broken template.
    """
    rules: list[str] = []
    form: dict = {}
    tv_roles = (template_voice or {}).get("by_role", {})
    tv_all = (template_voice or {}).get("overall") or {}
    uv = user_voice or {}

    for role in ("title", "subhead", "body", "label", "stat", "caption"):
        p = tv_roles.get(role)
        if not p:
            continue
        cap = p["capitalisation"]["dominant"]
        term = p["terminal_punctuation"]["dominant"]
        median_len = p["rhythm"]["words_per_block_median"]
        # For a prose-bearing role, judge sentence shape on the blocks that
        # actually carry prose. Short strays in the bucket would otherwise
        # report a paragraph role as verbless.
        frag = p["shape"]["fragment_rate"]
        if median_len >= 12 and p["shape"].get("substantive_sentences", 0) >= 3:
            frag = p["shape"]["fragment_rate_substantive"]
        form[role] = {
            "capitalisation": cap,
            "terminal_punctuation": term,
            "fragment_rate": frag,
            "big_statement_allowed": p["shape"]["big_statement_rate"] >= 0.15,
            "sentential_rate": p["shape"]["sentential_rate"],
            "words_median": median_len,
            "exemplars": p.get("exemplars", []),
        }
        rules.append(
            f"{role}: write in {CAPS_INSTRUCTION.get(cap, cap)} and "
            f"{TERM_INSTRUCTION.get(term, term)}. "
            f"{'Mostly noun phrases, not sentences' if frag >= 0.5 else 'Mostly full sentences'}. "
            f"Median length in the template is {median_len} words.")

    # ---- the big statement. Measured, then permitted or forbidden outright.
    bs = max((p["shape"]["big_statement_rate"]
              for p in tv_roles.values()), default=0.0)
    if bs >= 0.15:
        rules.append(
            f"The template does use the short stacked-fragment construction "
            f"(\"Two words. Three words.\") in about {bs:.0%} of blocks, so it "
            f"is permitted here. Do not exceed that rate.")
    else:
        rules.append(
            "FORBIDDEN: the stacked-fragment declarative, e.g. \"Two "
            "reasonable people. One permitted answer.\" The template does not "
            "do this anywhere. It is the loudest signal that a machine wrote "
            "the deck. One idea, stated once, in the template's own shape.")

    title_form = form.get("title", {})
    if title_form and title_form.get("sentential_rate", 0) < 0.2:
        rules.append(
            "Titles in this template are labels, not claims. Do not write "
            "arguable, aphoristic or provocative headings. Name the thing.")

    # ---- register, from the writer where available
    src = uv.get("overall") if uv else None
    src_name = "your own writing"
    if not src:
        src, src_name = tv_all, "the template"

    if src:
        lv = src["rhythm"]["length_variation"]
        rules.append(
            f"Rhythm, taken from {src_name}: sentences average "
            f"{src['rhythm']['words_per_sentence_mean']} words with a spread of "
            f"{src['rhythm']['words_per_sentence_stdev']} "
            f"(variation {lv}). Match that spread, not just the average. "
            f"{'Uniform sentence lengths are the tell here' if lv < 0.35 else 'Keep the unevenness'}.")

        person = src["register"]["person"]
        rules.append(
            f"Person, from {src_name}: "
            + {"first_plural": "write as 'we'",
               "first_singular": "write as 'I'",
               "second": "address the reader as 'you'",
               "impersonal": "stay impersonal, no pronouns"}.get(person, "stay impersonal"))

        contr = src["register"]["contractions_per_100w"]
        rules.append(
            f"Contractions: {src_name} uses {contr} per 100 words. "
            + ("Use them freely." if contr >= 1.0 else
               "Avoid them; this register spells words out."))

        nom = src["register"]["nominalisation_per_100w"]
        if nom >= 6:
            rules.append(
                f"{src_name.capitalize()} runs abstract "
                f"({nom} nominalisations per 100 words). Match it, but prefer "
                f"the concrete noun where both work.")
        else:
            rules.append(
                f"{src_name.capitalize()} is concrete "
                f"({nom} nominalisations per 100 words). Avoid -tion and "
                f"-ment abstractions.")

    # ---- punctuation bans, derived rather than assumed
    bans, allows = [], []
    for mark, label in (("em_dash", "em dashes"), ("semicolon", "semicolons"),
                        ("colon", "colons"), ("exclamation", "exclamation marks"),
                        ("ellipsis", "ellipses"), ("ampersand", "ampersands")):
        t_rate = (tv_all.get("punctuation_per_100w", {}) or {}).get(mark, 0)
        u_rate = ((uv.get("overall") or {}).get("punctuation_per_100w", {}) or {}).get(mark, 0)
        if t_rate == 0 and u_rate == 0:
            bans.append(label)
        elif u_rate or t_rate:
            allows.append(f"{label} ({max(t_rate, u_rate)}/100w)")
    if bans:
        rules.append("Never use: " + ", ".join(bans)
                     + ". Neither the template nor your writing uses them.")
    if allows:
        rules.append("Permitted, because they occur in the source: "
                     + ", ".join(allows) + ".")

    # ---- machine tells, banned only where genuinely unused
    used = set((tv_all.get("machine_tells") or {}))
    used |= set(((uv.get("overall") or {}).get("machine_tells") or {}))
    unused = [p for p in MACHINE_TELLS if p not in used]
    numstyle = None
    if tv_all.get("numerals"):
        n = tv_all["numerals"]
        numstyle = "%" if n["percent_symbol"] >= n["percent_word"] else "the word percent"
        rules.append(f"Numbers: the template writes percentages with {numstyle}. Follow it.")

    return {
        "precedence": "Template governs form. Writer governs register. "
                      "Form wins on conflict.",
        "form_by_role": form,
        "big_statement_allowed": bs >= 0.15,
        "template_big_statement_rate": bs,
        "banned_punctuation": bans,
        "banned_phrases": unused,
        "rules": rules,
        "register_source": src_name if src else None,
    }


def compare(built: dict, template: dict, user: dict | None = None) -> list[tuple]:
    """Voice drift between a built deck and what it was meant to sound like.

    Returns (severity, message) where severity is 'FAIL' or 'WARN'.
    """
    out = []
    b_roles = (built or {}).get("by_role", {})
    t_roles = (template or {}).get("by_role", {})

    for role, tp in t_roles.items():
        bp = b_roles.get(role)
        if not bp or role in ("chrome", "nav", "contact"):
            continue

        t_cap = tp["capitalisation"]["dominant"]
        b_cap = bp["capitalisation"]["dominant"]
        if t_cap != b_cap and tp["capitalisation"]["consistency"] >= 0.6:
            out.append(("WARN", f"{role}: template is {CAPS_INSTRUCTION.get(t_cap, t_cap)}, "
                                f"deck is {CAPS_INSTRUCTION.get(b_cap, b_cap)}"))

        t_term = tp["terminal_punctuation"]["dominant"]
        b_term = bp["terminal_punctuation"]["dominant"]
        if t_term != b_term and tp["terminal_punctuation"]["mix"].get(t_term, 0) >= 2:
            out.append(("WARN", f"{role}: template blocks {TERM_INSTRUCTION.get(t_term, t_term)}, "
                                f"deck blocks {TERM_INSTRUCTION.get(b_term, b_term)}"))

        t_bs, b_bs = tp["shape"]["big_statement_rate"], bp["shape"]["big_statement_rate"]
        if b_bs > max(0.1, t_bs + 0.1):
            out.append(("FAIL", f"{role}: stacked-fragment declaratives in "
                                f"{b_bs:.0%} of blocks against the template's "
                                f"{t_bs:.0%}. This is the loudest machine tell. "
                                f"Rewrite them as single statements."))

        t_frag, b_frag = tp["shape"]["fragment_rate"], bp["shape"]["fragment_rate"]
        if abs(t_frag - b_frag) > 0.4:
            out.append(("WARN", f"{role}: fragment rate {b_frag:.0%} against the "
                                f"template's {t_frag:.0%}"))

    ref = (user or {}).get("overall") or (template or {}).get("overall")
    bo = (built or {}).get("overall")
    if ref and bo and ref["rhythm"]["words_per_sentence_mean"]:
        r_var, b_var = ref["rhythm"]["length_variation"], bo["rhythm"]["length_variation"]
        if b_var < 0.3 and b_var < r_var * 0.6:
            out.append(("WARN", f"sentence lengths are too uniform: variation "
                                f"{b_var} against {r_var} in the reference. "
                                f"Evenly matched sentences read as generated."))
        if bo["register"]["person"] != ref["register"]["person"]:
            out.append(("WARN", f"person: deck writes "
                                f"{bo['register']['person']}, reference is "
                                f"{ref['register']['person']}"))
        stray = set(bo.get("machine_tells") or {}) - set(ref.get("machine_tells") or {})
        if stray:
            out.append(("FAIL", "phrases the reference never uses: "
                        + ", ".join(sorted(stray)[:8])))
    return out
