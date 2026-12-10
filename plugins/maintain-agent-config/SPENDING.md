# Before you spend his money

Referenced from `~/.claude/CLAUDE.md`. In force on every request. It covers metered services
somebody bills him for. Claude's own token spend is not covered here.

## The rule

Before running anything that hits a metered service more than about twenty times, stop and tell
him: what the service is, how many calls, the price of a call if you know it, and the total you
expect. Then wait. He decides.

A service with its own concurrency cap or per-session price can set its own threshold in the instructions of the work it belongs to. Write any sequential-run rule that applies into every brief that opens sessions.

Metered means somebody sends an invoice for it: the Anthropic API, Gemini, Google
Cloud and BigQuery, any eval that calls a model to grade, and any paid endpoint a repo
reaches for. A local script, a test suite, a build and a git operation are free, however long
they run.

## Where the bill actually shows up

The command tells you nothing. `python3 backfill.py` looks free and makes five thousand calls
inside, and no guard can see that from the outside. So the trigger is what the code does, not
what the command looks like:

- Read the script before you run it when you did not write it, and count the calls it makes per
  item and the items it runs over.
- A loop whose length comes from a file, a query or an API page is unbounded until you have
  counted it. Count it first.
- A retry that wraps a paid call multiplies the bill by its attempts.
- A subagent inherits none of this from your brief unless you write it in.

## Saying it

One line, with the numbers: "This runs the translation eval over 340 phrases against a paid model API, about
340 calls. Go ahead?" Where you cannot bound it, say that instead, since an unbounded run is the
one that needs him most.

Stopping to ask needs a turn. The reason to do it anyway is that nobody notices this class of
mistake until the invoice arrives, which is long after the session that caused it.

## The Claude plan

The author's Claude plan is a £180 a month subscription that resets weekly, about 4 times a month, so about £45 a week. Never quote API dollar figures. State the spend as a share of the weekly usage limit and the matching pounds out of £45.
