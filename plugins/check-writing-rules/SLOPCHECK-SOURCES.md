# slopcheck.py sources

Every external source a rule in `slopcheck.py` draws on, with its licence and what was
used. `--test` runs every rule against the author's own writing samples before anything
here is added: a rule that fires on real writing does not ship, whatever the source says.

| Source | URL | Licence | What was used | Date fetched |
|---|---|---|---|---|
| Google developer documentation style guide | https://developers.google.com/style | [CC BY 4.0](https://developers.google.com/style#license) | General prose rules, adapted in `the document-style skill` and folded into CONFIRMED | pre-existing |
| "The load-bearing vocabulary of Claude" | https://louisabraham.github.io/load-bearing/ | not stated | Words whose rise in public PR text tracks Claude's arrival, folded into the buzzword/vocabulary rules | pre-existing |
| simonw's LLM cliché highlighter | https://github.com/simonw/tools/blob/main/llm-cliche-highlighter.html | [Apache License 2.0](https://github.com/simonw/tools/blob/main/LICENSE) | Structural clichés (turns-out opener, obituary/gestured-reveal, and three more added this pass: not-just, no-chain, echo-triad) | pre-existing; 08-09-2026 for the three new patterns |
| Wikipedia "Signs of AI writing" | https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing | [CC BY-SA 4.0](https://en.wikipedia.org/wiki/Wikipedia:Text_of_the_Creative_Commons_Attribution-ShareAlike_4.0_International_License) | The tells simonw's highlighter's second pattern group adapts from this guide | pre-existing |
| Microsoft Vale style, `Wordiness.yml` | https://raw.githubusercontent.com/errata-ai/Microsoft/master/Microsoft/Wordiness.yml | [MIT](https://github.com/errata-ai/Microsoft/blob/main/LICENSE) | Wordy-phrase swap list, minus swaps already covered by existing rules or fired on by the author's own samples | 08-09-2026 |
| write-good's weasel-word list, Vale port | https://raw.githubusercontent.com/errata-ai/write-good/master/write-good/Weasel.yml | [MIT](https://github.com/errata-ai/write-good/blob/master/LICENSE) | Weasel-word list, minus words already covered or fired on by the author's own samples | 08-09-2026 |
| spaCy | https://github.com/explosion/spaCy | [MIT](https://github.com/explosion/spaCy/blob/master/LICENSE) | Dependency parse behind four stylometry features (coordinated verbs, vague root verbs, long noun chunks, same-shape runs), run in the model venv under --deep and on document surfaces | 09-09-2026 |
| spaCy `en_core_web_sm` | https://github.com/explosion/spacy-models/releases/tag/en_core_web_sm-3.8.0 | [MIT](https://github.com/explosion/spacy-models/blob/master/LICENSE) | The English model those two features load | 09-09-2026 |
| sentence-transformers | https://github.com/UKPLab/sentence-transformers | [Apache License 2.0](https://github.com/UKPLab/sentence-transformers/blob/master/LICENSE) | `CrossEncoder`, the runner behind the entailment pass | 09-09-2026 |
| `cross-encoder/nli-MiniLM2-L6-H768` | https://huggingface.co/cross-encoder/nli-MiniLM2-L6-H768 | [Apache License 2.0](https://huggingface.co/cross-encoder/nli-MiniLM2-L6-H768) (`license: apache-2.0` on the model card) | The natural language inference model scoring one clause against another, 340 MB | 09-09-2026 |
| `rrivera1849/LUAR-CRUD` (Rivera-Soto et al., EMNLP 2021) | https://huggingface.co/rrivera1849/LUAR-CRUD, paper https://aclanthology.org/2021.emnlp-main.70/ | [Apache License 2.0](https://huggingface.co/rrivera1849/LUAR-CRUD) (`license: apache-2.0` on the model card) | The authorship embedding behind the voice reading's style scorer, 319 MB; needs `einops` | 09-09-2026 |
| scikit-learn | https://scikit-learn.org | [BSD 3-Clause](https://github.com/scikit-learn/scikit-learn/blob/main/COPYING) | TF-IDF and logistic regression behind both voice scorers | 09-09-2026 |
| GOV.UK style guide, "A to Z of GOV.UK style" | https://www.gov.uk/guidance/style-guide/a-to-z-of-gov-uk-style | [Open Government Licence v3](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/) | Vague-verb swap list ("facilitate", "leverage" and the rest), minus pairs already covered or fired on by the author's own samples | 08-09-2026 |

## Notes on the four ports added 08-09-2026

- **Microsoft Wordiness.yml**: of ~100 swap pairs, 91 survived after dropping ones already
  covered by the existing "long form of a short word" and buzzword rules (e.g. "in order
  to", "utilize", "prior to", "with regard to") and ones that fire on the author's own
  samples (e.g. "as a result of", "as per", "some of the", "whether or not"). Added as one
  CONFIRMED rule.
- **write-good Weasel.yml**: the original `btford/write-good` npm package has no
  standalone weasel-word list file at the path checked (`lib/weasel.js` does not exist in
  that repo; the weasel check ships via a separate `weasel-words` dependency not vendored
  in the repo), so only the Vale port was used. Of 24 tokens, 12 survived after dropping
  ones already covered (e.g. "clearly", "obviously" via the existing "difficulty rating"
  rule) and ones that fire on the author's own samples (e.g. "completely", "huge",
  "mostly", "very", "usually", "various", "tiny", "quite"). Added as one WATCHLIST rule.
- **simonw's cliché highlighter**: repo carries an Apache License 2.0 `LICENSE` file.
  Ported `not-just`, `echo-triad` and `no-chain` as WATCHLIST. `no-chain` is narrowed to
  3+ items: the JS version's 2-item threshold fires on the author's own ordinary paired
  writing ("no X or no Y"). `echo-triad` is rewritten from the JS version's shared-n-gram
  scan (no Python-regex equivalent) to a literal repeated tail phrase between two
  consecutive sentences, which is the common case the original catches.
- **GOV.UK style guide**: of the vague-verb "avoid X, use Y" list, 15 pairs survived after
  dropping ones already covered by the buzzword rule (e.g. "leverage", "utilise",
  "streamline", "robust") and ones that fire on the author's own samples (e.g. "click",
  "counter", "deploy", "focus", "impact", "progress", "tackle", "in order to", "hub").
  Added as one CONFIRMED rule.

