# What this setup is for

Every change in this repo serves one of the aims below. A proposed change names the aim it serves
and the aim it could work against.

- **Claude writes like a colleague, and the reader sees only the final version.** A Stop hook
  measures length against a budget per surface, and slopcheck greps the phrasing before the text
  goes out ("can we not do slopcheck BEFORE you send it to me and fix there so i only see the
  final?").
- **Guidance lives in files, enforcement lives in hooks.** A rule that keeps being broken and that
  a script can check moves into a hook (`441fa3d: my Claude Code setup, with the rules that are
  enforced rather than asked`).
- **Every rule has one home.** `CLAUDE.md` is an index with no rules of its own, `plugins/check-writing-rules/WRITING.md`
  holds what binds chat, the `document-style` skill holds document-length rules, the voice file
  holds the author's registers, and slopcheck holds any phrasing a regex can catch.
- **Context goes where the work needs it.** Everything imported with `@` loads on every request,
  so the always-on file carries only the rules that get broken, and the long tail lives in skills
  that uses one description line until used.
- **Tokens and money go where the work needs them.** A subagent names its model, the default tier
  is Sonnet at low effort, with Haiku for read-and-report work ("my token consumption right now is crazy"), and an agent gets 40 tool
  calls.
- **Nothing reaches another person before the author reads it.** A ticket comment, Slack message,
  pull request comment or email is posted only when asked for in those words, and the hook layer
  holds the posting tools for approval.
- **The author's voice stays his.** Copy sent under his name counts as him, and commits carry his name
  with no agent attribution.
- **A claim carries its evidence.** Every fact comes with the link, the quote, the measurement or
  the file behind it, and a subagent's diff and tool record get read before its summary is
  relayed.
- **The repo is the record, and it matches what runs.** A session-start guard names every file
  whose repo and deployed copies disagree ("in my claude-setup i dont allow you to leave
  uncommited work").
- **Anything a user of a tool needs ships with that tool, not in this personal setup.** A commit hook
  refuses added text carrying a listed product term, and the list lives in the private half.
- **Anyone can copy it, and the public half names no work.** The public repo carries no employer,
  product, colleague or real ticket key, and every example uses a placeholder.
- **A miss becomes prevention.** When work misses the mark, the session works out why and moves
  the lesson into an instruction file, a skill, a hook, or slopcheck.
- **Long work runs unattended.** A running agent keeps going with the lid shut, the Mac sleeps
  again once the turn ends, and a cap stops a forgotten session heating a bag.

## Proposing a change

Name the aim the change serves, quote the evidence behind it, and name the aim it could work
against: usually a new always-on rule against context spend, a new guard against the quiet-guard
rule, or a rule restated in a second file against one home per rule. Where a change serves no aim
here, add the aim first or leave the change out.
