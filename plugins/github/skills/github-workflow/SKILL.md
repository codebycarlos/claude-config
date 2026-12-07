---
name: github-workflow
description: How GitHub work gets done here. Pushing a branch, opening and updating a PR, the follow-through after a push, reviewing a PR, replying to human and bot reviewers, and the API traps around pending review drafts and permalinks. Use when asked to push, open or update a PR, draft a review or a reply, chase CI, or work through a reviewer's feedback on his PR together.
metadata:
  version: "3.1.3"
---

# GitHub

The branch and status when this skill loaded:

!`git branch --show-current; git status -sb | head -20 || true`

The sequence for GitHub work. Commit messages, PR titles and descriptions, branch names,
review etiquette and the CI setup live in the repo's `AGENTS.md` and the sections it names.
Read the section, then follow the sequence.

## Commit types

The subject opens `type(scope): subject`, and the type comes from this list and no other, in every
repo:

| Type | What it covers |
|---|---|
| `feat` | Adding a new feature |
| `fix` | Fixing a bug |
| `docs` | Updating documentation |
| `refactor` | Changing code without changing the functionality, so it needs regression testing |
| `test` | Adding tests |
| `deps` | Updating dependencies, which can break code, so never a `chore` |
| `ci` | Continuous integration, which needs no QA since it does not reach the product |
| `chore` | Maintenance: version bumps, and typos that cannot be squashed |
| `style` | Visual changes: CSS, fonts, colours, padding, images |
| `perf` | Performance: removing N+1 queries, solving memory leaks, rewriting inefficient code |

A commit that fits none of them is doing more than one thing, and splits. `hotfix` is not on the
list, whatever a repo's own convention file says.

The same standard fixes three subjects: `chore: version bump`, `deps: latest versions`,
and `docs: fix typo` for a typo that cannot be squashed into an earlier commit on the branch.

## Before any push

- **Never leave uncommitted changes in any checkout or worktree**, whether you made them or found
  them. Commit your own work on its branch; if you find changes you didn't make and can't place,
  stop and ask before touching anything. Only the author leaves uncommitted changes. Repo
  exceptions live in that repo's `AGENTS.md` (where `AGENTS.md` itself stays
  uncommitted).
- **Push without asking**, including force-pushing the author's own branches (always
  `--force-with-lease`). This is the default on every branch, a pull request someone has already
  reviewed included: he says when to hold one back, and until he does, finished work goes out.
  - Doing the work and then asking permission to push it adds a turn for him to answer, and the
    branch counts as untouched until he does.
  - Every branch in a repo under the author's own GitHub account is his.
- **Say nothing about a pull request having been reviewed or approved when you push to it.** The
  author knows who reviewed it and tells them himself, so the reminder is noise.
  - A rebase that hits a conflict in a layer someone else reviewed is the one stop: resolve
    nothing, report the files, and wait, since the resolution changes what was approved.
- **Stage by name.** Never `git add -A` or `git commit -a`. A change that was already uncommitted when you started (`AGENTS.md`, a stash you popped) stays out of the commit, and a convention that belongs in the repo gets its own PR.

## Getting a branch out for review

Once the work is done and before the commits below are tidied or any PR opens, propose the layout and wait for the author to accept it: the chain of small stacked PRs (see Stacks), each covering one reviewable part, and the commit story inside each, where every commit is one unit of work a reviewer reads in order and never one big commit. A reviewer should understand each PR at a glance. When he gives no answer, carry on with the proposed layout.

1. Commit anything outstanding to the repo's commit convention. If the work belongs inside a
   commit already on the branch, fold it in with `--fixup` plus a non-interactive autosquash
   rather than stacking a follow-up.
