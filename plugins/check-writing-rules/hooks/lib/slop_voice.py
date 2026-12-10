"""The voice score behind slopcheck: does this read as the author or as an agent draft?

Runs in the model interpreter (~/.claude/slop-venv) because it needs spaCy, scikit-learn
and a transformer. slopmodels.py starts it, feeds it the draft on stdin, and reads back
one JSON object.

Two scorers, averaged:

- grammar: the sequence of parts of speech (noun, verb, determiner, ...) as 1- to 3-grams,
  TF-IDF, logistic regression. It never sees a word, so it cannot ride the topic.
- style: the LUAR authorship embedding (Rivera-Soto et al. 2021, rrivera1849/LUAR-CRUD,
  Apache-2.0), logistic regression on top.

Both are fitted on the author's own samples against agent drafts written in his voice,
by `train`. Measured before this went in, on 217 of his texts against 244 drafts, five
folds split by source file: grammar 0.95 AUROC, style 0.96. Vocabulary carried the
topic and was left out on purpose; a small language model's perplexity added nothing.

    ~/.claude/slop-venv/bin/python3 slop_voice.py train
    echo 'draft text' | ~/.claude/slop-venv/bin/python3 slop_voice.py score

`train` reads the human side from the write-in-my-voice plugin's writing-samples folder (the quoted lines, `>>` lines
excluded as text he pasted) and the agent side from the drafts handed to him in the Claude
Code transcripts under ~/.claude/projects: fenced blocks opening with four backticks and
quoted runs inside assistant messages, 20 to 300 words, code-shaped ones dropped. Nothing
leaves the machine. The fitted model is written beside the venv, not into the repo, since
its weights come from private text; a machine without it runs the rest of slopcheck
unchanged and prints one line saying so.

The score is a reading, never a verdict: at the threshold that catches most agent drafts,
some of his own writing sits above it too. `train` records the threshold that flags 5% of
his samples, and `score` reports where the draft sits against it.

Loading the two models costs about 4.5 seconds and scoring a draft 0.1, so `score` hands
the draft to a scorer that stays resident: `serve` listens on a Unix socket beside the
model, loads once, and answers each draft. The first `score` after a quiet spell starts
it and waits. It quits after IDLE_SECONDS without a draft, and it quits at once when
macOS reports memory pressure, so it holds its 730 MB only while he is chatting and never
against the Windows VM or Docker. A draft that finds it gone gets one line saying so.
"""

import glob
import hashlib
import json
import os
import pickle
import re
import socket
import subprocess
import sys
import time
import warnings

warnings.filterwarnings("ignore")

HOME = os.path.expanduser("~")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import voice_paths  # noqa: E402

SAMPLES_DIR = voice_paths.samples_dir()
TRANSCRIPTS = os.path.join(HOME, ".claude", "projects", "*", "*.jsonl")
MODEL_PATH = os.environ.get("SLOPCHECK_VOICE_MODEL") or os.path.join(
    HOME, ".claude", "slop-voice-model.pkl")
SOCKET_PATH = MODEL_PATH + ".sock"
LUAR = "rrivera1849/LUAR-CRUD"
MIN_WORDS, MAX_WORDS = 20, 300
# Under this many words the two scorers have too little to go on.
MIN_SCORE_WORDS = 40
# How long the resident scorer waits for the next draft before freeing its memory.
IDLE_SECONDS = 600
# kern.memorystatus_vm_pressure_level: 1 normal, 2 warn, 4 critical.
PRESSURE_OK = 1
# How long the first draft waits for the scorer to load.
START_WAIT = 20.0

_CODE_HINT = re.compile(
    r"^\s*(import |from |def |class |const |let |var |function |#include|package |"
    r"public class|<\?php|SELECT |INSERT |UPDATE |CREATE TABLE)", re.M)


def words(text):
    return len(re.findall(r"[A-Za-z']+", text))


