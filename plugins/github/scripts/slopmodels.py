"""The two measured layers behind slopcheck: stylometry and entailment.

Stylometry counts the shapes that separate the author's own writing from an agent
draft, over the whole piece rather than one line. It needs nothing beyond the
standard library, so it runs on every check.

Entailment asks a natural language inference model whether one clause of a sentence
already says what another clause says. It needs a model download, so it runs only
under --deep or on a document surface, and it stays silent when the model is absent.

Both report as WATCHLIST: neither fails a run.
"""

import json
import os
import re
import statistics
import subprocess
import sys

HOME = os.path.expanduser("~")
# The interpreter holding spaCy and the entailment model; both are compiled
# against one Python version, so they live apart from whatever runs slopcheck.
NLI_PYTHON = os.environ.get("SLOPCHECK_NLI_PYTHON") or os.path.join(
    HOME, ".claude", "slop-venv", "bin", "python3")

# ---------------------------------------------------------------- stylometry

_FENCE = re.compile(r"^\s*```")
_CLAUSE = re.compile(
    r"\b(and|but|so|because|which|that|while|where|when|if|though|since|meaning)\b", re.I)
_TRICOLON = re.compile(r"\b\w+\b,\s+\b[\w ]+\b,\s+and\s+\b")
# Doubt words. "may" is left out: it carries permission as often as doubt.
_DOUBT = re.compile(
    r"\b(maybe|might|could|perhaps|possibly|probably|likely|seems?|appears?|"
    r"arguably|somewhat|fairly|roughly|tends? to)\b", re.I)
# A clause that rates the one before it: ", which is useful", ", which matters".
_RATER = re.compile(
    r",\s*(which|and that|and this)\s+(is|was|are|makes|matters|means|helps|counts)\b", re.I)


def sentences(text):
    """The prose sentences of a draft: no code, no tables, no fences, no quotes."""
    out = []
    in_fence = False
    for line in text.splitlines():
        if _FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        line = line.strip()
        if not line or line.startswith(("|", ">", "#")):
            continue
        line = re.sub(r"`[^`]*`", "CODE", line)
        line = re.sub(r"\[[^\]]*\]\([^)]*\)|https?://\S+", "LINK", line)
        line = line.strip(" -*+")
        line = re.sub(r"^\d+[.)]\s+", "", line)
        for part in re.split(r"(?<=[.!?])\s+", line):
            part = part.strip()
            if len(part.split()) >= 5 and re.search(r"[a-z]{3}", part):
                out.append(part)
    return out


def _words(sentence):
    return [w for w in re.findall(r"[\w'-]+", sentence)]


def features(text, parse=False):
    """The stylometric features of a draft, or None when it holds too little prose.

    The parse-based four cost a spaCy load (about five seconds here), so they
    join only when asked, the way the entailment pass does.
    """
    sents = sentences(text)
    if len(sents) < 4:
        return None
    lens = [len(_words(s)) for s in sents]
    n = len(sents)
    extra = _spacy_doc(sents) if parse else None
    extra = extra or {}
    out = {
        "mean sentence length": statistics.mean(lens),
        "long (>25 words) %": 100 * sum(1 for l in lens if l > 25) / n,
        "commas per sentence": sum(s.count(",") for s in sents) / n,
        "clauses per sentence": statistics.mean(1 + len(_CLAUSE.findall(s)) for s in sents),
        "rule of three per 100": 100 * sum(1 for s in sents if _TRICOLON.search(s)) / n,
        "doubt words per 100": 100 * sum(len(_DOUBT.findall(s)) for s in sents) / n,
        "rating clauses per 100": 100 * sum(len(_RATER.findall(s)) for s in sents) / n,
    }
    out.update(extra)
    return out


def _spacy_doc(sents):
    """The four parse-based features, from slop_parse.py in the model interpreter.

    spaCy is compiled against one Python version, so it lives in the venv beside
    the entailment model and runs there. A missing interpreter or model returns
    None and the standard-library features stand on their own.
    """
    if not os.path.exists(NLI_PYTHON):
        return None
    helper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "slop_parse.py")
    try:
        proc = subprocess.run(
            [NLI_PYTHON, helper], input=json.dumps(sents),
            capture_output=True, text=True, timeout=60)
        return json.loads(proc.stdout) if proc.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


# His baseline, and the value past which a feature is worth a look. Both measured.
# The baseline is the pooled value over his verbatim samples. Every threshold sits
# above the highest value any single sample file of his reaches, so his own writing
# never flags. Where his range and the agent range overlap, the feature is printed
# with no threshold (999) rather than given one that would fire on him: sentence
# length separates the two corpora on average (12.7 against 17.7) and not per draft.
# Recompute both with --calibrate after adding samples.
# (baseline, flag above, what to vary)
BASELINE = {
    "mean sentence length": (11.3, 999.0, "split the long sentences; one idea each"),
    "long (>25 words) %": (4.8, 999.0, "any sentence needing three commas is two sentences"),
    "commas per sentence": (0.30, 0.75, "cut the subordinate clauses, or split the sentence"),
    "clauses per sentence": (1.54, 2.15, "one clause carries the fact; the rest explain it twice"),
    "rule of three per 100": (0.26, 3.0, "vary the grouping: two items, or four"),
    "doubt words per 100": (5.5, 20.0, "say what you measured, or say you did not check it"),
    "rating clauses per 100": (0.26, 3.0, "state the fact and stop; the reader weighs it"),
    # The four parse-based features, measured the same way over 76 agent drafts:
    # threshold at his highest sample file plus half again.
    "conj verbs per 100": (6.4, 18.5, "one fact a sentence; split at the 'and'"),
    "vague root verbs per 100": (18.4, 42.9, "name the action: what does it do, not what it is"),
    "long noun chunks per 100": (24.7, 60.5, "break the noun stack into a clause"),
    "same-shape runs per 100": (2.3, 8.1, "give each sentence in the run its own shape, or merge them"),
}

