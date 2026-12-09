"""The parse-based features behind slopcheck's stylometry, for the model interpreter.

Runs under the same venv as the entailment runner, because spaCy's compiled
wheels follow one Python version and slopcheck has to keep working under any
other. slopmodels.py starts it, feeds it a JSON list of sentences on stdin, and
reads back one rate per 100 sentences for each feature.

Four features earned a place, each measured on the author's nine sample files
against 76 agent drafts and given a threshold no sample file of his reaches:

- conj_verb: a second verb coordinated onto the sentence's root ("kills it and
  restarts after..."), the shape of a sentence carrying two facts. The one
  feature that separates on the median rather than the tail.
- vague_root: the sentence's main verb is be, have, make, provide, ensure,
  allow or a sibling, so the sentence says something exists rather than what
  it does.
- long_noun_chunk: a noun phrase of four or more tokens, the stacked-noun
  shape ("the native helper restart budget reset").
- parallel_run_sents: three or more sentences in a row sharing a root lemma or
  an opening part-of-speech shape, which the regex layer cannot see since the
  repeated shape carries no repeated word.

    echo '["The helper starts and the app carries on."]' | \
        ~/.claude/slop-venv/bin/python3 slop_parse.py

Install: ~/.claude/slop-venv/bin/pip install spacy &&
~/.claude/slop-venv/bin/python3 -m spacy download en_core_web_sm.
Licences are in SLOPCHECK-SOURCES.md.
"""

import json
import sys

VAGUE_ROOTS = {"be", "have", "make", "provide", "ensure", "allow", "enable",
               "leverage", "utilise", "utilize", "perform", "facilitate"}


def root_of(doc):
    for token in doc:
        if token.dep_ == "ROOT":
            return token
    return None


def parallel_runs(roots, opens):
    """Sentences sitting in a run of three or more sharing root lemma or opening shape."""
    flagged = 0
    for seq in (roots, opens):
        i = 0
        while i < len(seq):
            j = i
            while j + 1 < len(seq) and seq[j + 1] == seq[i] and seq[i]:
                j += 1
            if j - i + 1 >= 3:
                flagged += j - i + 1
            i = j + 1
    return flagged


def main():
    import spacy
    sentences = json.load(sys.stdin)
    if not sentences:
        print("{}")
        return 0
    nlp = spacy.load("en_core_web_sm")
    docs = list(nlp.pipe(sentences, batch_size=64))
    n = len(docs)
    conj_verb = vague_root = long_chunk = 0
    roots, opens = [], []
    for doc in docs:
        root = root_of(doc)
        roots.append(root.lemma_.lower() if root is not None else "")
        real = [t for t in doc if not t.is_punct]
        opens.append(tuple(t.pos_ for t in real[:3]))
        conj_verb += sum(1 for t in doc if t.dep_ == "conj" and t.pos_ == "VERB" and t.head.dep_ == "ROOT")
        if root is not None and root.lemma_.lower() in VAGUE_ROOTS:
            vague_root += 1
        long_chunk += sum(1 for chunk in doc.noun_chunks if len(chunk) >= 4)
    print(json.dumps({
        "conj verbs per 100": 100.0 * conj_verb / n,
        "vague root verbs per 100": 100.0 * vague_root / n,
        "long noun chunks per 100": 100.0 * long_chunk / n,
        "same-shape runs per 100": 100.0 * parallel_runs(roots, opens) / n,
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
