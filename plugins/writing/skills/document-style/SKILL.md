---
name: document-style
description: >-
  The document half of the author's writing rules: how to structure and format a
  long-form piece. Read this before writing a research doc, a Notion page, a
  Linear ticket body, a spike write-up, a design doc, a README, a runbook,
  release notes, or a written summary of an investigation, and before editing one
  that already exists. The always-on instruction file carries the rules that work
  everywhere, including chat, and this file does not repeat them, and it is the
  base layer under copy the user sends under their own name, where their personal
  voice file wins on every point of conflict.
metadata:
  version: "2.3.0"
---

# Google style, for documents

Source: https://developers.google.com/style. The always-on writing file holds the rules that
apply to everything, chat included, and they still bind here. This file adds what only a document
needs, and does not restate them.

## Name the reader first

Before the first sentence, decide who reads this. For most of what the author asks for it is a
product owner or someone in leadership, not an engineer, even when the subject is deeply
technical.

For that reader, describe what the system does in the words they already use. Class names, event
names, environment variables, sweep intervals, token fields and file paths tell them nothing they
can act on, and every one of them is a place to stop and decode. Put all of it in an "In the code"
callout, which exists so a reader can skip it and an engineer can check your work.

Not "`SessionPool` maps live connections to the session identifier from the client's token, and
connections expire after 15 minutes, swept every 30 seconds" but "when a user drops off a
recording and comes back, they get the same open connection, and it is held for 15 minutes".

## Voice

A knowledgeable colleague explaining something they have actually done. Informative and plain,
neither chatty nor stiff.

- Too informal: "Dude! This API is totally awesome!"
- Right: "This API lets you collect data about what your users like."
- Too formal: "The API documented by this page may enable the acquisition of information
  regarding user preferences."

No exclamation marks. No internet shorthand ("tl;dr", "ymmv", "iirc"). No humour that depends on
shared context. No culturally specific references: no sport, holidays, films, or regional idiom.

## Sentences and words

- **No stacked noun modifiers.** "the review app database seed container failure mode" is four
  nouns deep. Rewrite with prepositions.
- **No throat-clearing before the point.** Say the thing on its own.
- **No "please" in instructions.**
- **Watch the count-before-the-list rule across sections as well as within one.** Three sections
  that each open with "Two things" is a rhythm nobody writes by hand.
- **Never let the document talk about itself.** A limitation is real and should stay, but attach
  it to the claim it belongs to: "nobody has measured how many connections are open at once", not
  to the document. A document narrating its own boundaries comes across as the author defending themselves.
- **Write for what the reader can see.** A reviewer holds the pull request and the linked ticket:
  none of your local branches, chat history, earlier attempts or sessions they were not part of. Every
  claim has to be checkable from that.
- **Say what a link is and which part of it backs the claim**, in the sentence itself. For a
  specification, say what it requires. Explain any term you carry across from a source: a name
  that means something inside another product's documentation means nothing to our reader.

## Structure

- **One topic per paragraph, and short paragraphs.** A paragraph carrying two subjects splits.
  Three or more parallel facts become a bulleted list; a sequence becomes a numbered list; a long
  section gets subsections. A wall of unbroken text is where readers get lost, and the author flags it
  every time.
- **Headlines first, drill-down second.** Open every section with the takeaway in a sentence or
  two, then let lists, subsections, or toggles carry the depth.
- **Anything compared on shared attributes is a table.** Options against price, tickets against
  status, measurements against conditions. Three sentences each saying "X uses Y and needs Z" is
  a table written out longhand, and the reader rebuilds the table in their head to compare.
- **A heading introduces its own list.** Under a heading, go straight to the items: a sentence
  that restates the heading or announces what the list holds carries nothing. A lead-in earns its
  line only when it says something the heading does not.
- **A fault found and fixed during the work appears as the current behaviour**, never as "a fix
  the PR now carries". The reader meets the document and the work as finished things.
- **If a section can be deleted without losing information, delete it.**
- **Never open a document by explaining a concept.** Make the first plain sentence the one thing the whole document argues, and make every section feed it. Put any explainer in a toggle titled so a reader who knows it can skip it, and never open a Notion page with a callout. Drop metaphor headings and analogies that rate the reader's understanding. A second pass only removes words: the visible count falls.
- **Every recommendation in an RFC or proposal is numbered and has a home:** the existing page, process, Linear setting or repo file it changes, and the exact line added or replaced. Open the proposal section with a table of number, proposal, and where it lives. Search Notion for the existing page before naming a home, and propose creating a page by name where none exists.
- **Compare options on differences only.** A con every option shares sits in one note covering all of them, or nowhere, and minor cons ("needs a script") are left out. Evaluate keyboard and mouse separately for UI options.
- **A table that names people marks the ones who have left:** "no longer part of the team, left <month> <year>" in a comments column. Last activity is a proxy, so give the date and ask the author to confirm employment before asserting a departure. Never truncate a per-person table: show every row that clears the threshold, or say which are omitted.
- **A document handed to a colleague (or their agent)** points at exact files ("compare `a/x.png` with `b/x.png`"), links each repo file, shows a snippet per fix and uses a picture where the point is visual. It leaves out what the linked source guide already says, anything outside the reader's repo, test counts and how far a branch sits behind main. Check a claim about an image against the real file, and show transparency on a checkerboard.