## The two measured layers, added 09-09-2026

Both live in `slopmodels.py` and report as WATCHLIST, so neither can fail a run.

**Stylometry** needs nothing beyond the standard library and runs on every check, at
about 2 ms for a 400-word draft. It counts commas a sentence, clauses a sentence,
rule-of-threes, doubt words, and clauses that rate the one before them, then compares each
against the author's own pooled figure. Every threshold sits above the highest value any
single one of his sample files reaches, so `--test` and a check of his own writing stay
clean; the two features whose ranges overlap between his writing and an agent draft
(sentence length, long-sentence share) print with no threshold. `--calibrate` recomputes
the table from the voice plugin's `writing-samples/` folder. spaCy adds two more features when it imports
in the same interpreter, and its absence changes nothing else.

**Entailment** asks whether one clause of a sentence already carries another. It runs
under `--deep`, and by default for `--for pr`, `--for doc`, `--for notion` and
`--for ticket`. The model's dependencies are compiled against one Python version, so it
runs in its own interpreter rather than importing into slopcheck:

```sh
python3 -m venv ~/.claude/slop-venv
~/.claude/slop-venv/bin/pip install sentence-transformers
```

`slopmodels.py` looks for `~/.claude/slop-venv/bin/python3`, or whatever
`SLOPCHECK_NLI_PYTHON` names. With no interpreter there the pass prints one line saying
so and the rest of the check runs unchanged. The model downloads on first use and costs
about 9 s a draft after that, nearly all of it starting the interpreter and loading the
model. The threshold is 0.6: at 0.5 the prototype measured precision 1.0 and recall 0.40 over
15 said-twice sentences and 30 of the author's own, and 0.6 clears the one line in his
sample files that 0.5 flagged.
