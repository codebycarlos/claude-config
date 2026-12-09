#!/usr/bin/env python3
"""slopcheck — grep copy written as the author for known AI tells.

Two tiers, and the difference matters:

  CONFIRMED  Every rule that fires on every draft: the ones in WRITING-AS-ME.md (the write-in-my-voice plugin),
             each a real catch the author flagged in copy drafted for them, plus the Google
             developer documentation style rules from the document-style skill. Fix
             these silently, no need to ask.

  WATCHLIST  Famous AI tells that have NOT yet appeared in their copy. They are
             here to be caught, not obeyed. When one fires on real writing,
             show the author the line and the plain alternative and ask whether it
             should graduate into WRITING-AS-ME.md as a dated rule. Then move the
             pattern up to CONFIRMED.

The watchlist exists because bulk-importing someone else's banlist would bloat
WRITING-AS-ME.md (read on every copy task) to guard against tells that have never
occurred. Speculative patterns cost little here and a lot there.

Usage:
    python3 slopcheck.py draft.md [more.md ...]   # any draft, whoever it is written as
    python3 slopcheck.py -                        # check stdin
    python3 slopcheck.py --test                   # false-positive regression test
    python3 slopcheck.py --stats                  # what it has caught, from the log
    python3 slopcheck.py --trend [week|month]     # hit rate and reading grade over time
    python3 slopcheck.py --deep draft.md          # add the parse and entailment passes
    python3 slopcheck.py --for ticket --quick t.md # a document surface without them, for now
    python3 slopcheck.py --calibrate              # recompute the stylometry baseline

Three layers run, and the last line of a run names the ones that did. The rules above
are the first. The second is stylometry: the shapes that separate his own writing from
an agent draft, counted over the whole piece (commas a sentence, clauses a sentence,
rule-of-threes, doubt words, clauses that rate the one before them). It is stdlib-only and
costs a couple of milliseconds. The third is entailment, a model asked whether one
clause of a sentence already says what another says; it needs a separate install
(SLOPCHECK-SOURCES.md), runs under --deep and on a document surface, and says one line
and nothing else when the model is absent. Neither measured layer can fail a run: both
report as WATCHLIST.

This script detects phrasings and nothing else. The reading level is `readability.py`,
and length is measured by the Stop hook against a budget for the surface. There is no
combined score: one was built, tested against 118 replies the author disliked and 99 he
liked, and thrown out when every axis but length came out at chance.

Exit codes: 0 clean (or watchlist-only), 1 confirmed hits, 2 test failure.
No dependencies beyond the standard library.

Fixing a hit
------------
Open the file and rewrite the sentence. All this script can tell you is that a banned
phrase has gone, so a swap made without reading the result back passes and still ships
broken writing: a clause left pointing at something the swap deleted, or a sentence with
no main verb.

When a rule leaves no natural wording, take the alternative it suggests instead of
bending the sentence around the rule.

Every run that has hits ends with a "Who fixes this" line. A run whose hits are all
word swaps, and which is big enough to be worth the round trip, goes to a sonnet-worker
subagent, as does a rethink in a piece short enough to fit whole in its window. A
longer rethink, and anything long, stays with the session model. Follow the line
rather than deciding again.
"""

import argparse
import collections
import datetime
import fnmatch
import glob
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import slopmodels
except ImportError:
    slopmodels = None

HOME = os.path.expanduser("~")
import voice_paths  # noqa: E402  the private write-in-my-voice plugin holds the samples

SAMPLES_INDEX = voice_paths.samples_index()
SAMPLES_DIR = voice_paths.samples_dir()
SAMPLE_BASELINE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "slopcheck-sample-baseline.json")
LOG = os.path.join(HOME, ".claude", "slopcheck-log.jsonl")
# Records of what the author himself said, quoted so a later session can read the
# request back in his words. Checking them would ask us to rewrite his sentences,
# which is the one thing that would make the record useless. Same reason
# writing-samples/ is exempt. --no-ignore still forces a check.
MISS_LEDGER = os.path.join(HOME, ".claude", "miss-ledger.jsonl")
NEVER_CHECK = {LOG, MISS_LEDGER}