def clean(text):
    """Strip the formatting that says how a text was stored rather than who wrote it."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`[^`]*`", " ", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"(?m)^\s*>+\s?", "", text)
    text = re.sub(r"(?m)^\s*([-*•]|\d+[.)])\s+", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def looks_like_prose(text):
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines or _CODE_HINT.search(text):
        return False
    coded = sum(1 for ln in lines if re.search(r"[=${}|]", ln) or re.search(r"/[\w.-]+/[\w.-]+", ln))
    return coded / len(lines) <= 0.2


# ------------------------------------------------------------------ corpora

def human_texts():
    """(text, source) for every quoted run in the sample files."""
    out = []
    for path in sorted(glob.glob(os.path.join(SAMPLES_DIR, "*.md"))):
        run = []
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines() + [""]
        for ln in lines:
            if ln.startswith(">") and not ln.startswith(">>"):
                run.append(ln.lstrip("> ").rstrip())
                continue
            if run:
                text = clean("\n".join(run))
                if MIN_WORDS <= words(text) <= MAX_WORDS * 2:
                    out.append((text, os.path.basename(path)))
                run = []
    return out


def _fenced(text):
    return [m.group(1) for m in re.finditer(r"````+\s*\n(.*?)\n````+", text, flags=re.S)]


def _quoted(text):
    out, run = [], []
    for ln in text.splitlines() + [""]:
        if ln.startswith("> "):
            run.append(ln[2:])
            continue
        if len(run) >= 2:
            out.append("\n".join(run))
        run = []
    return out


def agent_texts():
    """(text, source) for every draft handed over in a transcript, deduplicated."""
    out, seen = [], set()
    for path in sorted(glob.glob(TRANSCRIPTS)):
        try:
            fh = open(path, encoding="utf-8", errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if entry.get("type") != "assistant":
                    continue
                content = entry.get("message", {}).get("content")
                if not isinstance(content, list):
                    continue
                for block in content:
                    if not isinstance(block, dict) or block.get("type") != "text":
                        continue
                    for chunk in _fenced(block.get("text", "")) + _quoted(block.get("text", "")):
                        chunk = chunk.strip()
                        if not (MIN_WORDS <= words(chunk) <= MAX_WORDS) or not looks_like_prose(chunk):
                            continue
                        digest = hashlib.sha256(chunk.encode("utf-8")).hexdigest()
                        if digest in seen:
                            continue
                        seen.add(digest)
                        out.append((clean(chunk), os.path.basename(path)))
    return out


# ------------------------------------------------------------------ features

def pos_strings(texts):
    import spacy
    nlp = spacy.load("en_core_web_sm", disable=["ner", "lemmatizer"])
    return [" ".join(tok.pos_ for tok in doc) for doc in nlp.pipe(texts, batch_size=32)]


def luar_embeddings(texts):
    import numpy as np
    import torch
    from transformers import AutoModel, AutoTokenizer
    tok = AutoTokenizer.from_pretrained(LUAR, trust_remote_code=True)
    model = AutoModel.from_pretrained(LUAR, trust_remote_code=True).eval()
    out = []
    with torch.no_grad():
        for text in texts:
            batch = tok([text], padding="max_length", truncation=True, max_length=512,
                        return_tensors="pt")
            batch["input_ids"] = batch["input_ids"].unsqueeze(1)
            batch["attention_mask"] = batch["attention_mask"].unsqueeze(1)
            out.append(model(**batch).squeeze().cpu().numpy())
    return np.array(out)


def _pos_pipeline():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    return make_pipeline(
        TfidfVectorizer(analyzer="word", token_pattern=r"[^ ]+", ngram_range=(1, 3),
                        min_df=2, sublinear_tf=True),
        LogisticRegression(max_iter=3000, C=1.0))


def _embed_pipeline():
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    return make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, C=0.5))


# ------------------------------------------------------------------ train

def train():
    import numpy as np
    from sklearn.base import clone
    from sklearn.metrics import roc_auc_score, roc_curve
    from sklearn.model_selection import StratifiedGroupKFold, cross_val_predict

    started = time.time()
    human = human_texts()
    agent = agent_texts()
    if len(human) < 50 or len(agent) < 50:
        print(f"not enough text to train: {len(human)} of his, {len(agent)} agent drafts "
              f"(50 each needed)", file=sys.stderr)
        return 2
    texts = [t for t, _ in human] + [t for t, _ in agent]
    groups = [s for _, s in human] + [s for _, s in agent]
    y = np.array([0] * len(human) + [1] * len(agent))
    print(f"{len(human)} of his texts, {len(agent)} agent drafts; fitting", file=sys.stderr)

    pos = pos_strings(texts)
    emb = luar_embeddings(texts)
    folds = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=0)
    pos_model, emb_model = _pos_pipeline(), _embed_pipeline()
    pos_oof = cross_val_predict(clone(pos_model), pos, y, groups=groups, cv=folds,
                                method="predict_proba")[:, 1]
    emb_oof = cross_val_predict(clone(emb_model), emb, y, groups=groups, cv=folds,
                                method="predict_proba")[:, 1]
    voice_oof = (pos_oof + emb_oof) / 2
    fpr, tpr, thr = roc_curve(y, voice_oof)
    at5 = np.where(fpr <= 0.05)[0][-1]
    measured = {
        "grammar_auroc": round(float(roc_auc_score(y, pos_oof)), 3),
        "style_auroc": round(float(roc_auc_score(y, emb_oof)), 3),
        "voice_auroc": round(float(roc_auc_score(y, voice_oof)), 3),
        "flag_above": round(float(thr[at5]), 3),
        "caught_at_flag": round(float(tpr[at5]), 3),
        "his_texts": len(human),
        "agent_drafts": len(agent),
        "trained": time.strftime("%Y-%m-%d"),
    }
    pos_model.fit(pos, y)
    emb_model.fit(emb, y)
    with open(MODEL_PATH, "wb") as fh:
        pickle.dump({"pos": pos_model, "emb": emb_model, "measured": measured}, fh)
    print(json.dumps(measured, indent=2))
    print(f"written to {MODEL_PATH} in {time.time() - started:.0f}s", file=sys.stderr)
    return 0


# ------------------------------------------------------------------ score

class Scorer:
    """Both models loaded once, scoring one draft at a time."""

    def __init__(self):
        import spacy
        from transformers import AutoModel, AutoTokenizer
        with open(MODEL_PATH, "rb") as fh:
            self.model = pickle.load(fh)
        self.nlp = spacy.load("en_core_web_sm", disable=["ner", "lemmatizer"])
        self.tok = AutoTokenizer.from_pretrained(LUAR, trust_remote_code=True)
        self.luar = AutoModel.from_pretrained(LUAR, trust_remote_code=True).eval()

    def score(self, text):
        import torch
        text = clean(text)
        if words(text) < MIN_SCORE_WORDS:
            return {"note": f"voice skipped: under {MIN_SCORE_WORDS} words"}
        pos = " ".join(tok.pos_ for tok in self.nlp(text))
        grammar = float(self.model["pos"].predict_proba([pos])[0, 1])
        batch = self.tok([text], padding="max_length", truncation=True, max_length=512,
                         return_tensors="pt")
        batch["input_ids"] = batch["input_ids"].unsqueeze(1)
        batch["attention_mask"] = batch["attention_mask"].unsqueeze(1)
        with torch.no_grad():
            emb = self.luar(**batch).squeeze().cpu().numpy().reshape(1, -1)
        style = float(self.model["emb"].predict_proba(emb)[0, 1])
        measured = self.model["measured"]
        return {
            "voice": round((grammar + style) / 2, 2),
            "grammar": round(grammar, 2),
            "style": round(style, 2),
            "flag_above": measured["flag_above"],
            "caught_at_flag": measured["caught_at_flag"],
            "trained": measured["trained"],
        }


def memory_pressure():
    try:
        out = subprocess.run(["sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
                             capture_output=True, text=True, timeout=2).stdout.strip()
        return int(out)
    except (OSError, ValueError, subprocess.SubprocessError):
        return PRESSURE_OK


def serve():
    """Stay resident, answer drafts on the socket, quit when idle or when memory is short.

    Two drafts arriving in the same second each start a scorer; the lock lets the
    first keep the socket and sends the second away before it loads anything.
    """
    import fcntl
    lock = open(SOCKET_PATH + ".lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 0
    if memory_pressure() > PRESSURE_OK:
        return 3
    scorer = Scorer()
    try:
        os.unlink(SOCKET_PATH)
    except OSError:
        pass
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(SOCKET_PATH)
    os.chmod(SOCKET_PATH, 0o600)
    server.listen(4)
    server.settimeout(IDLE_SECONDS)
    try:
        while True:
            try:
                conn, _ = server.accept()
            except socket.timeout:
                return 0
            with conn:
                text = _read_all(conn)
                if memory_pressure() > PRESSURE_OK:
                    conn.sendall(json.dumps(
                        {"note": "voice off: memory pressure, scorer unloaded"}).encode())
                    return 3
                try:
                    reply = scorer.score(text)
                except Exception as exc:  # one bad draft must not take the scorer down
                    reply = {"note": f"voice skipped: {exc}"}
                conn.sendall(json.dumps(reply).encode())
    finally:
        try:
            os.unlink(SOCKET_PATH)
        except OSError:
            pass


def _read_all(conn):
    chunks = []
    while True:
        part = conn.recv(65536)
        if not part:
            break
        chunks.append(part)
    return b"".join(chunks).decode("utf-8", "replace")


def _ask(text, timeout):
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.settimeout(timeout)
    client.connect(SOCKET_PATH)
    client.sendall(text.encode("utf-8"))
    client.shutdown(socket.SHUT_WR)
    return json.loads(_read_all(client))


def score(text):
    """Score through the resident scorer, starting it when it is not running."""
    if words(clean(text)) < MIN_SCORE_WORDS:
        return {"note": f"voice skipped: under {MIN_SCORE_WORDS} words"}
    if not os.path.exists(MODEL_PATH):
        return {"note": f"voice skipped: no model at {MODEL_PATH} (run slopcheck --train-voice)"}
    try:
        return _ask(text, timeout=30)
    except (OSError, ValueError):
        pass
    if memory_pressure() > PRESSURE_OK:
        return {"note": "voice off: memory pressure, scorer not started"}
    try:
        os.unlink(SOCKET_PATH)
    except OSError:
        pass
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "serve"],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
    deadline = time.monotonic() + START_WAIT
    while time.monotonic() < deadline:
        if os.path.exists(SOCKET_PATH):
            try:
                return _ask(text, timeout=30)
            except (OSError, ValueError):
                pass
        time.sleep(0.2)
    return {"note": "voice skipped: the scorer did not start in time"}


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "train":
        return train()
    if len(sys.argv) > 1 and sys.argv[1] == "serve":
        return serve()
    print(json.dumps(score(sys.stdin.read())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