## Formatting

- **Match the destination's renderer.** GitHub, Linear and Notion render markdown, so use fenced
  code blocks with a language, `inline code`, `-` bullets, real links, and `path/to/file.ts:61` so
  code links. Slack renders none of that: single backticks and fenced blocks carry the code, and
  line breaks and plain-line pseudo-headings do the structuring. Emoji belong in Slack.
- **Build a Notion page so it can be skimmed.** Open with a table of contents block on anything
  longer than a screen. Put the sections the reader decides from (summary, options, risks, next
  steps) in the open, and fold the rest into toggles: explainers, each concern or question with
  its answer, the detail of how something was measured, the code callout. A reader in a hurry then
  reads the open sections and the toggle titles, and opens only what they need.
- **On a Notion page, each kind of content has a block type, so use it.** A table for anything
  compared, a callout for the one thing the reader must not miss, a toggle for depth, a code
  block for anything they might copy, a heading for each decision, a divider between decisions.
  Three paragraphs in a row is the signal that one of them wants a block. The same holds for a
  Linear ticket or a GitHub description in the markdown those renderers have: table, code fence,
  heading, list.
- **Sentence case** for titles and headings. "Where the sync script writes", not "Where The Sync
  Script Writes".
- **Serial commas.** "tests, lint, and type checks".
- **Unambiguous dates.** "19 Aug 2026", never a numeric format that a reader in another region
  could misread.
- **Code font** for paths, filenames, commands, variables, values and flags.
- **Bold for UI elements and for structural labels.** A bolded lead-in that opens a bullet or a
  callout helps a reader skimming the page find the point. What stays banned is
  bold for emphasis, a word bolded mid-sentence to make it hit harder.
- **Descriptive link text.** Not "click here" or a URL on its own, but what the reader opens. Prefer
  a permalink that opens the exact thing you are pointing at.
- **Numbered lists for sequences, bulleted lists for everything else.** Keep list items
  grammatically parallel.
- **Alt text on every image**, describing what the image shows.

## Procedures

- Introduce the steps with a sentence ending in a colon.
- State the location before the action: "In the review app namespace, delete the seed pod".
- State the goal before the action: "To rebuild the index, run `bun run reindex`".
- Keep the action and its result in the same step.
- Mark optional steps with a leading "Optional:", not parentheses.
- One step, one action. Combine sequential clicks with angle brackets: **File > New**.
- Use a bulleted item, not a numbered list, for a single-step procedure.
- Document the one best way to do something, not every alternative.
- Say what a command does, then show it, rather than announcing that a command follows.

## Editing a document that already exists

Fetch it again first. A Linear ticket, a pull request description, a Notion page: the author may
have edited it since you last read it, and his edits usually remove something. Re-read the live version,
then change only the part you mean to change, with a targeted edit rather than by sending a whole
new body. Sending a body you composed earlier silently restores every sentence he removed, and a
deletion of his is a decision.

Where a targeted edit is not available, diff your version against the live one and carry his
changes across before you write.

Read the domain's Notion skill, where there is one, before editing a page.

## Before it goes anywhere

Write the document to a file, even where the destination is Notion or a ticket and no file is
otherwise needed, then run `python3 ${CLAUDE_PLUGIN_ROOT}/hooks/lib/slopcheck.py <file>`.

Every document gets two passes, and the second pass only removes. The first pass gets the content
down. The second pass reads it as the reader, with one question per sentence: does this change
what they decide or do? A sentence that does not goes, a point made twice keeps its first
appearance, and an explainer longer than the thing it explains gets shortened.

Run `slopcheck` again afterwards and read the word count: if it did not fall, the second pass
has not happened.

A document that reports measurements quotes one results file. The script that measured writes
every figure to that file, and the doc, its tables, its charts and any video captions draw each
number from it. A re-run rewrites the file, and every figure that changed gets updated in the doc
in the same pass, so the doc, the table and the video never disagree.

Before the document is published, send it to a fresh `fact-checker` agent. It returns a table of
every number, name and quote with its source and a status. Fix or drop every row marked
incorrect, and verify or drop every row marked unresolved, before it goes out.

## When this file is not enough

The full guide has pages this one does not cover. Fetch the specific page when a document needs
it:

- Word list: https://developers.google.com/style/word-list
- Lists and tables: https://developers.google.com/style/lists
- Code samples: https://developers.google.com/style/code-samples
- Accessibility: https://developers.google.com/style/accessibility
- Inclusive language: https://developers.google.com/style/inclusive-documentation