# (regex, label, plain alternative)
# The sources, also listed in the repo README under "Scripts":
#   - the "AI tells to avoid" section of WRITING-AS-ME.md, each a real catch
#   - the Google developer documentation style guide
#     (https://developers.google.com/style), adapted in the document-style skill
#   - "The load-bearing vocabulary of Claude"
#     (https://louisabraham.github.io/load-bearing/), the words whose rise in public
#     PR text tracks Claude's arrival
#   - simonw's LLM cliché highlighter
#     (https://github.com/simonw/tools/blob/main/llm-cliche-highlighter.html), whose
#     second group adapts Wikipedia's "Signs of AI writing"
#     (https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing)
# Keep in step with the first two: if a rule is added there, add the detectable part
# of it here.
#
# Full source list with licences: lib/SLOPCHECK-SOURCES.md.
#
# One tier, so every rule runs on every draft, copy written as the author included. The
# handful of style-guide rules that his own registers sanction ("TL;DR" and the rest of his
# shorthand, "please" in a request) are not here at all: his voice file names them as his,
# so a rule against them would fire on his real writing. Exclamation marks are his too, but
# Claude never adds one for him, so `exclamation_marks` catches them on outward copy and
# stays out of the sample self-test.
CONFIRMED = [
    (r"\b(it |this |that |which )?used to (be|carry|live|hold|sit|contain|have)\b|"
     r"\b(was|were) previously\b|\bpreviously (lived|sat|held|carried)\b|"
     r"\bwe (moved|split) (this|it|that) (out|off)\b|"
     r"\ban earlier (version|revision|iteration) of (this|the) "
     r"(pr|commit|branch|patch|file|function)\b|"
     r"\bthe (previous|earlier|old) (approach|version|implementation|shape)\b",
     "describing a former state",
     "describe the current state only, the reader cannot check the old one"),
    # The two exceptions permit one verbatim citation, the source title and its
    # URL in the README. Every other use of the metaphor is refused.
    (r"\bload.?(bearing|carrying|bear)\b(?!\s+vocabulary|/)",
     '"load-bearing"/"load-carrying" as a metaphor',
     'say what depends on it: "the build reads this one", "remove it and the hook stops firing"'),
    (r"(?<!is )\b(?:"
     r"(?:go|goes|went|gone)\s+on\b(?!\s+leave)|"
     r"(?:go|goes|going|went|gone)\s+(?:in\b(?!\s+the\s+right\s+place)|"
     r"into\b(?!\s+(?:making|a\s+desktop))|onto|under|at|inside|beside|above|below|there|here)\b|"
     r"(?:go|goes|went|gone)\s+to\s+(?!the\s+(?:customer|updater))"
     r"(?:the|a|an|that|this|its|their|your|each|every|whichever|[\w./-]+\.(?:md|py|json|ts))\b)",
     'a form of go before a place word, meaning put or applied ("the outline goes on that card")',
     'say what happens to the thing: "is added to", "is removed from", "belongs in", '
     '"is sent to", "sits in"'),
    (r"\bthe (useful|interesting|important|key|clever|real|"
     r"whole|tricky|hard|nasty|subtle|crucial|core|critical|neat|awkward|fun|main) "
     r"(part|bit|point|one|trick|thing|problem|issue|catch|half)\b",
     'a clause rating the thing before it ("the useful part" family)',
     "state the fact and stop, or give the concrete consequence"),
    (r"\bwhich(?:\s+one|\s+of\s+(?:the|these|those|them|the\s+two)(?:\s+\w+)?)?\s+"
     r"(?:(?:should|shall|will|would|must|does|do|did|can|could|has\s+to|needs?\s+to|ought\s+to)\s+)?"
     r"(?:win|wins|won|winning)\b",
     'framing two options as competitors ("which should win", "which wins", "which one wins")',
     'say what goes wrong and suggest the fix directly: "maybe say the minimum of 5 still applies"'),
    # The silver lining: bad news, then a tail turning it into an upside, so the
    # reader is told how to feel about it instead of what follows from it.
    (r"\bwhich (?:is|was) worth (?:having|doing|knowing|catching|ruling)\b|"
     r"\bthe good news\b|\bsilver lining\b|\bon the (?:plus|bright) side\b|"
     r"\bnot all bad\b|\bcould be worse\b|\bno harm done\b|\bthe upside\b|"
     r"[,;]\s+(?:which|and (?:that|this)|but (?:that|this))\s+(?:is|was)\s+"
     r"(?:a good (?:thing|sign)|no bad thing|the useful (?:part|bit|result)|"
     r"a (?:bonus|win)|useful|helpful|welcome|handy|fine)\s*[.!?,;]|"
     r"\b(?:the )?(?:failure|mistake|error|miss|bug|slip) (?:is|was) "
     r"(?:the |a )?(?:useful|helpful|interesting|instructive)\b",
     "bad news turned into an upside",
     "report the bad thing and stop; if something follows from it, say what"),
    # "Worth knowing" announces importance in place of the fact. The whole family
    # is now banned outright by the blanket rule below, so this one survives only
    # to name what the sentence was doing wrong.
    (r"(?:^|[.!?]\s+|[—;,]\s+)[Ww]orth "
     r"(?:knowing|noting|saying|flagging|repeating|stating|mentioning)\b|"
     r"\bwhich at least\b|\bnot a total loss\b|\bnot wasted\b|\bnot for nothing\b|"
     r"\bthat'?s still (?:a|the) (?:good|useful|real|strong)\b",
     "announcing that something matters instead of saying it",
     "state the fact on its own and let the reader rate it"),
    (r"\bdaft\b",
     '"daft", too casual for the author\'s register',
     'say what is wrong with it: "clumsy", "the long way round", or drop the judgement'),
    (r"\bdrift(s|ed|ing)?\b",
     '"drift", banned outright in any form',
     '"you stop following it", "it gets ignored", "the two copies diverge"'),
    (r"\bsettle(s|d)?\b|\bsettling\b|\bsettlement\b",
     'the word "settle"',
     'say what it ends up as: "comes out as", "ends up at", "is what we return"'),
    # "Marshal" is a real .NET class and "marshalling" the correct interop term,
    # so the ban is on the bare verb only: capitalised uses, the [MarshalAs] and
    # StringMarshalling attributes, and marshal(l)ing all stay legal.
    (r"(?<![A-Za-z.])marshals?(?![A-Za-z])(?!\s*[.(\]])",
     '"marshal" as a plain verb, which the author would never write',
     'say what is actually happening: "gather", "line up", "hand across", "convert"'),
    (r"\bbit(e|es|ing|ten)\b",
     '"bites"/"biting" as a metaphor for where something takes effect',
     'say what happens: "this is the case the rule catches", "this is the file it rewrites"'),
    (r"\b(is|are|was|were|be|been|being) \w+(ed|wn|ne|un|en) by\b",
     "passive voice with the actor demoted",
     "name who does the action, in the subject"),
    # The agentless cousin of the rule above, with a counterfactual tail: "it is
    # given up on rather than left waiting". Nobody does the action and the
    # second half names a thing that does not happen, so the sentence carries
    # one fact in the shape of two. The subject has to be a pronoun and the
    # tail has to follow within the clause: a bare agentless passive fires 28
    # times across the author's own samples, and "that are enforced rather
    # than" in his GOALS.md is a relative clause rather than this fault.
    (r"\b(?:it|this|they)\s+(?:is|are|was|were)\s+\w+(?:ed|en)\b"
     r"[^.;\n]{0,40}?\b(?:rather than|instead of)\b",
     "an agentless passive with a counterfactual tail",
     "name who does the action, and say what happens rather than what does not"),
    (r"\b(?:un)?deserv\w*\b",
     'the word "deserves" in any form',
     'say what follows: "so it can be checked", "read this one first", "it needs a second pair of eyes", or cut the clause'),
    (r"\bcheap(ly|er|est)?\b",
     'the word "cheap"',
     '"easy": "easy to cover", "easy either way", "an easy fix"'),
    (r"\bthe (big|biggest|hard|hardest|interesting|fun|real|proper|nasty|tricky|clever|"
     r"important|key|main|obvious|painful|ugly|awkward|worst|best|quick|surprising|"
     r"expensive) (one|win|catch|problem)\b",
     "ranking an item before showing it",
     "name the thing and let its content rank it, or give the actual measure"),
    (r"\bwhere (it|we|this|that|they) (landed|netted out|shook out|ended up|came out)\b|"
     r"\bhow (it|we|this|that) (landed|netted out|shook out|ended up)\b|"
     r"\bnetted out\b|\bshook out\b",
     '"where it landed" for an outcome',
     '"where it stands", "what\'s shipped", "the current state", "results"'),
    (r"\bland(?:s|ed|ing)?\b",
     '"land"/"lands"/"landed"/"landing" for something arriving or taking effect',
     '"come in", "arrive", "get in", or say what happens: "merged", "shipped"'),
    (r"\bwir(e|es|ed|ing)\b",
     '"wire"/"wires"/"wired"/"wiring" for connecting or setting up code',
     '"registers", "attaches", "hooks up", "connects", or say what the code does'),
    (r"^\s*good news\b|\bgood news[,:]|\bbad news first\b|\bthe good news\b",
     "announcing how to feel before giving the fact",
     "open with the fact itself"),
    (r"\bthe other side of (the coin|it)\b|\b(on )?the flip side\b|"
     r"\bthere'?s a tension here\b|\bpull against each other\b",
     "staging a point as a balanced two-hander",
     "just say the second thing"),
    (r"\b(this|that) (was|is) a (real|genuine|proper) one\b|\bthis one'?s legit\b|"
     r"\ba (real|proper) (find|catch)\b",
     "grading the reviewer's finding",
     "answer the comment and stop"),
    (r"\bworth a (go|test|try|look|shot|punt)\b|\bkeep an eye on\b|"
     r"\b(have|take) a look (when|if|at some point)\b|(?<!let me )(?<!I'll )(?<!I will )\bgive it a (go|try)\b|"
     r"\bworth (checking|revisiting|a second look)\b|"
     r"\bmight be worth (a )?(look|checking|revisiting)\b",
     "telling the reader to act on what you just told them",
     "putting it in the message already marks it, so state it and stop"),
    (r"\bchurn(s|ed|ing)?\b",
     'the word "churn"',
     'say what actually happens: "changes every time", "keeps changing", '
     '"gets rewritten on every push", "noise in the diff"'),
    (r"\bfirst stop\b|\bfirst port of call\b",
     '"first stop" standing in for a first thought',
     '"was my first thought", "the first place I looked"'),
    (r"\bp[- ]?values?\b|\bstatistically significant\b|\bconfidence interval\b|"
     r"\bp\s*[<>=]\s*0?\.\d+",
     "statistics vocabulary in a result summary",
     'give the finding: "faster", "made no difference", "too noisy to tell"'),
    (r"\bnothing gates\b|\bverdict is null\b|\bnull verdict\b|\bp-?floor\b|"
     r"\bbuild fact\b",
     "bench harness vocabulary leaking into a report",
     'plain words: "no difference", "slower", "the build itself"'),
    (r"\bharness(es|ed|ing)?\b",
     '"harness" in any form',
     'name the thing: "benchmark", "test setup", "the script that runs both versions"'),
    (r"\b(needs?|needed|requires?|required) no human \w+|\bhuman captioners?\b",
     '"needs no human X" standing in for the benefit',
     'say what the reader gains: "without booking a stenographer", "keeps events accessible"'),
    (r"\bstaged (plan|roadmap|rollout|approach|delivery)s?\b",
     '"staged plan" and its kin',
     'say "the plan" or name the stages'),
    (r"\bplain[- ]English (version|summary|write-?up|explainer)s?\b",
     '"a plain-English version" of a document',
     'say who it was for: "a write-up for Product"'),
    (r"\bnon-monotonic\b|\bmonotonic(ally)?\b|\bnon-linear(ly)?\b|\bstochastic\b|"
     r"\bheteroscedastic\b",
     "statistics/maths jargon standing in for the plain finding",
     '"it did not get more reliable as the delay grew", "the failures did not follow a '
     "clean pattern\""),
    (r"\bnot \w[^,.]{0,45}, (it|that|this) is\b|"
     r"\bnot only \w[^,.]{0,45},? but (also )?\w",
     'the corrective "not X, it is Y" shape, including "not only X but also Y"',
     "say the positive thing, once per document at most"),
    # A claim, then a comma, then a second clause whose verb does no work: "the
    # type allows", "the rule means". His own compound sentences carry a verb
    # that does something ("the PR introduced them", "the editor state must
    # revert"), which is what the weak-verb list separates.
    (r",\s+(?:and|while|plus|whereas)\s+(?:the|a|an|its|this|these|those)\s+\w+\s+"
     r"(?:is|are|was|were|means|allows?|makes?|leaves?|gives?|shows?|covers?|"
     r"permits?|reflects?|becomes?|remains?|stays?|seems?|appears?|serves?|"
     r"ensures?|determines?|dictates?|governs?|requires?|needs?)\b",
     "second clause after a comma whose verb does no work",
     "split it in two, or drop the tail: the first clause already said it"),
    (r"\bshapes?\b|\bshaped\b|\bshaping\b|\bmisshapen\b",
     'the word "shape" in any form',
     'say the literal thing: "layout", "design", "structure", "form of the sentence", "what it looks like", "set", "decided"'),
    (r"\bclocks?\b|\bclocked\b|\bclocking\b|\bclockwise\b|\bo'clock\b",
     'the word "clock" in any form',
     'name the thing being timed: "the start-up time", "the wait on each word", "how long a dictation takes to begin"'),
    (r"\bcosts?\b|\bcosted\b|\bcosting\b|\bcostly\b|\bcost-\w+",
     'the word "cost" in any form',
     'say what actually happens: "takes a turn", "adds a restart", "the invoice", "she pays for it", "£40", "a second round of CI"'),
    # Blanket ban at the author's request: "is worth" sounds like an AI tell to him,
    # and the narrow patterns above only ever caught the phrasings he had seen.
    (r"\bworth\b|\bworthy\b|\bworthwhile\b|\bworthless\b|\bunworthy\b|"
     r"\bnoteworthy\b|\bworthiness\b|\bworth-\w+|\w+worthy\b",
     'the word "worth" in any form',
     'say what follows from it: "read this one first", "it pays for itself in a week", '
     '"£40", "I would do it", "this is the one to fix", or cut the sentence'),
    # Blanket ban at the author's request: "reads as" sounds machine-written to him,
    # in every tense and person.
    (r"\b(?:read|reads|reading)\s+as\b",
     '"reads as" in any form',
     'say what it is or what the reader takes it for: "has not started", "counts as", '
     '"looks like a log line", "sounds machine-written"'),
    # His own writing ends clauses with ", not X" four times in the samples, so the
    # bare shape stays on the watchlist; the abstract-noun version is the tell.
    (r",\s*not (?:an? |the )?(?:assumption|guess|hunch|opinion|feeling|story|slogan|"
     r"theory|afterthought|accident|coincidence|hope|wish|belief|intuition|vibe)s?\b",
     'the "X, not an assumption" contrast tail',
     "keep the half that carries the fact and drop the one it corrects"),
    (r"\bcuts? (against|across|both ways)|\bcutting (against|across)\b|"
     r"cuts harder",
     'the "cuts" family',
     '"works against", "conflicts with", "the same problem applies to", "on the other hand"'),
    (r"underscor(es|ing) (the|a|an|its|his|her|their|how|why)\b|"
     r"highlighting (its|the)|reflecting (broader|the)|"
     r"contributing to the|showcasing|"
     r", (emphasi[sz]ing|demonstrating|illustrating|signal(l)?ing|solidifying|"
     r"cementing|reinforcing|underlining) (its|his|her|their|our|the|a|an|how|"
     r"that|what)\b",
     'superficial "-ing" analysis',
     "cut the trailing clause"),
    (r"worth (stating|saying|noting|flagging|mentioning|naming)|worth calling out|"
     r"to be clear|let me be direct|plainly put|stating plainly|"
     r"it'?s important to (note|remember|understand) that|"
     r"\bno point (pretending|sugar-?coating)\b|\bin fairness\b|"
     r"\bI (will not|won'?t) pretend\b|\b(let'?s|I'?ll) be (honest|blunt|real)\b|"
     r"(?:^|[.!?]\s+)(Honestly|Frankly|Truthfully|Look),",
     "candour preamble",
     "delete the preamble, open with the claim"),
    (r"\bdelv(e|es|ed|ing)\b",
     '"delve" for "look at"',
     '"look at", "cover", "get into"'),
    (r"\b(rich |vast |vibrant )?tapestry\b|\bboast(s|ed|ing)?\b|"
     r"\b(digital|ever-?evolving) landscape\b|\bin today'?s (fast-paced|"
     r"ever-?evolving) (world|landscape)\b",
     "prestige-metaphor filler (tapestry/landscape/boasts/generic opener)",
     'name the actual thing: "has", "includes", or the real subject'),
    (r"\bstudies show\b|\bexperts agree\b|\bresearch suggests\b|"
     r"\b(experts|critics|observers|scholars|analysts|commentators) "
     r"(have |often |widely )?(argu|not|suggest|believ|agree|contend|observ|"
     r"caution|claim|cit)\w*\b|"
     r"\bindustry reports? (suggest|indicate|show)\w*\b",
     "unsourced authority claim",
     "name the actual source, or cut the claim"),
    # "exercise" as a verb for running code or a feature ("tests exercise the
    # flag"). His own noun use ("a pointing exercise") stays, so the rule wants
    # a determiner after the verb.
    (r"\bexercis(e|es|ed|ing) (the|a|an|every|each|all|this|that|its|their|our|both|those|these)\b",
     'the word "exercise" as a verb',
     'say what the tests or the code do: "run with the flag on", "cover", "hit"'),
    # Blanket ban at the author's request: "gate" as verb or metaphor in any form,
    # "ungated" included. "Gateway" is a different word and does not match.
    (r"\b(un)?gat(e|es|ed|ing)\b",
     'the word "gate" in any form',
     'say what happens: "CI fails", "the merge is blocked", "runs only when X"'),
    # "hold" for something being true, valid or in force. The literal senses
    # (holding data, holding a licence, "hold fire", holding things up) are
    # everywhere in the author's own writing, so this stays narrow: the fixed
    # idioms, and the abstract-subject shapes where nothing is being held.
    (r"\bhold(s|ing)? (true|up|water)\b|"
     r"\b(can|cannot|can'?t|could|couldn'?t|will|won'?t|would|wouldn'?t|does|"
     r"doesn'?t|no longer|still|only) (not )?holds?\b"
     r"(?! (fire|off|on|up|onto|back|down|the|a|an|it|them|us|me|you|your|our|"
     r"their|his|her|its)\b)|"
     r"\bholds? (only|still|in chat|for now|throughout|anywhere|everywhere)\b|"
     r"\b(assumption|premise|rule|claim|argument|logic|framing|point|thesis|"
     r"reasoning|guarantee|protection|distinction|principle|analogy)s? "
     r"(that )?(still |only |no longer )?holds?\b",
     '"hold" for something being true, valid or in force',
     'say what happens: "that is true for a chat box", "the rule works there", '
     '"it stops working once", "where we can put a control"'),
    (r"(arrives?|arrived|comes?|came) as a surprise|nasty surprise|"
     r"catch (you|us|anyone|people) (out|off guard)|blindside|"
     r"take(s|n)? (you|us) by surprise|doesn'?t catch",
     "surprise-softener",
     "state the thing and stop"),
    (r"rid(e|ing) along|piggyback|sneaking it in on the back of",
     'the "ride along" freight metaphor',
     '"keeping it separate", "better off decided on its own"'),
    (r"\brid(e|es|ing)\s+(through|down|up|all the way)\b",
     'the "rides through" metaphor for a value passing between layers',
     '"makes it through", "is passed through", "is passed down"'),
    (r"\bspells\b",
     'the verb "spells"',
     '"writes", "does", "says", "sets out"'),
    # Blanket ban at the author's request: "in the field" for real customer use, and
    # the field- compounds that carry the same metaphor. A literal reference to a text
    # box says which one ("in the focused field", "in the search field"), so the bare
    # phrase is always the metaphor.
    (r"\b(?:out\s+)?(?:in|into|from|to)\s+the\s+field\b|"
     r"\bfield[\s-](?:report|reports|reporting|testing|tested|test|tests|trial|trials|"
     r"use|usage|data|failure|failures|conditions|feedback|evidence)\b",
     '"in the field" and the field- compounds, banned in any form',
     'say where: "on customer machines", "once it is released", "in real use"'),
    (r"\bprose\b|\bprosy\b|\bprosaic\w*\b",
     'the word "prose"',
     '"text", "the description", "writing it out longhand", or drop it'),
    (r"pin(s|ned|ning)?\s+(the\s+|this\s+|that\s+|it\s+)?"
     r"(behaviours?|behaviors?|change|contract|invariant|semantics|down)\b|"
     r"nothing (pins|pinning) it",
     'the "pin" metaphor for holding behaviour in place',
     '"the test covers it", "the test fails if that changes", "work out the cause"'),
    (r"earn(ing|s|ed)? (its|their) keep|earn(ed)? their cost|paying for themselves|"
     r"worth their salt",
     'the "keep" idiom',
     '"whether they catch anything", "whether they\'re useful"'),
    (r"prosod(y|ic)",
     'the word "prosodic"',
     '"it\'s not about the pause", "whether the words form a finished sentence"'),
    (r"\bwedg(e|ed|ing|es)\b",
     'the word "wedged"',
     '"gets stuck", "fails on creation and never recovers"'),
    (r"\bestates?\b",
     'the word "estate" for the machines a customer manages',
     '"customer devices", "locked-down devices", "the customer network", "the organisation"'),
    (r", and it'?s not (just|only)\b|"
     r", and it'?s (spreading|everywhere|getting worse|been like that)\b|"
     r", and (that|this)'?s the (concerning|worrying|scary|telling) (bit|part)\b|"
     r", and (it|that)'?s why (it|this) matters\b",
     "tacked-on significance clause (\"oh and here's why this matters\")",
     "give the second half its own sentence with the actual fact, or cut it"),
    (r", and (they|these|the two|the answers?|each|both) ?\w{0,8} ?"
     r"(are|is|have|has|get|need|point|pull|go|end up|couldn'?t be|could not be)\b"
     r"[^.!?]{0,40}\b(different|opposite|not the same|nothing alike|"
     r"different (answers?|directions?|stories|places))\b|"
     r"\b(and|but) (they|these|the two) (are|were)? ?"
     r"(very |completely |wildly |entirely |quite |radically )?different\b|"
     r"^\s*(two|three|four) (separate|different|distinct|things|parts)\b[^.!?]{0,60}, and\b|"
     r"\b(this|it) (breaks|splits) down into (two|three|four)\b|"
     r"\bthere are (two|three|four) (things|parts|halves|sides|reasons|problems) "
     r"(here|to this|for this)\b|"
     r"(?:^|(?<=[.!?])\s+)(two|three|four|five) (quick |main |big |key |separate |further )?"
     r"(wins|things|takeaways|reasons|points|parts|benefits|upsides|problems|"
     r"catches|caveats|asks|notes|thoughts|ideas|questions|angles|options|failures|"
     r"risks|gotchas|surprises|findings|themes|patterns|changes|fixes|bugs|blockers|"
     r"properties|factors|items|considerations|steps|ways|places|names)\s*[:.]|"
     r"\b(two|three|four|five) (things|reasons|points|parts) (to|here|worth|matter)\b|"
     r"^\s*#{0,6}\s*(two|three|four|five)\b(?![-\w])[^.!?]{0,40}$|"
     r"<h[1-6][^>]*>\s*(two|three|four|five)\b|"
     r"(?:^|(?<=[.!?])\s+)(two|three|four|five|six|seven|eight|nine)\s+\w+\s+that\s+"
     r"(matter|matters|apply|applies|counts?|stand(?:s)? out)\s*,\s*\w+\s+that\s+"
     r"(does not|doesn'?t|do not|don'?t)\b|"
     r"(?:^|(?<=[.!?])\s+)(two|three|four|five|six|seven|eight|nine)\s+\w+\s*,\s*"
     r"(one|two|three|four|five|six|seven|eight|nine)\s+of them\s+\w+[.!?]|"
     r"^(different|same|two|three|four|five|six)\s+\w+(\s+\w+){0,3}\s*,\s*(and\s+)?"
     r"(only|neither|none|both|the rest|all)\b[^.!?]*[.!?]$|"
     r"^(same|different)\s+\w+\s*,\s*(same|different)\s+\w+[.!?]$",
     "announcing a contrast, count or structure before showing any of it",
     "delete the line and start on the first real thing, the reader finds out by reading"),
    (r"half (right|true|wrong)\b|the half (that|which)\b|"
     r"half of (that|it) is (true|right|wrong)\b|partly (right|true)\b|"
     r"not (entirely|completely) wrong\b|\bpartly\s*[,.]|"
     r"^half of (it|that)\b[^.!?]{0,30}[,.]|"
     r"half[- ](tested|verified|checked|answered|measured|done)\b|"
     r"\bpart(ly|ially) (tested|verified|checked|answered|measured)\b|"
     r"the two halves (differ|are different|behave differently)|"
     r"\b(yes|no)\b[^.!?]{0,25}[,.]?\s*(but|and|though)\s+not\b|"
     r"\bnot the (part|bit|one|thing|half)s?\b[^.!?]{0,20}\b(you|he|she|they|i)\b",
     'the "half right" split',
     "say which bit is off and why, or take them as separate points"),
    (r"(have|had|has) not (written|built|done|tested|tried|run) (it|this|that)[^.!?]{0,60}"
     r"(because|since|as)[^.!?]{0,60}(could ?n.?t|cannot|can.?t|was ?n.?t able to) "
     r"(verify|test|check|confirm|prove)|"
     r"(could ?n.?t|cannot|can.?t) (verify|test|check|confirm) it[^.!?]{0,40}"
     r"so (i|we) (have |'ve )?(left|leaving|not|did ?n.?t)\b|"
     r"an unverified [a-z ]{0,30}is worse than",
     "shipping the work unfinished and handing over the decision instead",
     "finish the check, or say it is blocked and ask, before the draft goes out"),
    (r"here'?s (the thing|where|why|what)\b|"
     r"(but|and) (here'?s|there'?s) (the|a) (catch|problem|twist|kicker|rub|snag)|"
     r"where it gets (interesting|weird|messy|fun|ugly|worse|hairy)|"
     r"it gets (worse|weirder|messier|uglier)|the (real|actual) (kicker|twist)|"
     r"wait for it\b",
     "dramatic build-up",
     "delete the line, open with the actual content"),
    (r"the honest (move|thing) (is|here)|(is|was) worth crediting|"
     r"to (its|their|his|her) credit\b|"
     r"which (is|makes) (the (rest|argument)|it) (credible|stronger)|"
     r"makes the rest credible",
     "meta-commentary praising the argument",
     "delete it, the sentence should be about the subject"),
    (r"as (mentioned|noted|said|described|discussed|shown) "
     r"(above|below|earlier|previously)|"
     r"to (recap|summarise|summarize|reiterate)\b|"
     r"\bin (summary|short|closing|conclusion)\b|\bas a reminder\b|"
     r"\brestating\b|\brecapping\b|\bsee (above|below)\b|"
     r"\bthe (table|section|diagram|list|command|example|snippet|figure|chart|block|"
     r"paragraph|heading|note|screenshot|output) (above|below)\b",
     "saying the same thing twice, or pointing at a position instead of a name",
     "make the point once, in the place it is most useful, and name the thing you mean"),
    (r"\bthe (other|second|first|remaining|missing|latter|former) half\b|"
     r"\b(its|their|the) counterpart\b",
     "naming a thing by its position in a pair instead of naming it",
     'say what it is and where it runs: "serveNativeHelper, which the helper '
     'process runs"'),
    (r"by a (country )?mile\b|by miles\b|by a long (way|shot|chalk)\b|"
     r"by some margin\b|by a distance\b",
     'the "by a mile" intensifier',
     "give the actual comparison, or just drop it: \"half the time\", \"one line vs four files\""),
    (r"and it('?s| is) (a )?(big|serious|nasty|important|significant|major|real) "
     r"(one|problem|issue|deal|catch)|"
     r"and it('?s| is) not (a )?small|th(is|at) is the important (bit|part)|"
     r"and (this|here) is where it gets|"
     r"in a way that matter(s|ed)|and that matters\b|"
     r"which is the (worrying|concerning|important|real|actual) (part|bit|problem|issue)|"
     r"and (it|that)'?s the (kicker|killer)\b|"
     r"that'?s the bit that (stings|hurts|matters)",
     "severity aside telling the reader how much to care",
     "cut the clause, let the next sentence prove it"),
    (r"\b(this|that|it|which) matters\b|\bmatters because\b|\b(every|each) \w+ matters\b|"
     r"(?:^\s*(?:[-*+]\s+|\d+[.)]\s+)?|(?<=[.!?;])\s+)(critically|importantly),|"
     r"\bmake no mistake\b|\bcannot be overstated\b|"
     r"\bbears repeating\b|\bkey point:|\bthe important thing\b|"
     r"\bthe crucial (part|bit)\b",
     "'X matters' rating the point instead of making it",
     "say the concrete consequence: what breaks or changes without it"),
    (r", and (that'?s|it'?s) (the|a) (problem|point|catch|issue|whole point)|"
     r", and it'?s deliberate|"
     r"\bthat'?s what the \w+ is for\b|"
     r"\bthat'?s the missing piece\b|"
     r"\bthat'?s the whole (point|feature|thing)\b",
     "comma-then-punchline / payoff sentence",
     "write the halves in natural order, statement then reason, nothing held back"),
    (r"\bI['’]?d (assumed|expected|thought)\b|"
     r"\bI (had|have) (assumed|expected|thought)\b|"
     r"\bI (assumed|expected|thought)\b|"
     r"my initial (read|assumption) was|I was wrong about",
     "putting an assumption in the author's mouth",
     "state the finding on its own, he never made the assumption"),
    (r"wrong end of the stick|"
     r"\b(shout|let me know|tell me|say something|point it out) if "
     r"(I'?ve (got|read|misjudged|misread)|I'?m|this is|any of (this|it) is)\b"
     r"[^.?!\n]{0,40}\b(wrong|off|misread|mistaken|backwards|misjudged)\b|"
     r"happy to be told I'?m (way )?off|correct me if I'?m wrong|"
     r"if I'?ve (got|read) (this|it|any of this) wrong|if I'?ve misread",
     "insecure closer undercutting the whole piece",
     "end on the last real point, attach doubt to the specific claim instead"),
    # Skips a dash inside an inline code span, which quotes literal output.
    (r"[‒–—―](?=(?:[^`]*`[^`]*`)*[^`]*$)",
     "en/em dash",
     "commas, parens, hyphens or '..'"),
    # From "The load-bearing vocabulary of Claude"
    # (https://louisabraham.github.io/load-bearing/): the thousand words whose rise in
    # public PR text tracks Claude's arrival. Only the distinctive top of the cluster
    # is here, banned in every inflection at the author's request. The ordinary words
    # in it (nothing, nobody, worse, never, exactly) are tells by rate, not by
    # presence, which a per-line grep cannot judge. The cluster's top word,
    # "load-bearing", plus "drift", "wedged", "gate"/"ungated", "cheap", "prose" and
    # "the honest move" were already confirmed rules before the report. "lever" and
    # "legitimately" sat in two samples; the author had those quotes reworded so the
    # words could be banned.
    (r"\b(byte|bit)-(identical|exact|identity)\b|\bbyte-for-byte\b|"
     r"\bmutation-\w+\b|"
     r"\bre-(deriv|verif|measur|check)\w*\b|"
     r"\broot-caus\w*\b|\badversarial(?!-reviewer)\w*\b|"
     r"\b(empirical|provabl)\w*\b|"
     r"\b(falsif|refut)\w+\b|\bvacuous(ly)?\b",
     "verification-ritual vocabulary (load-bearing cluster)",
     'plain words: "the same bytes", "checked it again", "proved wrong", "says nothing"'),
    (r"\b(chokepoints?|backstops?|tripwires?|carve-outs?|ratchet(s|ed|ing)?|levers?)\b|"
     r"\bpaper(s|ed|ing)? over\b|\bmachinery\b|\bseams?\b",
     "machinery metaphor (load-bearing cluster)",
     "name the actual thing: the config flag, the check, the shared code path"),
    (r"\b(plainly|quietly|loudly|outright|merely|genuinely|deliberately|legitimately)\b",
     "drama adverb (load-bearing cluster)",
     "cut it, or say the concrete thing it was softening"),
    (r"\bsurviv\w*\b",
     '"survives" for something staying correct (load-bearing cluster)',
     '"still passes after", "keeps working across", "nothing there changes it"'),
    # From simonw's LLM cliché highlighter
    # (https://github.com/simonw/tools/blob/main/llm-cliche-highlighter.html), whose
    # second group is adapted from Wikipedia's "Signs of AI writing"
    # (https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing). Only what no rule
    # here already catches; its structural detectors (chained "no X, no Y", echoed
    # sentences, stacked questions, repeated openers) overlap with parallel_openings()
    # and the announcing-a-count rule, so they stay out.
    (r"\b(meticulous(ly)?|pivotal|intricate(ly)?|intricacies|interplay|"
     r"garner(s|ed|ing)?|bolster(s|ed|ing)?|vibrant|bustling|multifaceted|"
     r"commendable)\b",
     "AI vocabulary word (Wikipedia list)",
     'the plain word: "careful", "important", "detailed", "get", "support", "busy"'),
    (r"\bnestled (in|on|among|between|along|at)\b|\bin the heart of\b|"
     r"\bhidden gem\b|\bmust-(visit|see|try)\b|\bbreathtaking\b|"
     r"\bstunning (views?|scenery|architecture|backdrop)\b|"
     r"\brich (cultural |historical )?(heritage|history)\b",
     "promotional boilerplate (Wikipedia list)",
     "say where it is and what it does"),
    (r"\bplay(s|ed|ing)? (a|an) (\w+ )?(crucial|pivotal|vital|key|significant|"
     r"central|critical|important) role\b",
     '"plays a crucial role" (Wikipedia list)',
     'say what it does: "handles X", "decides Y"'),
    (r"\b(stands?|stood|serves?|served|serving|standing) as (a|an) (\w+ )?"
     r"(testament|reminder)\b|"
     r"\b(is|was|are|were|remains?) a (\w+ )?testament to\b",
     '"stands as a testament" (Wikipedia list)',
     "say what happened"),
    (r"\bdespite (these|those|such|its|their|the|numerous|significant|ongoing) "
     r"(\w+ )?challenges\b|\bchallenges remain\b|\bremains to be seen\b|"
     r"\b(only )?time will tell\b|"
     r"\bfac(e|es|ed|ing) (several|numerous|many|significant|various) challenges\b",
     "challenges-and-outlook boilerplate (Wikipedia list)",
     "name the specific problem, or cut the outlook line"),
    (r"\bas an AI( language)? model\b|\bas of my last (update|training)\b|"
     r"\bknowledge cutoff\b|contentReference|oaicite|turn0(search|news|image)|"
     r"utm_source=",
     "chatbot leftovers (Wikipedia list)",
     "delete it, this is chat transcript debris"),
    (r"\bsit(s|ting)? with (that|this|it)\b|"
     r"\b(that|this|it)('s| is| was) not nothing\b|"
     r"\bthe punchline( is| was|:)|"
     r"\btake my word for (it|any of (it|this|that))\b|"
     r"\bbatteries.included\b|\bit just works\b|\bzero.config\w*\b|"
     r"\bsane defaults\b|\blong live \w+|"
     r"\b(is|was|are|were) the (whole|entire) (point|thing|game|idea|pitch|trick)\b",
     "LLM cliché (simonw list)",
     "say the thing without the stock phrase"),
    # From here down: the Google style rules. They were off by default until the author
    # asked for one tier, on the grounds that a rule worth following in Claude's own voice
    # is worth following in copy that goes out under his name.
    (r"\b(salient|myriad|obviate|elide[sd]?|orthogonal|spurious|coalesc(e[sd]?|ing)|"
     r"predicated|extant|heretofore|paucity|efficacious)\b|"
     r"\bratchets? up\b",
     "literary or peculiar vocabulary",
     'the plain word: "the point", "a lot of", "avoids", "cuts", "unrelated", "stray", "merge"'),
    (r"\butterances?\b",
     'the word "utterance"',
     '"sentence", "what was dictated", "what you said"'),
    # Word boundaries keep this off "back", "track", "stack", "package" and
    # "feedback": the letters only trip the rule when "ack" stands alone.
    (r"\back(s|ed|ing)?\b|\bnacks?\b",
     '"ack", protocol jargon the author would never write',
     'say what the message is: "says it got it", "confirms receipt", "the first reply"'),
    (r"(?<!for )(?<!for a )\bspin(s|ning)?\b(?!\s+(?:up|out|off)\b)(?!\s+\w+\s+up\b)|"
     r"\bspun\b(?!\s+up\b)",
     'the word "spin" for code that loops or waits',
     '"returns at once", "loops without waiting", "busy loops"'),
    (r"\bneither of which\b|\bthat which\b|\bwherein\b|\binsofar as\b|"
     r"\bone must\b|\bthere remains\b|\bit remains to\b|\bthus\b|"
     r"\bhereto\b|\bthereof\b|\bwhereby\b|\bin the balance\b|\bsits uneasily\b|"
     r"\bgives way to\b|\ba reckoning\b|\bbears out\b|\balbeit\b|\bnotwithstanding\b|"
     r"\bwhilst\b",
     "archaic or literary construction",
     "the plain modern wording: would you say this out loud in a standup?"),
    # "of course" is deliberately absent: WRITING-AS-ME.md quotes it as his own signpost
    # in a commit body and in "Yes of course send tweaks my way!".
    (r"\b(simply|obviously|clearly|straightforward|trivially|trivial)\b|"
     r"\bit'?s easy\b|\beasily enough\b|\bno.?brainer\b|\bdead simple\b|"
     r"\bneedless to say\b|\bit goes without saying\b|\bas simple as that\b",
     "difficulty rating",
     "cut it, it tells the reader how hard to find something instead of telling them anything"),
    (r"\b(please note|it'?s important to note|important to note|keep in mind|"
     r"note that|as you (may|might) know)\b",
     "throat-clearing before the point",
     "say the thing on its own"),
    (r"\b(leverage|utilis\w+|utiliz\w+|seamless\w*|delightful|robust|"
     r"streamlin\w+|unlock the|powerful\b|synerg\w+|holistic|best.in.class|"
     r"game.?chang\w+|frictionless|turnkey|empower\w*|elevate[sd]?|supercharg\w+|"
     r"effortless\w*|cutting.edge|state of the art|next.level|deep dive)",
     "buzzword",
     "say what the thing does"),
    (r"\bearn(?:s|ed|ing)\s+its\s+(?:place|keep|spot|slot|lines|space|room)\b",
     "\"earning its place\" as a verdict on something you just made",
     "say what it did: \"it caught the first one\", \"it stopped the build\", "
     "or cut the sentence"),
    (r"\bblades?\b",
     'the word "blade" for a page or panel of an interface',
     'name what the reader opens: "the App registrations page", "the left-hand menu"'),
    (r"\bragged\b",
     'the word "ragged" for text or output that looks wrong',
     "say what is wrong with it: \"the lines broke in the wrong places\", "
     "\"the line lengths are uneven\""),
    (r"\b\d{1,2}/\d{1,2}/\d{2,4}\b",
     "ambiguous date format",
     '"19 Aug 2026"'),
    (r"\b(click here|read more|learn more)\s*(<|\]\(|$)|"
     r"\b(this link|more here|here|link)\s*(<|\]\()",
     "undescriptive link text",
     "say what the reader opens"),
    (r"\b(makes? use of|in order to|commence|prior to|subsequent to|"
     r"at this point in time|a number of|a large number of|the majority of|"
     r"due to the fact that|in the event that|with regard to|for the purpose of|"
     r"(has|have) the ability to|in terms of)\b",
     "long form of a short word",
     '"uses", "to", "start", "before", "after", "now", "several", "most", "because", "if"'),
    (r"\bhedg(e|es|ed|ing|y)\b",
     'the word "hedge" in any form',
     'name the thing itself: "a doubt", "a caveat", "asking rather than telling"'),
    (r"\bbar(e|es|ed|ing|er|est)\b",
     'the word "bare" in any form',
     'name what is missing: "a console call with no scope", "a ticket key with no '
     'title", "a short SHA", "a `silentRun()` with no timeout", "an adjective with '
     'no noun"'),
    (r"\b(from|on|after|based on) (a|an|my) "
     r"(read|reading|review|inspection|look|skim|scan|glance) (of|at|through)\b",
     "a noun standing in for the thing you actually did",
     'say what you did: "I read the code", "I ran it"'),
    # An escalation of the rule above: a session catching itself about to hedge on
    # verification is a signal to go run the thing, not a licence to phrase the
    # admission more directly. "I have not tested it" is not an acceptable landing
    # spot for the rule above any more, this rule refuses it outright. The
    # exception is a reply that says precisely what blocks running it, which this
    # rule cannot tell apart from a bare hedge, so that reply still needs the
    # concrete blocker in the same sentence to seem legitimate to a human.
    (r"\b(this|that|it) (is|was) (?:just )?a read of the code,?\s*not\b|"
     r"\bnot something (?:i|we)(?:'ve| have)? "
     r"(?:run|ran|tried|tested|executed)\b|"
     r"\bfrom (?:just )?reading the code\b|"
     r"\b(?:i|we)(?:'ve| have)? (?:not|never) "
     r"(?:run|ran|tried|tested|executed|verified) (?:it|this|that)\b|"
     r"\b(?:i|we) (?:could not|couldn.?t|can.?t|cannot|am unable to|are unable to|"
     r"was unable to|were unable to) (?:verify|confirm|test|check)\b|"
     r"\bunable to verify\b|"
     r"\bin theory,?\s*(?:it|this|that|the \w+)?\s*should"
     r"(?!\s*n.?t\b)(?!\s+not\b)\b|"
     r"\bbased on the code alone\b|"
     r"\b(?:is|was|remains|stays) (?:still )?untested\b",
     'the "read of the code, not something I ran" hedge family',
     "run it and report what you observed, or say precisely what blocks running it"),
    (r"\bthe user (can|should|must|will|needs|has)\b",
     "third person for the reader",
     '"you"'),
    (r"\brun the following\b",
     '"run the following command"',
     "say what the command does, then show it"),
    (r"\b(only|just) one \w+ (here|above|below)\b",
     "a count of the document's own contents announced before showing them",
     "show the item; the reader can see how many there are"),
    (r"(?<!to )(?<!or )\b(?:(?:[2-9]|10|two|three|four|five|six|seven|eight|nine|ten)\s+"
     r"(?:[a-z]+\s+)?|(?:the|these|those) (?:one|1)\s+)(?:things|ways|reasons|steps|parts|items|points|places|"
     r"changes|rules|thing|way|reason|step|part|item|point|place|change|rule)\s+"
     r"(?:that|which|why|you|it|we|they|i)\b",
     "a spelled-out count used as a teaser instead of naming the things",
     'name them: "what leaves your Mac: audio and the account email"'),
    (r"\bthis (doc|document|page|write-?up|brief|analysis|report|summary) "
     r"(cannot|can'?t|does not|doesn'?t|is not able|will not|won'?t)\b|"
     r"\bnot something this (doc|document|page|write-?up) (can|could)\b",
     "the document talking about itself",
     'attach the limit to the claim: "nobody has measured X"'),
    (r", so (the|this|that|it|which)\b[^.!?]{0,50}\b(is|are|was|were) "
     r"(real|genuine|significant|substantial|serious|"
     r"not (just |merely )?(theoretical|hypothetical)|"
     r"the (real|substantial|important|key|main|big|actual)\b)|"
     r"\bso (the|this|that|it|which)\b[^.!?]{0,50}\b(is|are) (real|genuine)\b|"
     r", so (the|this|that|it|which)\b[^.!?]{0,50}\bmatters\b",
     "a clause that only rates the fact before it",
     "state the fact and stop, or give the concrete consequence"),
    # scan() applies re.IGNORECASE to every rule, so this one scopes it back off
    # with (?-i:...) — without that, [A-Z] matches lowercase and every sentence
    # case heading reports as title case.
    (r"^#{1,6} (?-i:\w+( [A-Z][a-z]+){2,})",
     "title case heading",
     "sentence case"),
    # Microsoft Vale style's Wordiness.yml swap list, minus pairs already covered
    # by the rules above and any that fire on the author's own samples. Full
    # source list with licence: SLOPCHECK-SOURCES.md.
    (r"\b(sufficient number(?: of)?|a (?:large)? majority of|a (?:large)? number of|"
     r"adversely impact|all across|all of a sudden|all of these|all-time record|"
     r"almost all|almost never|along the lines of|an adequate number of|"
     r"an appreciable number of|an estimated|any and all|are in agreement|"
     r"as a matter of fact|as a means of|as of yet|at a later date|"
     r"at all times|at the present time|based in large part on|based on the fact that|"
     r"basic necessity|because of the fact that|came to a realization|"
     r"came to an abrupt end|carry out an evaluation of|close down|"
     r"closed down|complete stranger|completely separate|concerning the matter of|"
     r"conduct a review of|conduct an investigation|conduct experiments|"
     r"continue on|despite the fact that|disappear from sight|doomed to fail|"
     r"during the period of|during the time that|emergency situation|"
     r"establish connectivity|except when|excessive number|extend an invitation|"
     r"fall down|fell down|for the duration of|gather together|has the opportunity to|"
     r"hold a meeting|if this is not the case|in a careful manner|"
     r"in a thoughtful manner|in a timely manner|in addition|in an effort to|"
     r"in between|in lieu of|in many cases|in some cases|in spite of the fact that|in spite of|"
     r"in the (?:very)? near future|in the neighborhood of|in the vicinity of|"
     r"it would appear that|lift up|made reference to|make reference to|"
     r"mix together|none at all|not in a position to|of major importance|"
     r"perform an assessment of|pertaining to|place an order|present time|"
     r"readily apparent|span across|successfully complete|take action|"
     r"take into account|the question as to whether|there is no doubt but that|"
     r"this day and age|this is a subject that|time (?:frame|period)|"
     r"under the provisions of|until such time as|with the exception of)\b",
     "wordy phrase (Microsoft Vale Wordiness list)",
     "swap for the short form the list gives"),
    # GOV.UK style guide's vague-verb swap list, minus pairs already covered
    # above and any that fire on the author's own samples. Full source list
    # with licence: SLOPCHECK-SOURCES.md.
    (r"\b(agenda|advance|combat|deliver|dialogue|disincentivise|facilitate|"
     r"foster|incentivise|initiate|liaise|promote|slim down|going forward|"
     r"moving forward|ring fencing)\b",
     "vague verb (GOV.UK style guide)",
     "say the specific thing done, or use the guide's plain word"),
    (r"\b(?:take|takes|taking|taken|took)\b",
     '"take" in any form',
     'pick the plain verb by sense: "needs" (what it takes), "costs" or "lasts" (takes 5 minutes), "uses", "is", "moves", "picks up" (takes over), "go through" (take it one part at a time)'),
]

