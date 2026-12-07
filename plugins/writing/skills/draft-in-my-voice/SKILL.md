---
name: draft-in-my-voice
description: "The pipeline for producing copy the author will send under their own name: a Slack message, PR description, review comment, ticket body, customer reply, release note, commit message. Picks the register, drafts to a file, runs it through slopcheck, and hands it back paste-ready. Use before writing anything the author will send as themselves, and whenever a draft comes back with slopcheck hits to fix."
metadata:
  version: "2.2.0"
---

# Draft as me

The sequence for copy going out under the author's name. **The voice rules are not repeated
here:** they live in `~/.claude/WRITING-AS-ME.md`, verbatim examples in `~/.claude/writing-samples/`
(one file per destination, indexed by `~/.claude/WRITING-SAMPLES.md`),
and `~/.claude/WRITING.md` is the floor under everything on any point the voice file is silent
about. Read them; this file is the process around them.

## First, whose voice is it

Getting this wrong reads worse than a clumsy sentence.

- **Theirs.** Slack messages, PR descriptions, ticket bodies, review comments they are making,
  customer replies, commit messages. This skill applies.
- **Yours.** A note saying what you changed, a summary of a review pass you ran, a report that a
  check now passes. These follow `WRITING.md`, not the voice file.

## Steps

1. **Pick the register before drafting.** Internal casual, design and product discussion,
   announcement or release note, or customer-facing. The last one is a real gear change and the
   only place the author writes formally. `WRITING-AS-ME.md` describes each.
2. **Read the samples file for the destination**, for anything longer than a couple of lines.
   `~/.claude/WRITING-SAMPLES.md` maps each destination to its file: Slack has three (announcements,
   dev discussion, casual), and customer replies, PR descriptions, review comments, Linear, Notion,
   commits and code comments have one each. Read the one matching where the copy is going, and a
   second only when the piece sits between two. Skip them only for a one-line Slack reply.
3. **Match the destination's renderer.** Slack renders no markdown headers. GitHub, Linear and
   Notion do. Emoji belong in Slack only.
   - **Slack copy the author pastes himself carries each URL on its own in parentheses, and
     mentions as plain `@Name`.** `<url|text>`, `[text](url)` and `<@U012ABCDE>` all paste
     into the composer as literal text. Those forms work only in a message sent through the
     Slack tool. Where he wants linked text, he selects it in Slack and adds the link himself.
     `slopcheck --for slack` fails a draft carrying any of them.
4. **Write it to a file**, even when the destination is Slack or a ticket and no file is otherwise
   needed. There is nothing to check otherwise.
5. **Run `python3 ~/.claude/lib/slopcheck.py <file>`** and fix the hits by rewriting each
   sentence. Never `sed`, never a blind search-and-replace: a swap made without reading the
   result back leaves a clause pointing at something that has gone.

6. **Send it to the `writing-critic` agent**, every time, however short. Give it the file path
   and nothing else: leave out the ticket, the investigation and the conversation. It has no attachment to the
   wording, and a reader who arrives at the copy cold has none either. It reads the voice file
   and the samples, trims to the budget, fixes what sounds machine-written, re-runs slopcheck,
   and stamps the version it hands back.

   The emission guard (the slopcheck tool) refuses a commit message, PR body, review comment,
   Slack message, Linear comment or email that carries no stamp or that runs past the ceiling
   for its surface. So the critic's version is the one that
   leaves: `git commit -F <file>`, `gh pr create --body-file <file>`, or the text pasted
   verbatim. Never run `critic-stamp.py` from this session; the stamp stands for the pass.

7. **Read the critic's version against your draft and check every fact it touched.** With no
   context it cannot tell a true claim from a plausible one, so it will write a tidy summary of
   a mechanism it has never seen. It judges the writing and the facts stay yours. A fact you
   change after its pass changes the hash, so send the file through the critic once more.

8. **Post it when the author asks you to, otherwise hand it back.** A request to update, post or
   send the copy ("update the PR description", "post it") is the author's authorisation: post it
   yourself, reading the live version first. Without one, hand it back in the chat reply,
   paste-ready, one block per message, wrapped in a fence of four or more backticks so nested
   code fences still work and the copy-draft shortcut can find it.

   - **Post only the artefact the request names, and say in the reply what went out and where**
     (surface, ticket or pull request, and what it says). A picture means a picture: extra
     put extra context in the chat reply for him to decide on, because a comment under his name is
     his reputation and he decides what it says.
   - **A pasted draft is not a post request.** When he pastes his own wording of something you
     drafted, he wants it tidied. He often posted it already, so check what is there first (on
     Linear, `list_comments`) and reply in the existing thread with `parentId` rather than
     adding a second top-level comment. Where one message holds a pasted draft and a separate
     instruction, "go ahead" answers the instruction only: name the action you will run.
   - **Tidying keeps his sentences.** Fix the label line, a typo, a length overrun or a banned
     phrase, and leave his phrasing, order and tone. Diff the tidied text against his before
     posting, put back any sentence of his that changed, and offer a fact or permalink in chat as
     an addition.

## Notes

- If slopcheck fires a watchlist rule on real copy, show the author the line and the plain
  alternative and ask whether it should become a permanent rule in `WRITING-AS-ME.md`. Do not add
  it yourself.
- Commit messages are copy as the author, and they have their own section in
  `agents/14-writing-tickets-prs-commits.md`. Never an agent attribution trailer on one
  and never a ticket key. the `bash-command-guard` mod refuses a message carrying either.
- Asked to draft something, put it in the chat reply. Do not persist it to a file, a ticket, or
  anywhere else beyond the working file this process needs, and do not run side effects around it
  (the repo conventions: hand back work in the form the request asked for, and no further).