# Under this many sentences a rate per 100 is one occurrence talking, so nothing flags.
MIN_SENTENCES_TO_FLAG = 12


def stylometry_report(text, parse=False):
    """(lines, flagged) for a draft: one line a feature, marked when past threshold."""
    feats = features(text, parse)
    if feats is None:
        return [], 0
    enough = len(sentences(text)) >= MIN_SENTENCES_TO_FLAG
    lines, flagged = [], 0
    for name, value in feats.items():
        base, limit, fix = BASELINE.get(name, (0.0, 999.0, ""))
        over = enough and value > limit
        flagged += over
        mark = "!" if over else " "
        line = f"  {mark} {name:<24}{value:>7.2f}   his {base:.2f}"
        if over:
            line += f"   past {limit:g}: {fix}"
        lines.append(line)
    return lines, flagged


def calibrate(sample_dir=None):
    """Recompute the baseline from his verbatim samples, per file and pooled."""
    import glob
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import voice_paths
    sample_dir = sample_dir or voice_paths.samples_dir()
    paths = sorted(glob.glob(os.path.join(sample_dir, "*.md")))
    pooled, per_file = [], {}
    for path in paths:
        with open(path, encoding="utf-8") as fh:
            body = "\n".join(ln[2:] for ln in fh.read().splitlines()
                             if ln.startswith("> ") and not ln.startswith(">>"))
        if not body.strip():
            continue
        pooled.append(body)
        feats = features(body, parse=True)
        if feats:
            per_file[os.path.basename(path)] = feats
    whole = features("\n".join(pooled), parse=True) or {}
    print(f"pooled over {len(per_file)} sample files\n")
    print(f"{'feature':<24}{'pooled':>8}{'max file':>10}{'flag at':>9}")
    for name, value in whole.items():
        worst = max(f[name] for f in per_file.values())
        limit = BASELINE.get(name, (0, 0, ""))[1]
        print(f"{name:<24}{value:>8.2f}{worst:>10.2f}{limit:>9.2f}")
    return 0


# ---------------------------------------------------------------- entailment

# Splitting a sentence into the clauses that could repeat each other.
_SPLIT = re.compile(
    r",?\s*\b(?:and|but|so|meaning|which means|that is)\b\s*|;\s*", re.I)
NLI_MODEL = "cross-encoder/nli-MiniLM2-L6-H768"
NLI_THRESHOLD = 0.6


def clauses(sentence):
    parts = [p.strip(" ,.;:") for p in _SPLIT.split(sentence)]
    return [p for p in parts if len(p.split()) >= 3]


def candidates(text):
    """Sentences worth asking the model about: two clauses or more."""
    return [s for s in sentences(text) if len(clauses(s)) >= 2]


def entailment_report(text):
    """(lines, note): pairs of clauses where one already says the other.

    Returns an empty list and a one-line note when the model is not installed, so
    a machine without it runs the rest of the check unchanged.
    """
    todo = candidates(text)
    if not todo:
        return [], None
    if not os.path.exists(NLI_PYTHON):
        return [], (f"entailment skipped: no model runner at {NLI_PYTHON} "
                    f"(see SLOPCHECK-SOURCES.md)")
    helper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "slop_nli.py")
    try:
        proc = subprocess.run(
            [NLI_PYTHON, helper, NLI_MODEL, str(NLI_THRESHOLD)],
            input=json.dumps(todo), capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.SubprocessError) as exc:
        return [], f"entailment skipped: {exc}"
    if proc.returncode != 0:
        first = (proc.stderr or "").strip().splitlines()
        return [], f"entailment skipped: {first[-1] if first else 'runner failed'}"
    try:
        found = json.loads(proc.stdout)
    except ValueError:
        return [], "entailment skipped: runner returned nothing readable"
    lines = []
    for hit in found:
        lines.append(f"  ! said twice ({hit['score']:.2f}): {hit['sentence'][:110]}")
        lines.append(f"      {hit['a']!r}")
        lines.append(f"      already carries {hit['b']!r}")
    return lines, None


# ---------------------------------------------------------------- voice

def voice_report(text):
    """(line, note): where the draft sits between his writing and an agent draft.

    slop_voice.py scores it in the model interpreter. The line reads
    "VOICE 0.72 (grammar 0.80, style 0.64); above 0.61 flags 5% of his samples".
    A missing runner or model gives one note and no line, so the rest of the
    check runs unchanged. Nothing here fails a run.
    """
    if not os.path.exists(NLI_PYTHON):
        return None, f"voice skipped: no model runner at {NLI_PYTHON} (see SLOPCHECK-SOURCES.md)"
    helper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "slop_voice.py")
    try:
        proc = subprocess.run(
            [NLI_PYTHON, helper], input=text, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, f"voice skipped: {exc}"
    if proc.returncode != 0:
        first = (proc.stderr or "").strip().splitlines()
        return None, f"voice skipped: {first[-1] if first else 'runner failed'}"
    # The result is the last line: a library loading the model can print above it.
    last = (proc.stdout or "").strip().splitlines()
    try:
        found = json.loads(last[-1]) if last else {}
    except ValueError:
        return None, "voice skipped: runner returned nothing readable"
    if "voice" not in found:
        return None, found.get("note", "voice skipped")
    return (f"VOICE {found['voice']:.2f} (grammar {found['grammar']:.2f}, "
            f"style {found['style']:.2f}); above {found['flag_above']:.2f} flags 5% of his "
            f"samples and catches {found['caught_at_flag']:.0%} of agent drafts"), None