2. **Run the why-this-change check and act on every hit** before the push:
   `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/why-this-change.py <base> HEAD`. It lists the diff lines a reviewer
   will ask "why this change?" about: whitespace and formatting passes, reordered imports,
   comment edits on untouched code, blocks moved as-is, and a constant or helper pulled out and
   used once. Each hit is removed, or its reason is given in the commit body.

   It sees patterns, not intent, so read the rest of the diff with the same question: does the
   change need this line? A rename, a reword, a tidy-up or a refactor the feature did not force
   is a line to remove however small, and it belongs in its own commit or its own PR, or not at
   all.
3. **Run the checks the repo's `AGENTS.md` names** (dead-code delta, convention checks, type checks) and
   fix what the branch adds before the push.
4. **Push, then own CI to green.** Rebase, push, then `gh pr checks --watch` on every pull
   request the push touched (a restack touches every layer above the change). Where a repo's checks run locally, the
   check named in its `AGENTS.md` stands in for this, and the Actions tab is ignored. A red check is
   yours to fix before anything else is reported done. The author never has to notice it.

   The one local run that pays for itself before a push is the repo's own lint on the files the
   branch changed, with CI's flags: a
   prettier or max-len warning is a wasted CI round and a red badge on a PR a reviewer may be
   opening. Run it from the repo root through the package script, since a run from a subdirectory
   can skip the repo config and pass files CI fails.
5. Open the PR with `gh`, as a draft unless told otherwise. Fill the repo template, and follow the PR rules in its `AGENTS.md`.
6. **Watch CI to green**, `gh pr checks --watch`, and fix what it reports. Before debugging a
   failure from the branch's own diff, check whether it fails on the base branch too. Some suites
   are red at main level and have nothing to do with the change.

## Stacks