WATCHLIST = [
    (r"\bserves as\b|\bstands as\b|\brepresents a\b|\bmarks a\b",
     'the "serves as" dodge',
     'plain "is"'),
    # Two negated clauses in a row that carry one fact between them: "nothing calls
    # it and nothing ships it yet", "no test covers it and no caller reaches it". The
    # second clause follows from the first, so the reader gets the point twice in
    # different words. Fires on nothing in the author's own samples.
    (r"\b(nothing|no|never|none)\b [^.;:,\n]{2,50}? and (nothing|no|never|none)\b",
     "a negated pair that says one thing twice",
     "keep the clause that carries the fact and cut the one that follows from it"),
    # Bold opening a paragraph and then running straight into the sentence. Fires on
    # nothing across the author's samples; 29% of the paragraphs Claude writes. Needs two
    # words inside the bold so a short label ("Nit:", "TL;DR") survives, and text after
    # the closing marks so a real bold heading on its own line survives. A list item is
    # left alone: there the bold is the item's label and the list is already the shape,
    # which is the one place the author's own rules ask for it.
    (r"^\s{0,3}\*\*[^*\n]*?\w+[ ']\w+[^*\n]*?\*\*[:.]?\s+\S",
     "bold used as a pseudo-header",
     "a real heading where the piece needs navigating, otherwise open with the sentence"),

    (r"The first \w+[^.]{0,60}\.\s+The second \w+",
     "listicle in a trench coat",
     "use a real list, or write it as running text without the scaffolding"),
    (r"(isn'?t|aren'?t|is not|wasn'?t)\b[^.!?]{3,60}[.!?]\s+"
     r"(It'?s|The real|What'?s|The actual)\b",
     "split-sentence negation",
     "state the positive claim directly"),
    (r"\b\w+, \w+,? and \w+\b.*\b\w+, \w+,? and \w+\b",
     "possible tricolon abuse (two rule-of-threes on one line)",
     "vary the grouping: two items, or four"),
    (r"hands down\b|no contest\b|streets ahead\b|leagues (better|ahead)\b|"
     r"orders of magnitude \w+er\b",
     'hyperbolic comparison (same family as "by a mile")',
     "give the actual comparison, or drop the intensifier"),
    # From simonw's LLM cliché highlighter (see the source list in slopcheck's
    # docstring): the shapes too common in ordinary technical writing to ban on
    # sight, watched here instead.
    # Bare "Turns out" at the start of a sentence is the author's own signpost
    # (WRITING-AS-ME.md), so only the wrapping form is watched.
    (r"\bit turns out that\b",
     'the "it turns out that" reveal opener (simonw list)',
     "state the finding directly"),
    # "that's the part" is NOT here: the author's own samples use it.
    (r"\b\w+ (is|are) dead\b|\byou already know\b",
     "obituary or gestured-reveal cliché (simonw list)",
     'say the actual state, and name the detail instead of gesturing at it'),
    # write-good's weasel-word list, Vale port (Weasel.yml), minus words already
    # covered above and any that fire on the author's own samples. Full source
    # list with licence: SLOPCHECK-SOURCES.md.
    (r"\b(exceedingly|excellent|fairly|interestingly|largely|relatively|"
     r"remarkably|several|significantly|substantially|surprisingly|vast)\b",
     "weasel word (write-good Vale port)",
     "name the specific amount or comparison, or cut the qualifier"),
    # simonw's LLM cliche highlighter (see the source list in slopcheck's
    # docstring): three structural patterns not already on this list. Not
    # a straight port of the JS: no-chain is narrowed to 3+ items (2 fires on
    # ordinary paired writing, e.g. "no X and no Y"), and echo-triad is
    # rewritten from a shared-n-gram scan to a literal repeated tail phrase,
    # since a Python regex cannot do the JS version's n-gram comparison.
    (r"\bnot\s+(?:just|only|merely|simply)\s+[^.!?\n;]*?\bbut(?:\s+also)?\b|"
     r"\b(?:it|this|that)(?:'s|\s+(?:is|was))\s+not\s+[^.!?\n,;—–]{1,60}[,;—–]\s*"
     r"(?:it|this|that)(?:'s|\s+(?:is|was))\b",
     '"not just X, but Y" (simonw list)',
     "state the one claim, or use \"and\" if both are true"),
    (r"\bno[-\s][^,.;:!?\n–—…]*"
     r"(?:(?:\s*,\s*(?:and\s+|or\s+)?|\s+(?:and|or)\s+|\s*[;&–—]\s*(?:and\s+|or\s+)?|\s+-{1,2}\s+)"
     r"no[-\s][^,.;:!?\n–—…]*){2,}",
     '"no X, no Y, no Z" chain, three or more items (simonw list)',
     "say what is actually true instead of listing what is missing"),
    (r"\b((?:\w+\s+){2,5}\w+)\.\s+[A-Z][^.!?\n]{0,80}?\1[.!?]",
     "echoing sentence pair, same tail phrase repeated (simonw list)",
     "merge the two sentences or vary the second one's wording"),
]


