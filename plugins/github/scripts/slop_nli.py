"""Score clause pairs for entailment, for slopcheck's --deep pass.

Runs in its own interpreter, because the model's dependencies are compiled against
one Python version and slopcheck has to keep working under any other. slopmodels.py
starts it with SLOPCHECK_NLI_PYTHON, feeds it a JSON list of sentences on stdin, and
reads back the pairs scoring over the threshold.

    echo '["Nothing calls it and nothing ships it yet."]' | \
        ~/.claude/slop-venv/bin/python3 slop_nli.py cross-encoder/nli-MiniLM2-L6-H768 0.6

Install: python3 -m venv ~/.claude/slop-venv && ~/.claude/slop-venv/bin/pip install
sentence-transformers. Licences are in SLOPCHECK-SOURCES.md.
"""

import itertools
import json
import re
import sys

SPLIT = re.compile(r",?\s*\b(?:and|but|so|meaning|which means|that is)\b\s*|;\s*", re.I)
LEAD = re.compile(r"^(is|are|was|were|can|does|do|has|have|keeps?|no longer|not|and)\b", re.I)
HEAD = re.compile(r"^((?:the|a|an|this|that|it|nothing|nobody|no\s+\w+)\s*\w*)", re.I)


def clauses(sentence):
    parts = [p.strip(" ,.;:") for p in SPLIT.split(sentence)]
    return [p for p in parts if len(p.split()) >= 3]


def subjectify(previous, current):
    """Give a bare verb phrase the subject of the clause before it.

    "it keeps no state" is a proposition; "keeps no state" is not, and the model
    scores a fragment as neutral whatever it says.
    """
    if LEAD.match(current):
        match = HEAD.match(previous)
        if match:
            return f"{match.group(1)} {current}"
    return current


def main():
    model_name, threshold = sys.argv[1], float(sys.argv[2])
    sentences = json.load(sys.stdin)
    pairs, index = [], []
    for sentence in sentences:
        parts = clauses(sentence)
        for i, j in itertools.combinations(range(len(parts)), 2):
            first, second = parts[i], subjectify(parts[i], parts[j])
            pairs.append((first, second))
            index.append((sentence, parts[i], parts[j]))
            pairs.append((second, first))
            index.append((sentence, parts[j], parts[i]))
    if not pairs:
        print("[]")
        return 0

    from sentence_transformers import CrossEncoder
    model = CrossEncoder(model_name)
    entail = next(k for k, v in model.config.id2label.items()
                  if v.lower().startswith("entail"))
    scores = model.predict(pairs, apply_softmax=True)

    best = {}
    for (sentence, a, b), score in zip(index, scores):
        value = float(score[entail])
        if value >= threshold and value > best.get(sentence, (0.0,))[0]:
            best[sentence] = (value, a, b)
    print(json.dumps([
        {"sentence": s, "score": v, "a": a, "b": b} for s, (v, a, b) in best.items()
    ]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
