---
name: open-in-zed
description: >-
  How to put something in front of the user in Zed, the editor they read code in:
  a diff, a comparison of two versions, a file, a draft. Use whenever you are
  about to open anything in Zed, and whenever the user asks to see, open, review
  or look at something ("open the diff", "show me that in Zed", "let me review
  your changes"). It carries the one command that keeps being missed, `zed
  --diff`, and the `open-zed-diff` tool that builds the trees a git range needs before it goes through it.
metadata:
  version: "2.2.2"
---

# Showing the user something in Zed

## Never open a diff as a file

`zed <something>.diff` opens plain text with no highlighting, no side by side and
no per-file navigation. The trap is assuming `zed <path>` is the whole command
surface. It is not.

`zed --diff OLD NEW` gives the real view: language-aware highlighting, two panes,
one entry per file. The flag repeats, and **two directories give a single
multi-diff of everything that differs inside them**.

Run `zed --help` before reaching for a workaround. One command beats guessing at
the surface.

## Zed accepts paths, git accepts revisions

`--diff` compares paths on disk. It knows nothing about commits, branches or
ranges, so a comparison of two revisions needs two trees built first: one holding
the changed files as they were, one holding them as they are. `open-zed-diff` builds both.

Call the `open-zed-diff` tool (`mcp__dev-tools__open-zed-diff`) with `from` and `to` (HEAD when left out) and an optional `name` for the snapshot pair. It builds the two trees under the session scratchpad, deletes a previous pair of the same name first, skips a file missing on one side, and opens the pair as described in "One window per session, run from the snapshot folder". It leaves binaries and lockfiles out and lists them in its answer.

Snapshot text files only. One binary file in either tree (a `.tiff` installer
background did it) makes the directory diff open an empty window with no tab and
no error, so it looks as if Zed ignored the command. Images, fonts and other
binaries cannot be read in a text diff anyway, so list them in your reply
instead. Lockfiles are skipped too: a 560 KB `bun.lock` buried the comparison
under one file nobody reads.

Check it rendered before you tell him it is open. Bring Zed forward, capture a
screenshot and read it, and look for a tab titled `Diff (N files)`:

```sh
osascript -e 'tell application "Zed" to activate'; sleep 2
screencapture -x ~/Downloads/zed-check/diff.png
```

Do not bisect a broken diff by opening test windows: each one opens in front of
him. Work it out from the file list, and say before any test window opens.

Pick the revisions to match the question. What the branch does is the merge base
against the tip; what you changed on top of what the user already pushed is the
remote branch against the tip.

## One window per session, run from the snapshot folder

Zed opens the folder the command runs from as the window's project, and starts
its language servers over that whole tree. Run from a repo, every diff window
indexes the repo, and a handful of them pushed Zed past 50 GB. So:

- Run `zed` from the folder holding the snapshot pairs (`cd <scratchpad>/zed-diff`),
  never from a repo, and give the pairs as relative paths.
- Put `{ "enable_language_server": false }` in `.zed/settings.json` in that
  folder. Zed reads project settings from the project root only, so the file
  works there and does nothing inside a `before` or `after` folder.
- Open your first diff with `-n`, which gives your own window. Open every later
  diff with `-e`, straight after, and each opens as another `Diff (N files)` tab
  in that window. `-e` opens in whichever Zed window was used last. Before you
  have a window of your own, that is one of his, or one another agent opened for
  him, and `-e` replaces what it shows.
- Put every `--diff` flag before any path. A path written first makes Zed read
  `--diff` and the pairs as folders to open.

Zed restores its last session when it starts, windows and tabs included. A
restored window built from a repo starts that repo's language servers again,
so count the windows (`zed --debug-state`) after a restart.

After opening, count the language servers Zed started: `grep -c "starting
language server" ~/Library/Logs/Zed/Zed.log` should rise by about one.

`-w` blocks until the file is closed, which is the one to use when the user is
meant to edit something before you carry on. Their zsh config already sets
`EDITOR` and `VISUAL` that way.

Zed reads stdin, so `git diff | zed -` works. It still arrives as plain text, so it
is for a log or a scratch dump, never for a diff you want read.

## Closing what you opened

A window you opened is yours to close. Press its own close button, which names
the window you mean:

```sh
osascript -e 'tell application "System Events" to tell process "Zed" \
  to click (button 1 of window 1 whose subrole is "AXCloseButton")'
```

`keystroke` and `key code` have no target. They arrive at whatever application
is frontmost when they fire, so a loop that runs past the last matching window
keeps typing into someone else's app: a repeat block sending `cmd+shift+W` at
Zed left Slack with nine windows open. Reach for synthetic input only where no
element, menu item or script does the job, send one press rather than a loop,
and expect the `bash-command-guard` mod to put it to him first.

Work out whose window it is before you touch it. Zed puts a `--diff` into
whatever workspace it feels like, including one of his, so the window title is
not enough. Read the window's `AXDocument` and act only on a path you wrote:

```sh
osascript -e 'tell application "System Events" to tell process "Zed" \
  to get value of attribute "AXDocument" of window 1'
```

Then count the windows before you open anything and again when you are done. The
count is the check that you left the screen as you found it, and it is the one
that catches an empty window nobody can see is empty.

## One tab per pull request, and no stale tabs

Showing several pull requests means one diff tab each, with its own pair of
snapshot directories named for it: `pr-123-pushed` against `pr-123-local`, so
the tab title says which pull request it holds. He asked for this directly, and
he prefers it to a single multi-diff with the branches folded into one tree under
`layer-N` prefixes, which he has to unpick before he can read any one of them.
Four tabs he can move between beat one tree he has to navigate.

The tabs to avoid are the ones holding the same files at different times. A
session that opens a fresh comparison after every edit leaves a row of tabs nobody
can tell apart, so before you compare files you have already compared, close the
old one. Check the tab is yours first, with the `AXDocument` read under "Closing
what you opened", then click its close button. Deleting a snapshot directory
closes its comparison as well, which needs less work than clearing one you built by hand.

Rewriting the snapshot files under an open comparison does not recompute it, and
deleting the directories closes the window from under it. So the order is fixed:
close the diff tab, rebuild the trees, open it again. Rebuilding first loses you
the window and the user notices before you do.

## After you open it

Say what you opened and what each tab holds, since the window may not be in
front. Where you built snapshots, say which revisions they came from, or the two
panes are unlabelled.

## Settings

Chezmoi owns the Zed configuration, `keymap.json` and the settings file under
`dot_config/zed`. Change it there rather than in the live copy, and follow the
chezmoi flow the dotfiles repo uses.