A large feature goes out as a chain of small PRs, each based on the one below it. The repo's
convention names the branches and titles the PRs (for example `TICKET (N/M): what this
slice does`). The `gh stack` extension
(`gh extension install github/gh-stack`, docs at https://gh.io/stacks) does the cascading
rebases and pushes, and GitHub then shows the PRs as one stack with a linear-history check in
the merge box.

- **Read the branches above before you change a branch low in a stack.** A name with no caller on the branch in front of you is not unused. The pull requests stacked on it are where the callers usually sit, so a grep of one branch is what makes live code look dead.
  - `gh pr list --base <branch> --json number,headRefName` names them, then `git grep -w <name> origin/<their head>` for anything you mean to delete or rename.
  - The push guard runs the same check and warns, then lets the push through. It fires falsely while the stack above still sits on an old base, so when you know why it fired, move on.
- `gh stack view --short` says whether the current branch is in a tracked stack. Adopt existing
  branches, bottom to top, with `gh stack init <branch1> <branch2> ...`; start a fresh one with
  `gh stack init <branch>` and grow it with `gh stack add <branch>`.
- Open the PRs with `gh pr create --base <branch below>` as in the sequence above, so each gets
  the template. `gh stack submit` skips its editor in a non-interactive terminal and creates PRs
  with generated titles and no body, so leave it alone. Once the PRs exist, run `gh stack link`
  with the branch names bottom to top, which joins them into one stack on GitHub.
- A fix to a lower layer belongs on that branch, then `gh stack rebase --upstack` and
  `gh stack push`. The push is `--force-with-lease` per branch, so it fails on a branch someone
  else moved rather than overwriting it.
- After the trunk moves, `gh stack rebase` then `gh stack push`. Use `gh stack sync` only in an
  interactive terminal: on a divergence between the local and remote stack it asks which side
  wins, and from an agent that question aborts the run.
- A conflict mid-rebase stops with the files listed. Resolve, `git add`, then
  `gh stack rebase --continue`, or `gh stack rebase --abort` to put every branch back.
- When rebasing a stack, replay every layer first, resolving conflicts as you go, then run the tests once on the top branch and the type check on each layer's own head, since a file added higher up can hide a missing import below it. A failure names the files, which usually points at the layer; bisect down the stack only if it doesn't.
- Restructuring (drop, fold, reorder, rename) is `gh stack modify`, a TUI. Describe the change to
  the author and let him drive it.
- `gh stack merge` and the "Rebase stack" button on GitHub are the author's. The button rebases on
  the server and the commits come back unsigned.
- **"Merge the stack" means every PR in it ends up Merged.** `gh stack merge` does that in one
  all-or-nothing operation. Run `gh stack view --short`, `gh stack link` with the branches bottom
  to top if the stack is not linked, then hand him `gh stack merge`.
  - Another route is fine to offer, with its effect on each PR spelled out before he picks it.
    Pointing the top PR at main and rebase-merging it puts every commit on main, but GitHub shows only
    that PR as Merged; the rest have to be closed unmerged, and Linear may not move their tickets.
- **Rebasing a stack whose branches are checked out in other worktrees:** `--update-refs` skips
  a branch another worktree holds. Rebase in a scratch worktree instead:
  1. `git branch -f restack/<b> origin/<b>` for every layer, then rebase the top one onto the
     new base with `--update-refs`.
  2. `git range-diff` each layer's old commits against its new ones, and expect every line to
     read `=`.
  3. Push with a lease per branch, `--force-with-lease=refs/heads/<b>:<old sha>` and
     `restack/<b>:refs/heads/<b>`, then delete the scratch branches and worktree.

  `--update-refs` moves every local branch that points into the rebased range, a backup branch
  included, so a "did anything change" diff against it compares the new top with itself. Diff
  against `origin/<branch>`, or keep the backup as a tag.
- **Fold and fix only inside the PR's own range.** A `--fixup` targets a commit in `<branch below>..HEAD`, never one from a lower branch, which belongs to another PR and often to a colleague. Read the base from `gh pr view --json baseRefName`. When a guard still names a commit outside the range, override it and say why.
- **Never write to a colleague's branch.** When the stack sits on a colleague's branch, every change, fixes to their files included, goes as its own commit on the author's PR. Never push to, amend or open a PR against their branch, and say which of their files a commit touches so he can tell them.
- **One ticket's PRs in one repo stack from the start:** each based on the one below, titled `TICKET (N/M): ...`, then `gh stack link`. A paired PR in another repo stays separate.
- **Where one ticket's PRs build on another ticket's PRs, ask the author how to set them up before linking or retitling anything.** The setup varies, so offer the options rather than picking one:
  - One stack across every ticket's PRs.
  - The bottom ticket's PRs as a stack, with the rest chained by base and left unlinked.
  - How to number them: per ticket (`ABC-1121 (1/3)`, then `ABC-1123 (1/2)`) or across the whole chain.

  A GitHub stack has to start from main: `gh stack link` moves the bottom PR's base to main, so a second stack cannot sit on another stack's top PR. When a stack's top PR merges and its branch is deleted, GitHub moves the next PR's base to main by itself.
- **A PR based on another ticket's stack only to reuse its preview environment is not a layer of it.** Leave the existing titles alone and title the new PR `KEY: summary` with no (N/M).
- **Read the PRs below before building on a stack:** descriptions, commit bodies and review threads. Copy their interim decisions even where the design shows something newer, and say in the description why the lower PR's choice wins.

## Finish the push

A push is not done when the commit reaches the remote. Every time you push a branch with an open PR, before
you report back:

- Re-read the PR description and update anything the new commits made wrong or incomplete: the
  review-app links, what the branch does, the fixes it carries, the test plan. A description of an
  earlier version of the branch is worse than none, because reviewers and QA trust it.
- Check whether any branch is stacked on the one you pushed. In a tracked stack that is
  `gh stack rebase --upstack` then `gh stack push`; otherwise find them with
  `git log --oneline <yours>..<other>`, rebase each onto the new tip and force-push it with
  `--force-with-lease`. Stacked branches are where preview environments usually build from, so a fix
  that never reaches them never reaches QA. Update those PRs' descriptions too.
- Refresh the preview environment linked in the PR's test steps when it builds from a branch you pushed,
  the top of the stack included. A push does not always update one, so check that it serves the new commit.

Report which descriptions you updated, which branches you rebased, and which preview environments you
refreshed.

Never pad a real finding with a speculative
"would be good to also add X": the author says "address all the comments" and the speculation gets
built. One finding per comment, and nothing you would not defend as required.

The author edits PR descriptions and ticket
bodies himself, usually to shorten them. Read the live version with `gh pr view --json body` first,
change only the part you mean to change, and never post a body you composed earlier: it restores
every sentence he removed, and a deletion of his is a decision.

## Never merge

Never run `gh pr merge` from the session. The repo's own rules say when a merge is allowed, and
when he asks for one, hand him the exact command.

## Reading a review thread

Anything you tell the author about what a reviewer wants comes from the whole thread, never
from one comment. A reply read without the comment it answers can mean the opposite: "the date
bound is sufficient" sounds like support for a bound when it is turning down a different one.

- Fetch the thread, not an author's comments: the parent (`in_reply_to_id`) and every reply. A
  `select(.user.login == ...)` filter drops the parent, and the `bash-command-guard` mod warns on it.
- **Anything involving CodeRabbit is validated before it reaches the author.** That covers its
  findings, a person's reply to one, and a claim built on either. Read the thread to see whether
  a person accepted or rejected it, then check the claim against the code at the PR head. A
  CodeRabbit comment is something to check, never evidence of what the team decided.
- Saying what a named person said or argued on a pull request needs the comment's link and its
  exact words as a quote. `attribution-evidence-guard.py` sends a reply back without them.

## Reviewing someone else's pull request

The process, the form of a comment and the walkthrough page live in the colleague-review skill, where the domain has one. This
section covers only the mechanics.

Findings go up as **pending review comments**, one per finding, anchored to the line. A pending
review is visible to nobody but the author until he submits it, so posting one is not an outward
post and does not need the hand-back a reply does.

- Post the whole set in one call, so the drafts arrive together:
  `gh api --method POST /repos/<owner>/<repo>/pulls/<n>/reviews --input payload.json`. The payload
  carries `commit_id` and a `comments` array of `path`, `line`, `side: "RIGHT"` and `body`.
  Leaving `event` out is what makes the review pending.
  - The emission guard waives the critic stamp for that call (and for adding a thread to a
    pending review with no submit), and keeps the stamp for anything public: a review with an
    `event`, a comment or reply, and a PATCH that rewrites a draft.
  - When he says he is about to submit, run the finalise step in the colleague-review skill.
- Never submit the review, and never write a review body. Submitting is his call, and the summary
  is his to write.

## Replying to reviewers on yours

- Hand every reply back as raw markdown for the author to paste, per the repo's `AGENTS.md`, never post
  comments, replies or messages in an external app on his behalf, and copy bound for GitHub
  goes back as one raw, fenced markdown block: never post text meant for him to send himself.
- One point per reply, and open with the question rather than the verdict.
- **Replying to a bot (CodeRabbit or similar): the technical answer only.** No thanks, no "good
  catch", no softeners. Warmth is for humans.
- **"Reply to the rabbit" is a request for your reply**, not for one in his voice.
- **A review of his own work meant to prove it wrong, where he has asked you to comment and
  then fix.** This is the one flow where the review comments and the replies are yours to post
  rather than hand back. It does not extend to a colleague's pull request, where he writes every
  comment himself and the colleague-review skill applies. Post one finding per line as a pending
  review, publish only when he says to, then reply on each thread. Two rules he has had to give
  twice, so get them right first time:
  - **The finding and the fix are two comments, never one.** The comment on the line says only
    what is wrong: the failing sequence, and nothing about a repair. The reply under it says what
    changed. A single comment carrying both comes across as one confusing block, because he opens the
    line comment expecting a reviewer's flag and the reply expecting the answer to it. Do not
    label the finding "Was", either: it is not contrasted with anything until the reply exists.
  - **The reply links the changed line range, not the commit.** A commit link renders with no preview and
    leaves him hunting through it; a blob link ending `#L<start>-L<end>` shows the code in the
    thread. Use the range from the fix commit's own hunks rather than the whole file, so the
    preview is the change and not a page of context, and give each file its own permalink on its
    own line where a fix spans two. Correct a reply that has gone stale by editing it, per the
    rule below.
- **Asked to address, sort, fix or handle a bot's findings, finish on the thread.** The
  hand-back rule above is for people; a bot thread gets its answer from the agent directly. For
  every open finding: fix it or decide against it, then reply on that thread with the outcome
  (fixed, with the commit, or why it stays as it is, with the evidence), and resolve the thread. A fix pushed with the thread left silent, or
  the outcome reported in chat instead of on the thread, leaves the job unfinished: the author has to
  go and write the replies himself, which is what he handed over.
- **A bot finding with no thread gets the finding quoted back.** CodeRabbit puts some findings
  in the body of a review, in its nitpicks section, where there is nothing to reply to and
  nothing to resolve. Those get a pull request comment instead, and a reader opening the page
  sees no question behind it, so the reply opens by quoting the finding it answers, as a
  blockquote, and names CodeRabbit as the source. Without that the page carries a
  comment arguing with nobody.
- **Correct a reply by editing it, never by posting another.** A later measurement that
  contradicts an earlier reply rewrites that reply, so the thread carries one current answer.
  Editing your own comment is `gh api --method PATCH /repos/<owner>/<repo>/issues/comments/<id>`
  for a pull request comment, and the `updatePullRequestReviewComment` GraphQL mutation for one
  on a thread. A trail of corrections makes the reader work out which one still stands.
- Copy the author sends as themselves goes through `/draft-in-my-voice`.
- **Director's comments, explainers on his own PR for a reviewer new to the area, post as regular comments:** a review with `event: "COMMENT"` and no body, never a pending review. The request to add them is the authorisation. Write them in his voice, and link code elsewhere with a full-SHA permalink on its own line.
- **"Make those changes" on comments he already posted is the go-ahead to edit them in place.** Run the critic pass, PATCH `/pulls/comments/<id>`, and report which changed. His posted comments can run past the review ceiling, and keeping his length is right, since shortening them rewrites his words.

## Working through a human reviewer's comments on his pull request

He asks for this as "let's address the feedback on <PR> together". He goes through the review one
comment at a time and approves or rejects each fix before the next one starts.

Open by listing the reviewer's open comments in a table: a link to each, the file, and what it
asks. Then, for each comment in turn:

1. Read the whole comment with `gh api .../pulls/comments/<id>`, plus any comment it says it
   supersedes. A listing truncates bodies, and a suggestion block is the change he is weighing.
2. Quote the comment verbatim in a blockquote, then explain the reviewer's point in plain words,
   with a before and after snippet where the point is about code.
3. Check the worktree matches the remote before the first edit. After a rebase elsewhere,
   compare with `git range-diff`, and move to the remote tip only when the commits are identical.
4. Where the comment changes how a screen looks, read that element in the ticket's Figma frame
   first. If the comment and Figma disagree, show him both and wait for his call before editing.
5. Make the change, run the specs it touches and the repo's linter, and check the stack above
   for callers of anything removed.
6. Open it in Zed, per the open-in-zed skill: the touched files at `HEAD` against the working tree.
   Name each snapshot pair after the comment (`pr-123-updated-data-before` and `-after`).
   Rebuilding a deleted pair at the same paths leaves Zed showing an empty diff.
7. Commit it as `git commit --fixup=<the commit that added the code>` and leave it unsquashed,
   so each comment stays one reviewable commit.
8. Stop and wait for his verdict. An approval moves to the next comment. A rejection drops that
   fixup commit, which is still the top one: `git reset --keep HEAD~1`.

Send one comment per message, always. The opening table is the only place two comments appear
together. Comments that point at each other or share a code change still go one at a time, with
the first saying its fix covers part of the next.

A comment that asks for nothing, such as praise or a note with no change requested, gets
quoted with "no change needed" and the pass moves on.

Around the loop:

- Hold the push for the whole pass, overriding "Push without asking".
- When he is done, autosquash the fixups, then push and restack.
- Where he asks whether his reply to the reviewer is right, test the claim with a probe script
  or a spec run before drafting it.

## API traps

- **Replying on a thread while a pending review is open.** Over REST the reply fails with 422
  "user_id can only have one pending review per pull request", and over GraphQL it is added to
  the pending review, hidden until he submits. A reply meant to be public now (a bot reply, or one
  he asked to go out) goes up as a pull request comment instead,
  `gh api --method POST /repos/<owner>/<repo>/issues/<n>/comments`, opening with a link to the
  comment it answers. Do it without asking: the pending review stays as it is.
- **Editing your own pending review drafts.** Comments in an unsubmitted review 404 on the REST
  PATCH and do not appear under `/pulls/<n>/comments`. Find them under
  `/reviews/<review-id>/comments`, then edit with the `updatePullRequestReviewComment` GraphQL
  mutation.
- **Adding a comment to a pending review you already created.** REST can only create the review,
  so a second POST to `/pulls/<n>/reviews` opens a second draft rather than appending. Get the
  review's node ID from the `reviews(states: PENDING)` GraphQL query, then add to it with
  `addPullRequestReviewThread`, passing `pullRequestReviewId`, `path`, `line` and `side: RIGHT`.
  Never delete the pending review to rebuild it, since he may already have edited a draft in it.
- **Replacing a draft by adding a new thread and deleting the old one.** He can submit the
  review between two commands, and the add then fails against the submitted review.
  - With `--jq`, the failed add prints nothing and still exits 0, so a chained delete removes a
    published comment. A deleted comment cannot be restored, only posted again.
  - Delete only when the review is still `PENDING` and the add returned a comment ID, both
    checked in the same command.
  - Once the review is submitted, PATCH `/pulls/comments/<id>` instead, which keeps the comment
    in place.
- **Permalink previews.** A blob link only expands into a code snippet when it carries the full
  40-character SHA, sits alone on its own line, and is outside any list. A short SHA or a branch
  name renders as a plain link with no snippet, so read the SHA from `git rev-parse <ref>` rather
  than from `git log --oneline`.

- **`gh` resolves the repo from the working directory,** and Bash keeps its directory between calls. A batch such as `cd repo-a && gh pr edit 1703` then `gh pr edit 406` sends the second edit to repo-a#406, an unrelated PR, and prints a plausible URL. Pass `--repo <owner>/<name>` on every `gh` call in a multi-repo batch. An overwritten PR body is recoverable through `gh api graphql` `pullRequest.userContentEdits`, which keeps the history.
- **zsh history modifiers mangle any `$var:` in a git argument:** `:a`, `:h`, `:t` and `:r` after a parameter expansion are applied as modifiers. `git show "$B:apps/..."` loses the path's first letter, and a push refspec `"restack/$b:refs/heads/$b"` becomes `restack/<b>efs/heads/<b>`, which matches nothing. Write every expansion before a colon as `${var}`.
- **A review's `commit_id` is not the commit that was approved.** After a force-push the REST reviews endpoint can report the PR's current head on an approval from weeks earlier. To see what changed since approval, read the approved head from the GraphQL timeline: the first `HeadRefForcePushedEvent` after the review's `submittedAt` carries it as `beforeCommit`, then `git range-diff` that head's commits against the PR's commits now.