# Rules for copy that leaves this machine. The Claude setup is private to the
# author: AGENTS.md and agents/ are untracked notes in each repo, and ~/.claude
# is his own. Citing one of them as an authority in a review comment, a ticket
# or a Slack message publishes a convention nobody has agreed to. Chat replies to
# him are exempt, since naming the file he asked about is the answer.
OUTWARD_ONLY = [
    (r"(?:this |the |our |repo'?s? )`?AGENTS\.md`?|`?AGENTS\.md`? (?:says|§|section|rule|asks|wants)|"
     r"\b(?:per|in|from|under) `?AGENTS\.md|\bagents/\d\d-|~/\.claude|"
     r"\bWRITING(?:-AS-ME)?\.md\b|\bslopcheck\b|\b(?:DELEGATION|SPENDING|LOCATIONS)\.md\b",
     "naming the private Claude setup (AGENTS.md as an authority, ~/.claude, slopcheck)",
     "give the rule as a plain reason of its own, or leave it out; the setup is private to the author"),
]


_CODE_FENCE = re.compile(r"^([ \t]*)(`{3,}|~{3,}).*?(?:^[ \t]*\2[`~]*[ \t]*$|\Z)", re.M | re.S)
_INLINE_CODE = re.compile(r"(`+)(?!`).+?(?<!`)\1(?!`)")


def strip_code(text):
    """Blank fenced blocks and inline backtick spans, keeping every line number."""
    def blank(m):
        return re.sub(r"[^\n]", " ", m.group(0))
    return _INLINE_CODE.sub(blank, _CODE_FENCE.sub(blank, text))


def scan(text, rules):
    """Yield (lineno, line, label, fix, matched) for every rule hit."""
    for lineno, line in enumerate(text.splitlines(), 1):
        for pattern, label, fix in rules:
            m = re.search(pattern, line, re.IGNORECASE)
            if m:
                yield lineno, line.strip(), label, fix, m.group(0)



def load_ticket_prefixes(settings_path=None):
    """Ticket key prefixes from the `ticket_prefixes` of every registered domain.json.

    Reads the directory marketplaces in settings.json (`extraKnownMarketplaces`,
    source `directory`) and each `<path>/*/domain.json`. Returns an empty list
    when nothing is registered or a file cannot be read.
    """
    settings_path = settings_path or os.path.expanduser("~/.claude/settings.json")
    try:
        with open(settings_path) as handle:
            marketplaces = json.load(handle).get("extraKnownMarketplaces") or {}
    except (OSError, ValueError):
        return []
    prefixes = []
    for entry in marketplaces.values():
        source = (entry or {}).get("source") or {}
        if source.get("source") != "directory" or not source.get("path"):
            continue
        root = os.path.expanduser(source["path"])
        for spec in sorted(glob.glob(os.path.join(glob.escape(root), "*", "domain.json"))):
            try:
                with open(spec) as handle:
                    found = json.load(handle).get("ticket_prefixes") or []
            except (OSError, ValueError, AttributeError):
                continue
            prefixes.extend(p for p in found if isinstance(p, str) and p not in prefixes)
    return prefixes


TICKET_PREFIXES = load_ticket_prefixes()


def prefix_alternation(prefixes):
    return "|".join(re.escape(p) for p in prefixes) or "(?!)"


PREFIX_ALTERNATION = prefix_alternation(TICKET_PREFIXES)
KEY = r"(?:" + PREFIX_ALTERNATION + r")-\d+"
# The key on its own, or wrapped as a markdown link: [TT-000](url).
LINKED = r"\[?(" + KEY + r")\]?(?:\([^)\s]*\))?"
# A title following the key does the naming, in any of the shapes the author
# uses: "TT-000: the login timeout", the appositive "TT-000, the login
# timeout on slow connections", and the trailing gloss "TT-000 (login timeout).
# The parenthetical has to hold at least two words, so "(TT-000)" alone and a
# bare markdown target do not count.
TITLED = r"(?!\s*[:,]\s*\S)(?!\s*\((?![^)]*\)\s*\()[^)]*\s[^)]*\))"
CLAUSE_START = r"(?:^|(?<=[.!?;])\s|^\s*[-*+]\s|^\s*\d+[.)]\s)"

# A key standing as the subject of its own sentence, with nothing saying which
# ticket it is: "TT-000 keeps the dashes", "TT-001 is on Low now."
VERBS = (
    r"is|was|are|were|has|have|had|keeps?|kept|needs?|covers?|covered|"
    r"reproduces?|affects?|fixes?|fixed|goes|went|sits?|sat|carries|carried|"
    r"gets?|got|looks?|reads?|says?|shows?|lands?|remains?|stays?|breaks?|broke|"
    r"should|would|could|will|might|does|did|only|also|still|now"
)
SUBJECT = re.compile(
    CLAUSE_START + r"\(?" + LINKED + r"\)?\s+(?=(?:" + VERBS + r")\b)",
    re.IGNORECASE,
)

# A key hanging off a relational cue that carries no description of its own,
# with any run of further keys chained onto it: "linked to TT-000 and TT-001",
# "see TT-002", "refs TT-003". A preposition alone is not a cue, because the
# noun phrase in front of it is usually doing the naming: "the login timeout
# work on TT-000", "the clean-up from TT-001".
RELATIONAL = (
    r"(?:linked|relates?|related|refs?|references?|see|sees|fixes|fixed|closes?|"
    r"closed|blocks?|blocked|duplicates?|addresses|reverts?|per|via|cf)"
)
DANGLING = re.compile(
    CLAUSE_START + r"?" + r"\b" + RELATIONAL + r"\b\s+(?:to|by|on|of|in|as)?\s*"
    r"\(?" + LINKED + r"\)?" + TITLED +
    r"((?:\s*(?:,|and|or|&)\s*\(?" + KEY + r"\)?)*)",
    re.IGNORECASE,
)
KEY_ANYWHERE = re.compile(KEY, re.IGNORECASE)

LABEL = "ticket key with no title"
FIX = ('one shape only: the key, a colon, then the title. "TT-000: the login '
       'times out on slow connections", and inside the link where markdown '
       'renders: "[TT-000: the login times out on slow connections](url)". A '
       "bare key means nothing to a reader switching between a dozen of them.")

# The one accepted shape: identifier, colon, then a title of at least two
# words. Anything else is bare, including the appositive "TT-000, the login
# timeout" and the trailing gloss "TT-000 (login timeout)", so that one form
# holds everywhere and a reader always knows where to look for the name.
# A stack marker between the key and the colon is still the accepted shape:
# "LAB-000 (1/7): connect the popover to the header".
TITLE_AFTER = re.compile(r"(?:[ \t]*\([^)]{1,12}\))?[ \t]*:[ \t]+\S+[ \t]+\S")
# Case-sensitive, so a lowercase branch name such as tt-000-login-timeout is
# never mistaken for a key. The lookarounds keep a key inside a longer slug or
# a URL path out of it too.
STRICT_KEY = re.compile(r"(?<![\w-])(?:" + PREFIX_ALTERNATION + r")-\d+(?![\w-])")
STRICT_PR = re.compile(
    r"(?<![\w-])(?:#\d{2,6}|(?:PR|pull request)[ \t]*#?\d{1,6})(?![\w-])",
    re.IGNORECASE,
)


def _untitled(line, pattern):
    """Yield (matched text) for each pattern hit not followed by ": title".

    Skips an inline code span and a URL, since a shell command and a link
    legitimately carry a bare identifier.
    """
    protected = [m.span() for m in re.finditer(r"`[^`]*`", line)]
    protected += [m.span() for m in re.finditer(r"https?://\S+", line)]
    for m in pattern.finditer(line):
        start, end = m.span()
        if any(p0 <= start and end <= p1 for p0, p1 in protected):
            continue
        if TITLE_AFTER.match(line, end):
            continue
        yield m.group(0)


# "Shell" for the desktop app or the Electron main process: jargon a reader
# outside the team does not know. The literal senses stay clear: "shell
# script", "shell command", "shell out", "$SHELL", and PowerShell survives
# untouched since \b finds no boundary between its "r" and "S".
SHELL_PATTERN = re.compile(
    r"(?<!\$)\bshells?\b(?!\s+(?:script|command|out)s?\b)", re.IGNORECASE)
SHELL_LABEL = 'the word "shell" for the desktop app or the Electron main process'
SHELL_FIX = '"the desktop app", "the main process", "the installed app"'


# "Live" naming the production environment: cued on the environment nouns
# ("live app", "live database") and on the bare-noun prepositional forms
# ("checked it on live"). "to live" is gated on a preceding deploy verb, since
# unrestricted it also matches the infinitive "to live" ("needs to live",
# "used to live") the existing used-to rule already carves out; the other
# prepositions need only the end-of-clause boundary. Ordinary uses of "live"
# ("a live pull request", "live updates", "live data") never match either arm.
LIVE_PATTERN = re.compile(
    r"\blive\s+(?:app|application|apps|site|environment|server|servers|"
    r"database|deployment|instance|stack)\b|"
    r"\b(?:in|on|from)\s+live(?=[.,;:]|$)|"
    r"\b(?:deployed|deploying|pushed|pushing|shipped|shipping|promoted|"
    r"promoting|rolled|rolling|moved|moving|sent|sending|switched|switching|"
    r"cut|cutting|flipped|flipping|pointed|pointing|released|releasing)"
    r"\s+to\s+live(?=[.,;:]|$)",
    re.IGNORECASE,
)
LIVE_LABEL = '"live" for the production environment'
LIVE_FIX = '"production", "the production app", "deployed to production"'


# "Cut"/"cutting" in any sense. The author bans the word outright rather than
# by context, after a rule keyed on an object noun let "cut a prerelease"
# through: a list of nouns only catches the nouns somebody thought of. The one
# exemption is the "cut off" idiom, which his own writing uses ("a height that
# cuts text off mid-line", "the footer getting cut-off") and which no other
# word replaces.
CUT_PATTERN = re.compile(r"\b(?:cut|cuts|cutting)\b", re.IGNORECASE)
CUT_EXEMPT = re.compile(r"^(?:-off\b|(?:\s+\w+){0,2}\s+off\b)", re.IGNORECASE)
CUT_LABEL = 'the word "cut"'
CUT_FIX = '"make", "build", "start", "run", "produce", "trigger", "remove", "drop"'


def cut_jargon(text):
    """Yield hits for "cut" in any sense but the "cut off" idiom.

    Skips an inline code span, a URL and a fenced code block, since a command
    line and a quoted diff can legitimately carry the literal word.
    """
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        protected = [m.span() for m in re.finditer(r"`[^`]*`", line)]
        protected += [m.span() for m in re.finditer(r"https?://\S+", line)]
        for m in CUT_PATTERN.finditer(line):
            start, end = m.span()
            if any(p0 <= start and end <= p1 for p0, p1 in protected):
                continue
            if CUT_EXEMPT.match(line[end:]):
                continue
            yield lineno, line.strip(), CUT_LABEL, CUT_FIX, m.group(0)


YIELD_PATTERN = re.compile(r"\b(?:yield|yields|yielded|yielding)\b", re.IGNORECASE)
YIELD_LABEL = 'the word "yield" in any form'
YIELD_FIX = ('say what comes out: "returns", "gives", "produces", "comes out as", '
             '"ends up", "leaves you with"')


def yield_jargon(text):
    """Yield hits for "yield" as an ordinary verb.

    Skips an inline code span, a URL and a fenced code block, because `yield` is
    a saga and generator keyword and the word is correct inside code.
    """
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        protected = [m.span() for m in re.finditer(r"`[^`]*`", line)]
        protected += [m.span() for m in re.finditer(r"https?://\S+", line)]
        for m in YIELD_PATTERN.finditer(line):
            start, end = m.span()
            if any(p0 <= start and end <= p1 for p0, p1 in protected):
                continue
            yield lineno, line.strip(), YIELD_LABEL, YIELD_FIX, m.group(0)


STALL_PATTERN = re.compile(r"\bstall(?:s|ed|ing)?\b", re.IGNORECASE)
STALL_LABEL = '"stall" in any form'
STALL_FIX = 'say what happened: "had no agreed shape", "had not shipped", "sat untouched for three months"'


def stall_jargon(text):
    """Yield hits for "stall" in any form.

    Skips an inline code span, a URL and a fenced code block, since a status
    value such as `stalled` is a literal the reader has to be able to quote.
    """
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        protected = [m.span() for m in re.finditer(r"`[^`]*`", line)]
        protected += [m.span() for m in re.finditer(r"https?://\S+", line)]
        for m in STALL_PATTERN.finditer(line):
            start, end = m.span()
            if any(p0 <= start and end <= p1 for p0, p1 in protected):
                continue
            yield lineno, line.strip(), STALL_LABEL, STALL_FIX, m.group(0)


EXCLAMATION_PATTERN = re.compile(r"!(?![=\[])")
AUTOSQUASH_PREFIX = re.compile(r"^\s*(?:(?:fixup|squash|amend)! )+")
EXCLAMATION_LABEL = "exclamation mark"
EXCLAMATION_FIX = "a full stop; Claude never adds an exclamation mark to copy written for the author"


def exclamation_marks(text):
    """Yield hits for an exclamation mark in copy that leaves the machine.

    The author uses them in his own writing, and his samples carry plenty, which
    is why this detector stays out of the sample self-test: the rule is that
    Claude never adds one on his behalf. Skips an inline code span, a URL and a
    fenced code block, since `!==`, `!success` and a shell history expansion are
    code rather than tone, and leaves `![alt](url)` and `!=` alone. Also skips
    git's autosquash prefix (`fixup!`, `squash!`, `amend!`) opening a line,
    which git needs verbatim to fold a commit.
    """
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        protected = [m.span() for m in re.finditer(r"`[^`]*`", line)]
        protected += [m.span() for m in re.finditer(r"https?://\S+", line)]
        protected += [m.span() for m in AUTOSQUASH_PREFIX.finditer(line)]
        for m in EXCLAMATION_PATTERN.finditer(line):
            start, end = m.span()
            if any(p0 <= start and end <= p1 for p0, p1 in protected):
                continue
            yield lineno, line.strip(), EXCLAMATION_LABEL, EXCLAMATION_FIX, m.group(0)


YEAR_FIRST_DATE_PATTERN = re.compile(r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b")
YEAR_FIRST_DATE_LABEL = "year-first date"
YEAR_FIRST_DATE_FIX = '"7 Sep 2026", "07-09-2026"'


def year_first_dates(text):
    """Yield hits for a date written year first, which looks like a log line.

    Skips an inline code span, a fenced code block, a URL with or without its
    scheme, and an HTML tag, since a quoted log line, a blog path and a
    screenshot filename all legitimately carry one.
    """
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        protected = [m.span() for m in re.finditer(r"`[^`]*`", line)]
        protected += [m.span() for m in re.finditer(r"https?://\S+", line)]
        protected += [m.span() for m in re.finditer(r"[\w.-]+\.[a-z]{2,}/\S*", line)]
        protected += [m.span() for m in re.finditer(r"<[^>]*>", line)]
        for m in YEAR_FIRST_DATE_PATTERN.finditer(line):
            start, end = m.span()
            if any(p0 <= start and end <= p1 for p0, p1 in protected):
                continue
            yield (lineno, line.strip(), YEAR_FIRST_DATE_LABEL,
                   YEAR_FIRST_DATE_FIX, m.group(0))


def live_jargon(text):
    """Yield hits for "live" used as the name of the production environment.

    Skips an inline code span, a URL and a fenced code block, since a config
    key or a command line legitimately carries the literal word.
    """
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        protected = [m.span() for m in re.finditer(r"`[^`]*`", line)]
        protected += [m.span() for m in re.finditer(r"https?://\S+", line)]
        for m in LIVE_PATTERN.finditer(line):
            start, end = m.span()
            if any(p0 <= start and end <= p1 for p0, p1 in protected):
                continue
            yield lineno, line.strip(), LIVE_LABEL, LIVE_FIX, m.group(0)


def shell_jargon(text):
    """Yield hits for "shell" used as jargon for the desktop app or main process.

    Skips an inline code span, a URL and a fenced code block, since a shell
    script or a shell command legitimately carries the literal word.
    """
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        protected = [m.span() for m in re.finditer(r"`[^`]*`", line)]
        protected += [m.span() for m in re.finditer(r"https?://\S+", line)]
        for m in SHELL_PATTERN.finditer(line):
            start, end = m.span()
            if any(p0 <= start and end <= p1 for p0, p1 in protected):
                continue
            yield lineno, line.strip(), SHELL_LABEL, SHELL_FIX, m.group(0)


# A count word or digit opening a clause, with up to three filler words before
# the noun it counts, sitting right at the end of a line: "Two causes:", "2
# problems:", or the same words with no colon immediately before a bulleted or
# numbered list. The finite word list a few lines up in CONFIRMED only fires on
# the nouns it happens to name ("things", "reasons", ...); "causes" was missing
# from it and the line reached the author unflagged. This is general on the
# noun on purpose, and relies on position (end of line, sentence-initial) and
# the small number word instead, so a genuine count that is the fact itself
# ("two of the five tests failed", "moved 290px right") never starts a clause
# this way and stays clean. "one" is left out: it is how a real count of one
# reads ("one retry per failure"), never an announcement.
COUNT_INTRO_PATTERN = re.compile(
    r"(?:^|(?<=[.!?])\s+)(?:[2-9]|two|three|four|five|six|seven|eight|nine)\s+"
    r"(?:[a-z]+(?:['’-][a-z]+)?\s+){0,3}[a-z]+(?P<end>[:.])?\s*$",
    re.IGNORECASE,
)
COUNT_INTRO_LABEL = "announcing a count right before a list"
COUNT_INTRO_FIX = "delete the announcement and let the list speak"


def count_announcements(text):
    """Yield hits for a count word opening a clause right before a list.

    Skips a fenced code block and an inline code span, same shape as
    shell_jargon(). Fires only when the clause ends in a colon, or the next
    non-blank line is a list item, since a bare count sentence with nothing
    following it is just a fact ("Two tests failed.").
    """
    lines = text.splitlines()
    in_fence = False
    for lineno, line in enumerate(lines, 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        stripped = re.sub(r"`[^`]*`", "", line)
        m = None
        for cand in COUNT_INTRO_PATTERN.finditer(stripped):
            m = cand
        if not m:
            continue
        followed_by_list = False
        for nxt in lines[lineno:]:
            if not nxt.strip():
                continue
            followed_by_list = bool(_LIST_LINE.match(nxt))
            break
        if m.group("end") == ":" or followed_by_list:
            yield (lineno, line.strip(), COUNT_INTRO_LABEL, COUNT_INTRO_FIX,
                   m.group(0).strip())


# An acronym the author read past because nothing expanded it. WRITING.md asks
# for the full wording on first use with the short form in brackets after, and
# these are the ones that reached him without it: `WDAC` in a commit body and
# `Native AOT` in a code comment ("idk wtf is WDAC").
#
# A general pattern on capitalised runs was measured first and thrown out. On
# copy he had already accepted, 40 files of this repo's own docs and another repo's
# conventions, it fired 114 times across 70 distinct tokens: his caps-for-emphasis
# habit ("ONE", "STOP", "READ", "PROHIBITED") and household acronyms his samples
# happen not to carry ("JSX", "SHA", "SVG", "REST", "SSH"). Against two real
# catches, that is the shape the quiet-guard rule refuses, so this is a named
# list instead, grown one acronym at a time as one gets past him.
#
# The expansion clears it wherever it sits in the piece, in either order and on
# any line, since first use is what the rule asks to be expanded.
ACRONYM_EXPANSIONS = {
    "WDAC": r"Windows\s+Defender\s+Application\s+Control",
    "AOT": r"ahead[\s\u2011-]*of[\s\u2011-]*time",
}
ACRONYM_PATTERN = re.compile(
    r"(?<![\w-])(" + "|".join(ACRONYM_EXPANSIONS) + r")(?![\w-])")
ACRONYM_LABEL = "acronym not expanded on first use"
ACRONYM_FIX = ("expand it on first use, expansion first and the short form in "
               'brackets straight after: "Windows Defender Application Control '
               '(WDAC)", "ahead-of-time (AOT)". That order only')


def unexpanded_acronyms(text):
    """Yield hits for a named acronym the piece never introduces properly.

    One shape counts as an introduction: the expansion, then the short form in
    brackets straight after, "Windows Defender Application Control (WDAC)".
    That is what the Google developer documentation style guide asks for, so
    the reverse order and an expansion sitting further down the piece are both
    hits. A short form used after its introduction is fine.

    Skips an inline code span, a URL and a fenced code block, since a build
    flag and a quoted config line legitimately carry the short form alone.
    """
    introduced = {}
    for short, full in ACRONYM_EXPANSIONS.items():
        found = re.search(
            full + r"\s*\(\s*" + short + r"\s*\)", text, re.IGNORECASE)
        introduced[short] = found.start() if found else None

    offset = 0
    in_fence = False
    for lineno, line in enumerate(text.split("\n"), 1):
        line_start = offset
        offset += len(line) + 1
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("````"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        protected = [m.span() for m in re.finditer(r"`[^`]*`", line)]
        protected += [m.span() for m in re.finditer(r"https?://\S+", line)]
        for m in ACRONYM_PATTERN.finditer(line):
            start, end = m.span()
            if any(p0 <= start and end <= p1 for p0, p1 in protected):
                continue
            at = introduced[m.group(1)]
            if at is not None and line_start + start >= at:
                continue
            yield lineno, line.strip(), ACRONYM_LABEL, ACRONYM_FIX, m.group(1)


def bare_ticket_keys(text):
    """Yield (lineno, line, label, fix, matched) for a ticket key with no title.

    WRITING.md allows one shape: the key, a colon, then the title. Every other
    shape is a hit, so the writer never has to judge whether a nearby phrase
    was doing the naming.
    """
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for key in sorted(set(_untitled(line, STRICT_KEY))):
            yield lineno, line.strip(), LABEL, FIX, key


# A reference to a clause of another document: a rule code from the Rules Code
# ("AI-04"), a numbered section behind a cue word ("section 7.2", "clause 3"),
# or the section-sign form ("§0.8"). A bare dotted number on its own is left
# alone on purpose, because "2.5", "15.3" and "v1.2" are far more often a
# version, a measurement or a figure than a cross-reference.
RULE_CODE = r"\bAI-\d{1,3}\b"
CUED_SECTION = (r"\b(?:sections?|clauses?|subsections?|paragraphs?|rules?)\s+"
                r"\d+(?:\.\d+)*[a-z]?\b")
SIGN_SECTION = r"§\s*\d+(?:\.\d+)*[a-z]?\b"
# A dotted number chained onto one of the above ("AI-04 and 11.1") is a
# reference too: the cue in front covers both.
CHAINED = r"(?:\s*(?:,|and|or|&)\s*\d+(?:\.\d+)+[a-z]?\b)"
SECTION_REF = re.compile(
    r"(?:" + RULE_CODE + r"|" + CUED_SECTION + r"|" + SIGN_SECTION + r")"
    + CHAINED + r"?",
    re.IGNORECASE,
)
# A comma followed by one of these is the sentence carrying on, not a title.
CONTINUES = (r"\s*,\s*(?:and|or|but|so|with|which|including|plus|then|"
             r"though|although|because|since|while|as|for|to)\b")
SECTION_LABEL = "document reference with no name"
SECTION_FIX = (
    'name the clause and link it: "[7.4.2, remove names and direct identifiers '
    'where possible](url)", "[AI-04, no customer content in an unapproved '
    'tool](url)". A number on its own means nothing without the document open.')


def bare_section_refs(text):
    """Yield hits for a reference to another document's clause with no name.

    Same rule as bare_ticket_keys, applied to the other kind of identifier the
    author reads past: a policy section or rule code. A reference counts as
    named when a title follows it (": name", ", the name", "(name)") or when it
    sits inside a markdown link whose text carries words beyond the identifier.
    """
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for m in SECTION_REF.finditer(line):
            ref = m.group(0)
            # Named inside the link text: [7.2, what you must not share](url).
            before, after = line[:m.start()], line[m.end():]
            open_bracket = before.rfind("[")
            if open_bracket != -1 and "]" not in before[open_bracket:]:
                link_text = after.split("]", 1)[0]
                if re.search(r"[A-Za-z]", link_text):
                    continue
            # Named by a title after it, optionally past a "of the policy"
            # style phrase. A comma followed by a conjunction or preposition is
            # the sentence carrying on, not the clause being named.
            tail = re.sub(r"^\s+(?:of|in|from|under)\s+(?:the\s+)?[\w.'\- ]{1,30}",
                          "", after)
            if re.match(CONTINUES, tail):
                pass
            elif re.match(r"\s*[:,]\s*\S+\s+\S+", tail):
                continue
            if re.match(r"\s*\([^)]*\s[^)]*\)", after):
                continue
            yield lineno, line.strip(), SECTION_LABEL, SECTION_FIX, ref


# A pull request or issue reference: "#1234" or "PR 1234" / "pull request 1234".
# Same shape of miss as a ticket key: the number means nothing without the
# title beside it.
PR_KEY = r"(?:#\d{2,6}\b|PR\s*#?\d{1,6}\b|pull request\s*#?\d{1,6}\b)"
PR_LINKED = r"\(?(" + PR_KEY + r")\)?"
PR_SUBJECT = re.compile(
    CLAUSE_START + r"\(?" + PR_LINKED + r"\)?\s+(?=(?:" + VERBS + r")\b)",
    re.IGNORECASE,
)
PR_RELATIONAL = (
    r"(?:linked|relates?|related|refs?|references?|see|sees|fixes?|fixed|"
    r"closes?|closed|blocks?|blocked|breaks?|broke|fails?|failing|merges?|"
    r"merged|opens?|opened|reverts?|reverted|rebases?|duplicates?|addresses|"
    r"per|via|cf|stacks?)"
)
PR_DANGLING = re.compile(
    CLAUSE_START + r"?" + r"\b" + PR_RELATIONAL + r"\b\s+(?:to|by|on|of|in|as)?\s*"
    r"\(?" + PR_LINKED + r"\)?" + TITLED +
    r"((?:\s*(?:,|and|or|&)\s*\(?" + PR_KEY + r"\)?)*)",
    re.IGNORECASE,
)
PR_KEY_ANYWHERE = re.compile(PR_KEY, re.IGNORECASE)

# A git branch used as a bare noun: "checked out release/german", "points at
# a branch with no live pull request". Scoped to a cue word so an ordinary
# file path or URL segment is never mistaken for one.
BRANCH_TOKEN = r"\b[a-z][\w.]*(?:[/-][\w.]+){1,4}\b"
BRANCH_CUE = r"(?:branch(?:es)?|checked out|check out|on branch|into|merge[sd]?|rebase[sd]?)"
BRANCH_DANGLING = re.compile(
    CLAUSE_START + r"?" + r"\b" + BRANCH_CUE + r"\b\s*" +
    r"(" + BRANCH_TOKEN + r")" + TITLED,
    re.IGNORECASE,
)

PR_LABEL = "PR/issue/branch reference with no name"
PR_FIX = ('one shape only: the reference, a colon, then the pull request title. '
          '"#1737: stop the helper when the app quits", and inside the link where '
          'markdown renders. A branch, which has no title, gets what it is for '
          'instead: "release/german, the branch the stack sits on".')

# A stack drawn as an arrow chain: "release/german <- #1732 (ab-123) <- #1737".
# None of the cue words above appear here, so each link is checked on its own:
# a ticket key, PR key or branch token immediately followed by a two-word
# parenthetical is titled, anything else in the chain is bare.
ARROW_SEP = r"\s*(?:<-|->|←|→)\s*"
CHAIN_LINK = r"(?:" + KEY + r"|" + PR_KEY + r"|" + BRANCH_TOKEN + r")"
ARROW_CHAIN = re.compile(
    CHAIN_LINK + r"(?:" + ARROW_SEP + CHAIN_LINK + r"){1,}", re.IGNORECASE)
CHAIN_TITLE = re.compile(r"^\s*\([^)]*\s[^)]*\)")


def bare_arrow_chain(text):
    """Yield hits for a stack of references drawn as an arrow chain.

    A diagram like "release/german <- #1732 (ab-123) <- #1737" carries no
    relational cue word for bare_pr_refs to hang off, so each link in the
    chain is checked directly: titled if a two-word parenthetical follows it,
    bare otherwise.
    """
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        protected = [m.span() for m in re.finditer(r"`[^`]*`", line)]
        protected += [m.span() for m in re.finditer(r"https?://\S+", line)]

        def is_protected(start, end):
            return any(p_start <= start and end <= p_end
                       for p_start, p_end in protected)

        seen = {}
        for chain in ARROW_CHAIN.finditer(line):
            if is_protected(*chain.span()):
                continue
            for link in re.finditer(CHAIN_LINK, chain.group(0), re.IGNORECASE):
                tail = chain.group(0)[link.end():]
                if CHAIN_TITLE.match(tail):
                    continue
                seen[link.group(0)] = link.span()
        for key in sorted(seen):
            yield lineno, line.strip(), PR_LABEL, PR_FIX, key


def bare_pr_refs(text):
    """Yield hits for a pull request or issue reference with no title.

    The same one shape as a ticket key: the reference, a colon, then the
    title. A branch name hanging off a cue word is still caught separately,
    since a branch has no title to put after a colon.
    """
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        seen = set(_untitled(line, STRICT_PR))
        protected = [m.span() for m in re.finditer(r"`[^`]*`", line)]
        protected += [m.span() for m in re.finditer(r"https?://\S+", line)]
        for m in BRANCH_DANGLING.finditer(line):
            s, e = m.span()
            if any(p0 <= s and e <= p1 for p0, p1 in protected):
                continue
            seen.add(m.group(1))
        for key in sorted(seen):
            yield lineno, line.strip(), PR_LABEL, PR_FIX, key


WORDNUM = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6}


def count_mismatches(text):
    """Find a heading that names a count, then count the items under it.

    The phrase rules ban announcing a count. This catches the case that
    survives an edit: the heading still says three after a bullet is deleted.
    Returns the same tuple shape as scan().
    """
    lines = text.splitlines()
    heading = re.compile(
        r"^\s*(?:#{1,6}\s*|<h[1-6][^>]*>\s*)(two|three|four|five|six)\b", re.I)
    item = re.compile(r"^\s*(?:[-*+]\s|\d+[.)]\s|<li\b|<tr\b)", re.I)
    blank_or_head = re.compile(r"^\s*$|^\s*#{1,6}\s|<h[1-6]", re.I)
    for i, line in enumerate(lines):
        m = heading.search(line)
        if not m:
            continue
        want = WORDNUM[m.group(1).lower()]
        got, seen_any = 0, False
        for nxt in lines[i + 1:]:
            if item.search(nxt):
                got += 1
                seen_any = True
                continue
            if seen_any and blank_or_head.search(nxt) and not nxt.strip().startswith("<li"):
                if re.search(r"^\s*#{1,6}\s|<h[1-6]", nxt, re.I):
                    break
        if seen_any and got != want:
            yield (i + 1, line.strip(), "heading says %s, %d items follow" % (m.group(1), got),
                   "drop the count from the heading", m.group(0).strip())


# A heading numbered 01, 02, 03 down a page. The number is decoration: it
# carries nothing the heading text does not, and it goes stale the moment a
# section is added or cut, which is the same failure the count rules above
# catch in a sentence. Only the zero-padded form is matched, because an
# unpadded number in a heading is usually an identifier the reader cites back
# ("3.2 Naming", "0. Rules for agents") or the data itself ("15 minutes of
# drift"), and refusing those would make the guard cry wolf.
NUMBERED_HEADING = re.compile(
    r"^[ \t]*(?:#{1,6}[ \t]+|<h[1-6][^>]*>[ \t]*)0\d(?!\d)", re.M)
NUMBERED_HEADING_LABEL = "a heading numbered as a sequence"
NUMBERED_HEADING_FIX = "drop the number, the heading text is the heading"


DESIGN_REVIEW_LINE = re.compile(
    r"^[>\s]*(?:[-*+]\s+)?(?:\[[ xX]\]\s+)?\**Design Code Review Required\**\s*$",
    re.MULTILINE)
DESIGN_REVIEW_LABEL = '"Design Code Review Required" line in a ticket body'
DESIGN_REVIEW_FIX = "delete the line: the ticket label already carries it"


def design_review_line(text):
    """Yield hits for the template's "Design Code Review Required" line as a body line."""
    for m in DESIGN_REVIEW_LINE.finditer(text):
        lineno = text[:m.start()].count("\n") + 1
        yield (lineno, m.group(0).strip(), DESIGN_REVIEW_LABEL,
               DESIGN_REVIEW_FIX, "Design Code Review Required")


def numbered_headings(text):
    """Yield hits for a zero-padded sequence number opening a heading."""
    for m in NUMBERED_HEADING.finditer(text):
        lineno = text[:m.start()].count("\n") + 1
        line = text.splitlines()[lineno - 1]
        yield (lineno, line.strip(), NUMBERED_HEADING_LABEL,
               NUMBERED_HEADING_FIX, m.group(0).strip())


MIN_PARALLEL_UNIT_WORDS = 4
PARALLEL_RUN_THRESHOLD = 3
_LIST_LINE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_FENCE = re.compile(r"^\s*```")


def _prose_blocks(text):
    """Yield (start_lineno, paragraph) for the parts that are actually prose.

    A list, a blockquote and a code fence are all excluded: matched openings are
    the point of a list, and quoted text belongs to whoever wrote it.
    """
    block, start, in_fence = [], 0, False
    for lineno, line in enumerate(text.splitlines(), 1):
        if _FENCE.match(line):
            in_fence = not in_fence
            continue
        skip = in_fence or line.lstrip().startswith(">") or _LIST_LINE.match(line)
        if not line.strip() or skip:
            if block:
                yield start, "\n".join(block)
                block = []
            continue
        if not block:
            start = lineno
        block.append(line)
    if block:
        yield start, "\n".join(block)


def _opening_word(unit):
    m = re.match(r"[^\w]*(\w+)", unit.lower())
    return m.group(1) if m else ""


def _parallel_units(para, split_clauses):
    para = re.sub(r"`[^`]*`", "CODE", para)
    para = re.sub(r"\*\*([^*]*)\*\*", r"\1", para)
    boundary = r"(?<=[.!?])\s+|[,;:]\s+|\n+" if split_clauses else r"(?<=[.!?])\s+|\n+"
    return [u.strip() for u in re.split(boundary, para)
            if len(u.split()) >= MIN_PARALLEL_UNIT_WORDS]


_SENTENCE_END = re.compile(r"[.!?][\"')\]]*\s*$")


def _longest_parallel_run(units):
    """Longest stretch of units opening with the same word, across sentences.

    A run only extends over a sentence boundary. "Never vary the wording, never add
    a qualifier, never bury it" is a deliberate list inside one sentence, and this
    file is full of them; three sentences built to one template is the tell.
    """
    best = run = 1
    best_at = 0
    for i, (a, b) in enumerate(zip(units, units[1:])):
        first = _opening_word(a)
        if first and first == _opening_word(b) and _SENTENCE_END.search(a):
            run += 1
            if run > best:
                best, best_at = run, i + 2 - run
        elif not (first and first == _opening_word(b)):
            run = 1
    return best, best_at


def parallel_openings(text):
    """Find a paragraph running three or more units off the same opening word.

    The tell that survives every phrase rule: "In the first two... In the third...
    In the fourth...". Clauses count as well as sentences, since the same habit
    writes it either way, but the run has to cross a sentence boundary. Units under
    four words are ignored, which keeps a comma list of noun phrases ("the transition
    openers, the stiff verbs") out of it.
    Returns the same tuple shape as scan().
    """
    for start, para in _prose_blocks(text):
        best, at, units = 1, 0, []
        for split in (False, True):
            candidate = _parallel_units(para, split)
            run, run_at = _longest_parallel_run(candidate)
            if run > best:
                best, at, units = run, run_at, candidate
        if best < PARALLEL_RUN_THRESHOLD:
            continue
        opener = _opening_word(units[at])
        yield (start, units[at][:110],
               f"{best} units in a row opening with {opener!r} (parallel cadence)",
               "vary the shape of each one, or merge them into a single sentence",
               opener)


MAX_PARAGRAPH_SENTENCES = 4
WALL_OF_TEXT_LABEL = "wall of text (more than four sentences in one paragraph)"
WALL_OF_TEXT_FIX = "break it into a short lead line and a list, or split the paragraph"
_HEADING_LINE = re.compile(r"^\s{0,3}#{1,6}\s")
_TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
_BLOCKQUOTE_PREFIX = re.compile(r"^\s*>\s?")
# Sentence ends only. A line break is not a sentence end, so hard-wrapped
# prose counts the same as one long line.
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def _sentence_count(unit):
    flat = re.sub(r"\s+", " ", unit.strip())
    return len([s for s in _SENTENCE_SPLIT.split(flat)
                if s.strip() and re.search(r"[A-Za-z]", s)])


def _wall_units(text):
    """Yield (lineno, text) for each prose paragraph and each list item.

    A leading blockquote marker is stripped, so a quoted Linear ticket section
    counts the same as unquoted prose. Fenced code, headings and table rows
    end a unit and are never counted. An indented line straight after a list
    item continues that item rather than starting a paragraph.
    """
    unit, start, in_fence, in_item = [], 0, False, False

    def flush():
        return (start, "\n".join(unit)) if unit else None

    for lineno, raw in enumerate(text.splitlines(), 1):
        if _FENCE.match(raw):
            in_fence = not in_fence
            if (done := flush()):
                yield done
            unit, in_item = [], False
            continue
        if in_fence:
            continue
        line = _BLOCKQUOTE_PREFIX.sub("", raw)
        if not line.strip() or _HEADING_LINE.match(line) or _TABLE_ROW.match(line):
            if (done := flush()):
                yield done
            unit, in_item = [], False
            continue
        m = _LIST_LINE.match(line)
        if m:
            if (done := flush()):
                yield done
            unit, start, in_item = [line[m.end():]], lineno, True
            continue
        if in_item and line[:1].isspace():
            unit.append(line.strip())
            continue
        if in_item:
            if (done := flush()):
                yield done
            unit, in_item = [], False
        if not unit:
            start = lineno
        unit.append(line)
    if (done := flush()):
        yield done


def wall_of_text(text):
    """Yield a hit for a paragraph, or a single list item, past four sentences.

    The author's own words: "paragraph should be top 3 or 4 sentences". Fires
    on every --for surface, chat included, since a wall of text reads the same
    everywhere.
    """
    for start, unit in _wall_units(text):
        count = _sentence_count(unit)
        if count > MAX_PARAGRAPH_SENTENCES:
            opening = re.sub(r"\s+", " ", unit.strip())[:110]
            yield (start, opening, WALL_OF_TEXT_LABEL, WALL_OF_TEXT_FIX,
                   f"{count} sentences")


SO_CHAIN_LABEL = "so-chain (two or more clauses joined by \"so\" in one paragraph)"
SO_CHAIN_FIX = "split into sentences, use a lead line and a list, or reach for \"which\" or \"instead\""
_SO_CONNECTIVE = re.compile(
    r"(?:,\s+|(?:^|(?<=[.!?:])\s+)|\band\s+)so\b(?!-)"
    r"(?!\s+(?:that|far|on|forth|much|many|long|often|few|little|to\s+speak)\b)"
    r"(?=\s+[\w`\"'(])",
    re.IGNORECASE | re.MULTILINE)
def so_chain(text):
    """Yield a hit for a paragraph chaining two or more clauses with "so".

    One "so" in a piece is fine; a run of them is the habit the author is
    working on. "and so on", "so that", "so far", "so-called", "or so" and
    "I think so" are not connectives and never count.
    """
    for start, para in _prose_blocks(text):
        found = _SO_CONNECTIVE.findall(re.sub(r"`[^`]*`", "CODE", para))
        if len(found) >= 2:
            opening = re.sub(r"\s+", " ", para.strip())[:110]
            yield (start, opening, SO_CHAIN_LABEL, SO_CHAIN_FIX, f"{len(found)} x so")


# Who fixes the hits. A word swap is mechanical, so a sonnet-worker subagent can do
# it; a hit that needs the sentence rethought has to stay with the session model.
# Matched against the rule LABEL, so an unrecognised label counts as a word swap.
JUDGEMENT_LABEL = re.compile(
    r"rating|ranking|grading|announcing|staging|two-hander|listicle|tricolon|"
    r"negation|corrective|false range|-ing\" analysis|former state|"
    r"telling the reader|vocabulary (in|leaking)|heading says|parallel cadence|so-chain",
    re.IGNORECASE)

# A word swap is mechanical, so the count of them is not what makes a run hard. Length
# is: past 300 words the rewording needs to hold a whole piece in mind, so it stays here.
MAX_DELEGATED_HITS = 40
MAX_DELEGATED_WORDS = 300
# Below this a subagent round trip costs more than the fix, so keep it in the session.
MIN_DELEGATED_HITS = 2
MIN_DELEGATED_WORDS = 60

# Where the copy is headed decides how careful the rewrite has to be. A message is
# lower stakes and in the author's own quick register, so a lighter model can reshape
# it; a document is drafted with care and goes out as a considered artefact, so a
# rethink there wants the writing specialist, not a plain word-swapper.
DOC_DESTS = {"notion", "pr", "ticket", "doc", "setup"}
MSG_DESTS = {"chat", "slack", "commit"}
ALL_DESTS = sorted(DOC_DESTS | MSG_DESTS)
DEFAULT_DEST = "chat"
# A rethink in a message goes to a smaller model up to this length: the whole piece is
# the context, and sonnet holds a few thousand characters without strain. Past it, a
# reshape needs the whole thing held at once, so it stays with the session model.
# Measured against past replies: rethink-triggering replies run long (median ~1700
# chars), so a tight cap barely delegates any of them; 3000 covers most while leaving
# the genuinely long reshapes here. Documents ignore this; their rethinks go to the
# writing specialist whatever the length.
MAX_RETHINK_CHARS_MSG = 3000


def route(hits, words, chars=None, dest=DEFAULT_DEST):
    """Return the line saying who should fix this run's hits, for this destination."""
    judgement = sorted({label for _, _, label, _, _ in hits
                        if JUDGEMENT_LABEL.search(label)})
    is_doc = dest in DOC_DESTS

    if judgement:
        if is_doc:
            return (f"Who fixes this: hand it to a writing-critic subagent. This is a "
                    f"{dest} draft and the hits need sentences rethought, so the "
                    f"writing specialist takes it, not a plain word-swapper. Give it "
                    f"the file path and this output, and tell it to open the file, "
                    f"rewrite each sentence against the author's rules, and re-run "
                    f"this command until clean.")
        if chars is not None and chars <= MAX_RETHINK_CHARS_MSG:
            return (f"Who fixes this: hand it to a sonnet-worker subagent. The hits "
                    f"need sentences rethought, but at {chars} characters the whole "
                    f"piece fits in its window. Give it the file path and this "
                    f"output, and tell it to open the file, rewrite each sentence, "
                    f"and re-run this command until clean.")
        return ("Who fixes this: this session. These need the sentence rethought "
                "rather than a word swapped, and the piece is too long to hand over "
                "whole — " + "; ".join(judgement[:3]) + ".")
    if len(hits) > MAX_DELEGATED_HITS or words >= MAX_DELEGATED_WORDS:
        swaps = "1 word swap" if len(hits) == 1 else f"{len(hits)} word swaps"
        return (f"Who fixes this: this session. {swaps} over {words} "
                f"words is past the subagent threshold "
                f"({MAX_DELEGATED_HITS} hits, {MAX_DELEGATED_WORDS} words).")
    if len(hits) < MIN_DELEGATED_HITS or words < MIN_DELEGATED_WORDS:
        return ("Who fixes this: this session. Too small for a subagent "
                "round trip.")
    return (f"Who fixes this: hand it to a sonnet-worker subagent. All "
            f"{len(hits)} hits over {words} words are word swaps. Give it the file "
            f"path and this output, and tell it to open the file, rewrite each "
            f"sentence, and re-run this command until clean.")


SLACK_PASTE_MARKUP = re.compile(
    r"<https?://[^>|\s]+\|[^>]*>"      # <url|text>, API mrkdwn link
    r"|<@[UW][A-Z0-9]+(?:\|[^>]*)?>"   # <@U012ABCDE>, API mrkdwn mention
    r"|<#C[A-Z0-9]+(?:\|[^>]*)?>"      # <#C012ABCDE>, API mrkdwn channel
    r"|\[[^\]\n]+\]\(https?://[^)\s]+\)")  # [text](url), markdown link
SLACK_PASTE_LABEL = "Slack API or markdown link/mention syntax in copy pasted into the composer"
SLACK_PASTE_FIX = ("put the URL on its own in parentheses after the words, and write mentions as "
                   "@Name for him to pick in the composer")


def slack_paste_markup(text):
    """Yield hits for link and mention syntax that breaks when pasted into Slack.

    Runs only from the command line with `--for slack`, which checks copy the author
    pastes himself. The emission guard passes `slack` for messages sent through the
    Slack tool, where `<url|text>` and `<@U…>` are the correct forms, so it never
    reaches this detector.
    """
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for m in SLACK_PASTE_MARKUP.finditer(line):
            yield (lineno, line.strip(), SLACK_PASTE_LABEL, SLACK_PASTE_FIX, m.group(0))


def confirmed_hits(text, dest=None):
    """Every confirmed-tier hit in one call: the pattern table and each detector.

    `slopcheck-confirmed.py` imports this for the slopcheck tool, so a rule added to one of the detectors
    below reaches a commit message without the hook naming the detector itself.
    The hooks pass no `dest`, and every surface they guard leaves the machine,
    so the OUTWARD_ONLY rules apply to them; only `--for chat` switches them off.
    """
    text = strip_code(text)
    rules = CONFIRMED if dest in ("chat", "setup") else CONFIRMED + OUTWARD_ONLY
    return (list(scan(text, rules)) + list(count_mismatches(text))
            + list(bare_ticket_keys(text)) + list(bare_section_refs(text))
            + list(bare_pr_refs(text)) + list(bare_arrow_chain(text))
            + list(parallel_openings(text)) + list(shell_jargon(text))
            + list(live_jargon(text)) + list(cut_jargon(text))
            + list(yield_jargon(text)) + list(stall_jargon(text))
            + list(year_first_dates(text))
            + list(count_announcements(text))
            + list(unexpanded_acronyms(text))
            + list(numbered_headings(text))
            + list(design_review_line(text))
            + list(wall_of_text(text))
            + ([] if dest in ("chat", "setup") else list(so_chain(text)))
            + ([] if dest in ("chat", "setup") else list(exclamation_marks(text))))


# Where the entailment pass runs without being asked. A document is drafted once and
# read many times, so a second of model time buys more there than on a chat reply.
DEEP_BY_DEFAULT = {"pr", "doc", "notion", "ticket"}


def measured_layers(text, dest=DEFAULT_DEST, deep=False, quick=False, voice=True):
    """Print the stylometry block, the voice line and, when asked, the entailment block.

    Returns the names of the layers that produced output, for the --report line.
    No layer can fail a run: a flagged feature says what to vary, the voice line is
    a reading, and the caller's exit code comes from the rules alone.
    """
    ran = []
    if slopmodels is None:
        return ran
    parse = deep or (dest in DEEP_BY_DEFAULT and not quick)
    lines, flagged = slopmodels.stylometry_report(text, parse)
    if lines:
        ran.append("stylometry+parse" if parse else "stylometry")
        print(f"\nSHAPE ({flagged} past his range), nothing here fails the run:")
        print("\n".join(lines))
    # On every surface, chat included: the reading costs a few seconds and the agent
    # drafts it was fitted on are exactly the short pieces that go out under his name.
    if voice:
        line, note = slopmodels.voice_report(text)
        if line:
            ran.append("voice")
            print(f"\n{line}")
        elif note:
            print(f"\n{note}")
    if parse:
        lines, note = slopmodels.entailment_report(text)
        if note:
            print(f"\n{note}")
        elif lines:
            ran.append("entailment")
            print("\nSAID TWICE, one clause already carries the other:")
            print("\n".join(lines))
        else:
            ran.append("entailment")
    return ran


def report(path, text, dest=DEFAULT_DEST, deep=False, quick=False, voice=True):
    confirmed = confirmed_hits(text, dest)
    if dest == "slack":
        confirmed += list(slack_paste_markup(text))
    watch = list(scan(strip_code(text), WATCHLIST))
    words = len(text.split())
    record(path, confirmed, watch, words, dest)
    if confirmed:
        print(f"{path}: {len(confirmed)} CONFIRMED hits, {words} words: not clean, fix before sending")
    elif watch:
        print(f"{path}: {len(watch)} watchlist hits, {words} words")
    else:
        print(f"{path}: clean of rule hits, {words} words")

    if confirmed:
        print(f"\n{path} — CONFIRMED ({len(confirmed)}), fix these:")
        for lineno, line, label, fix, matched in confirmed:
            print(f"  {path}:{lineno}  {label} -> {matched!r}")
            print(f"    {line[:110]}")
            print(f"    instead: {fix}")
    if watch:
        print(f"\n{path} — WATCHLIST ({len(watch)}), ask the author before promoting:")
        for lineno, line, label, fix, matched in watch:
            print(f"  {path}:{lineno}  {label} -> {matched!r}")
            print(f"    {line[:110]}")
            print(f"    instead: {fix}")
    if confirmed:
        print("\n" + route(confirmed, words, len(text.strip()), dest))
        print("\nOpen the file and rewrite the sentence. Never patch a hit with sed, a "
              "search-and-replace\nor any other blind edit: a clean re-run proves the phrase "
              "is gone, not that what\nreplaced it is a sentence. Read the new wording in its "
              "paragraph before you re-run.\nIf a rule leaves no natural wording, take the "
              "alternative it suggests rather than\nbending the sentence around it.")
    layers = ["regex"] + measured_layers(text, dest, deep, quick, voice)
    print(f"\nlayers run: {', '.join(layers)}")
    return 1 if confirmed else 0


def record(path, confirmed, watch, words=0, dest=DEFAULT_DEST):
    """Append one line per run to LOG, so the script can show what it has caught.

    Each hit stores the matched fragment and the full line it sat in. The line
    is the slopgrave: the author wants the worst snippets kept verbatim so they
    can be pulled into something later (a wall of AI-sounding sentences), and a
    fragment on its own is not funny. The `dest` field records where the copy was
    headed, so the ledger can show the hit rate per surface. The log stays on
    this machine and is never published as-is. Any failure here is swallowed,
    because a broken log must never fail a check.
    """
    try:
        hits = [
            {"tier": tier, "label": label, "match": matched, "line": line[:300]}
            for tier, rows in (("confirmed", confirmed), ("watchlist", watch))
            for _lineno, line, label, _fix, matched in rows
        ]
        entry = {
            "ts": datetime.datetime.now().isoformat(timespec="seconds"),
            "path": os.path.basename(path),
            "dest": dest,
            "words": words,
            "hits": hits,
        }
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
    except OSError:
        pass


def stats():
    """Print what the log says the script has caught."""
    if not os.path.exists(LOG):
        print(f"no log yet: {LOG}")
        return 0
    runs = []
    with open(LOG, encoding="utf-8") as fh:
        for line in fh:
            try:
                runs.append(json.loads(line))
            except ValueError:
                continue
    if not runs:
        print(f"log is empty: {LOG}")
        return 0

    drafts = {r["path"] for r in runs}
    days = {r["ts"][:10] for r in runs}
    with_hits = [r for r in runs if r["hits"]]
    counts = {}
    tiers = {"confirmed": 0, "watchlist": 0}
    for r in runs:
        for h in r["hits"]:
            counts[(h["tier"], h["label"])] = counts.get((h["tier"], h["label"]), 0) + 1
            tiers[h["tier"]] = tiers.get(h["tier"], 0) + 1

    print(f"{len(runs)} runs over {len(drafts)} files on {len(days)} days "
          f"({min(days)} to {max(days)})")
    print(f"{len(with_hits)} runs found something, {len(runs) - len(with_hits)} were clean")
    print(f"hits: {tiers['confirmed']} confirmed, {tiers['watchlist']} watchlist")

    if counts:
        print("\nwhat it caught:")
        for (tier, label), n in sorted(counts.items(), key=lambda kv: -kv[1]):
            print(f"  {n:4}  {label} ({tier})")

    fired = {label for _tier, label in counts}
    for tier, rules in (("confirmed", CONFIRMED + OUTWARD_ONLY), ("watchlist", WATCHLIST)):
        never = [label for _p, label, _f in rules if label not in fired]
        if never:
            print(f"\nnever fired, {tier}:")
            for label in never:
                print(f"        {label}")
    return 0


def trend(period="week"):
    """Print what the log says about the writing over time.

    Two series, and neither is a grade. Confirmed hits per check comes from this
    script; the reading grade comes from readability.py, which appends to the same log.
    Each entry stores how many rules were live, because adding a rule raises the hit
    rate without the writing having changed, and the line is unreadable without it.
    """
    if not os.path.exists(LOG):
        print(f"no log yet: {LOG}")
        return 0
    buckets = {}
    with open(LOG, encoding="utf-8") as fh:
        for line in fh:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            ts = r.get("ts", "")
            if len(ts) < 10:
                continue
            key = ts[:7] if period == "month" else _week_of(ts[:10])
            b = buckets.setdefault(key, {"runs": 0, "hits": 0, "grades": [], "words": []})
            if r.get("kind") == "readability":
                if r.get("grade") is not None:
                    b["grades"].append(r["grade"])
                continue
            b["runs"] += 1
            b["hits"] += sum(1 for h in r.get("hits", []) if h.get("tier") == "confirmed")
            if r.get("words"):
                b["words"].append(r["words"])

    rows = [(k, b) for k, b in sorted(buckets.items()) if b["runs"] or b["grades"]]
    if not rows:
        print(f"log is empty: {LOG}")
        return 0

    label = "month" if period == "month" else "week from"
    print(f"{label:12}  checks   hits/check   med words   reading grade   rules")
    for key, b in rows:
        rate = f"{b['hits'] / b['runs']:10.2f}" if b["runs"] else f"{'-':>10}"
        wd = (f"{sorted(b['words'])[len(b['words']) // 2]:11}" if b["words"]
              else f"{'-':>11}")
        rd = (f"{sum(b['grades']) / len(b['grades']):15.1f}" if b["grades"]
              else f"{'-':>15}")
        print(f"{key:12}  {b['runs']:6}  {rate}  {wd}  {rd}   {len(CONFIRMED) + len(OUTWARD_ONLY) + len(WATCHLIST):5}")
    print("\nHits per check is a rate, not a verdict. A rise in the rule count lifts it "
          "on its\nown, so read a change against how many rules were live at the time.")
    return 0


def sample_baseline():
    """Hits the author's older samples already carried, per rule."""
    try:
        with open(SAMPLE_BASELINE, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _week_of(day):
    d = datetime.date.fromisoformat(day)
    return (d - datetime.timedelta(days=d.weekday())).isoformat()


# A label that names a bare word promises the pattern catches that word standing
# alone in an ordinary sentence. Two rules have shipped narrower than their label
# (one caught the past tense only, one only in front of a chosen noun), so the
# self-test now holds every label to its promise before it looks at the samples.
# A label that names a sense ('"hold" for something being true') is scoped on
# purpose and is not held to the bare word.
LABEL_WORD = re.compile(r'^(?:the word |the verb )?"([a-z][a-z-]*)"(?![^,]* for )')
FRAMES = ("We {w} it.", "The {w} is here.", "It will {w} the file.", "They are {w} now.")


def unkept_label_promises(rules):
    """Labels whose bare word slips past their own pattern in every plain frame."""
    unkept = []
    for pattern, label, _fix in rules:
        m = LABEL_WORD.match(label)
        if not m:
            continue
        word = m.group(1)
        if not any(re.search(pattern, frame.format(w=word), re.IGNORECASE) for frame in FRAMES):
            unkept.append(f'{label}: the pattern misses "{word}" on its own')
    return unkept


def self_test(record=False, allow_rise=False):
    """A rule that newly fires on the author's own verbatim samples is broken.

    The samples are text he wrote himself, so a hit there is a false positive by
    definition. This is the guard against a borrowed banlist quietly sanding off
    his actual voice (his real writing is full of fragments, trailing '..',
    exclamation marks and emoji, all of which generic anti-slop rules ban, and
    which is why no rule here bans them).

    His older samples predate many of the rules and carry hits the rules were
    added knowing about. Those live in slopcheck-sample-baseline.json, recorded
    per rule, so the test measures the rise rather than the total: a rule added
    today that reaches his voice fails, and the history stays verbatim. Re-record
    with --record-baseline after editing the samples, and read the diff.
    """
    stall_cases = [("the build stalled", 1), ("the status `stalled` is literal", 0),
                   ("see https://example.com/stalled", 0)]
    stall_bad = [c for c, want in stall_cases if len(list(stall_jargon(c))) != want]
    if stall_bad:
        print(f"self-test FAILED: stall rule wrong on {stall_bad}")
        return 1
    unkept = unkept_label_promises(CONFIRMED + OUTWARD_ONLY + WATCHLIST)
    if unkept:
        print(f"self-test FAILED: {len(unkept)} label(s) promise more than their pattern catches")
        for line in unkept:
            print(f"  {line}")
        return 1
    paths = sorted(glob.glob(os.path.join(SAMPLES_DIR, "*.md")))
    if os.path.exists(SAMPLES_INDEX):
        paths.insert(0, SAMPLES_INDEX)
    if not paths:
        print(f"missing sample corpus: {SAMPLES_DIR}", file=sys.stderr)
        return 2
    text = ""
    for path in paths:
        with open(path, encoding="utf-8") as fh:
            text += fh.read() + "\n"
    # Only the quoted samples themselves, and only the ones the author wrote. A `>>`
    # line is text he pasted or forwarded (an AI review he is quoting, someone
    # else's message): it stays in the file for context but it is not their voice,
    # so a rule firing on it is not a false positive.
    body = "\n".join(
        ln for ln in text.splitlines()
        if ln.startswith(">") and not ln.startswith(">>")
    )
    paras = "\n\n".join(
        ln for ln in text.splitlines()
        if ln.startswith(">") and not ln.startswith(">>")
    )
    hits = (list(scan(body, CONFIRMED + OUTWARD_ONLY + WATCHLIST)) + list(bare_ticket_keys(body))
            + list(bare_section_refs(body)) + list(bare_pr_refs(body))
            + list(bare_arrow_chain(body)) + list(parallel_openings(paras))
            + list(shell_jargon(body)) + list(live_jargon(body))
            + list(cut_jargon(body)) + list(yield_jargon(body))
            + list(stall_jargon(body))
            + list(year_first_dates(body))
            + list(count_announcements(body))
            + list(unexpanded_acronyms(body))
            + list(so_chain("\n\n".join(re.sub(r"^>\s?", "", ln)
                                       for ln in body.splitlines()))))
    counts = collections.Counter(h[2] for h in hits)
    base = sample_baseline()
    if record:
        # A rule's count going up is the thing the test exists to catch, so recording
        # it is a decision, made one rule at a time and out loud. Without that, one
        # re-record after a widened rule exempts every place the rule now fires.
        rises = {label: (base.get(label, 0), n) for label, n in counts.items()
                 if n > base.get(label, 0)}
        for label, (was, now) in sorted(rises.items()):
            print(f"  {label}: {was} -> {now}")
        if rises and not allow_rise:
            print(f"not recorded: {len(rises)} rule(s) fire more than the baseline "
                  f"allows. Rerun with --allow-rise once each rise above is meant.")
            return 1
        with open(SAMPLE_BASELINE, "w", encoding="utf-8") as fh:
            json.dump(dict(sorted(counts.items())), fh, indent=2)
            fh.write("\n")
        print(f"recorded {sum(counts.values())} historical hits "
              f"across {len(counts)} rules")
        return 0
    risen = {label: (n, base.get(label, 0))
             for label, n in counts.items() if n > base.get(label, 0)}
    if not risen:
        carried = sum(min(n, base.get(label, 0)) for label, n in counts.items())
        print(f"self-test passed: no rule fires on the author's own writing "
              f"beyond the {carried} hits his older samples already carried")
        return 0
    hits = [h for h in hits if h[2] in risen]
    if not hits:
        print(f"self-test passed: 0 false positives across {len(body)} chars of samples")
        return 0
    print(f"self-test FAILED: {len(hits)} new hit(s) on the author's own writing")
    for label, (now, was) in sorted(risen.items()):
        print(f"  {label}: {now} hits, baseline {was}")
    for lineno, line, label, _fix, matched in hits:
        print(f"  {label} -> {matched!r}")
        print(f"    {line[:110]}")
    return 2


IGNORE_FILE = ".slopcheckignore"


def ignore_patterns(path):
    """(root, patterns) from the nearest .slopcheckignore above path, or (None, [])."""
    directory = os.path.dirname(os.path.abspath(path))
    while True:
        candidate = os.path.join(directory, IGNORE_FILE)
        if os.path.isfile(candidate):
            try:
                with open(candidate, encoding="utf-8") as fh:
                    lines = fh.read().splitlines()
            except OSError:
                return None, []
            patterns = [l.strip() for l in lines
                        if l.strip() and not l.lstrip().startswith("#")]
            return directory, patterns
        parent = os.path.dirname(directory)
        if parent == directory:
            return None, []
        directory = parent


def ignored(path):
    """The pattern excluding this file, or None.

    One pattern per line, matched against the path relative to the directory
    holding the ignore file. A pattern ending in / covers everything under that
    directory; anything else is an fnmatch against the relative path and the
    basename.
    """
    if os.path.abspath(path) in NEVER_CHECK:
        return "a verbatim record, never ours to rewrite"
    root, patterns = ignore_patterns(path)
    if not patterns:
        return None
    relative = os.path.relpath(os.path.abspath(path), root)
    base = os.path.basename(relative)
    for pattern in patterns:
        if pattern.endswith("/"):
            if relative == pattern[:-1] or relative.startswith(pattern):
                return pattern
            continue
        if fnmatch.fnmatch(relative, pattern) or fnmatch.fnmatch(base, pattern):
            return pattern
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("paths", nargs="*", help="files to check, or - for stdin")
    ap.add_argument("--for", dest="dest", choices=ALL_DESTS, default=DEFAULT_DEST,
                    metavar="DEST",
                    help="where the copy is headed (%(choices)s); decides who rewrites "
                         "a hit and is logged in the ledger. Default: %(default)s")
    ap.add_argument("--test", action="store_true",
                    help="run rules against writing-samples/; any hit is a false positive")
    ap.add_argument("--stats", action="store_true",
                    help="summarise what the log says the script has caught")
    ap.add_argument("--trend", nargs="?", const="week", choices=["week", "month"],
                    help="hit rate and reading grade over time, from the log")
    ap.add_argument("--quick", action="store_true",
                    help="skip the parse and entailment passes even on a document surface: "
                         "a first draft that has to go out now, with the deep pass to follow")
    ap.add_argument("--deep", action="store_true",
                    help="run the entailment pass; on by default for a document surface")
    ap.add_argument("--calibrate", action="store_true",
                    help="recompute the stylometry baseline from writing-samples/")
    ap.add_argument("--no-voice", action="store_true",
                    help="skip the voice reading (the grammar and style scorers)")
    ap.add_argument("--train-voice", action="store_true",
                    help="refit the voice scorers on writing-samples/ and the agent drafts "
                         "in the transcripts; run after the samples change")
    ap.add_argument("--no-ignore", action="store_true",
                    help="check a file even where .slopcheckignore excludes it")
    ap.add_argument("--record-baseline", action="store_true",
                    help="re-record the hits the older samples carry, then read the diff")
    ap.add_argument("--allow-rise", action="store_true",
                    help="let --record-baseline raise a rule's count above the baseline")
    args = ap.parse_args()

    if args.trend:
        sys.exit(trend(args.trend))
    if args.stats:
        sys.exit(stats())
    if args.calibrate:
        if slopmodels is None:
            print("slopmodels.py is missing from the script directory", file=sys.stderr)
            sys.exit(2)
        sys.exit(slopmodels.calibrate())
    if args.train_voice:
        helper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "slop_voice.py")
        sys.exit(subprocess.call([slopmodels.NLI_PYTHON, helper, "train"]))
    if args.record_baseline:
        sys.exit(self_test(record=True, allow_rise=args.allow_rise))
    if args.test:
        sys.exit(self_test())
    if not args.paths:
        ap.error("give a file path, - for stdin, --test, --stats or --trend")

    status = 0
    for path in args.paths:
        if path == "-":
            status |= report("<stdin>", sys.stdin.read(), args.dest, args.deep, args.quick,
                             not args.no_voice)
        else:
            pattern = None if args.no_ignore else ignored(path)
            if pattern:
                source = ("built in" if os.path.abspath(path) in NEVER_CHECK
                          else IGNORE_FILE)
                print(f"{path}: excluded, {source} ({pattern})")
                continue
            with open(path, encoding="utf-8") as fh:
                status |= report(path, fh.read(), args.dest, args.deep, args.quick,
                                 not args.no_voice)
    sys.exit(status)


if __name__ == "__main__":
    main()
