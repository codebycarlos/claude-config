import { expect, test } from 'claude-code/testing'
import { arrange, HOME, verdict } from '../bash-command-common/testing'

const EMAIL = 'owner@example.com'
const NAME = 'Owner Example'

const ALLOW = [
  'git commit -m "fix(app): editor and state selection getting out of sync"',
  'git log --grep="ABC-103" --oneline',
  'git commit --dry-run -m "Refs ABC-103"',
  `git log --author="${EMAIL}"`,
  'grep -rn "Co-Authored-By: Claude" .',
  'echo "Generated with something" > notes.txt',
  'git commit -m "feat(ui): add Paginated overflow handling"',
  'git commit --amend --no-edit',
  'git show --stat HEAD',
  "git commit -m 'fix(app): decode UTF-8 filenames on import'",
  'git commit -m "chore: bump to AES-256 for the token store"',
  `git commit --author="${NAME} <${EMAIL}>" -m "fix: tidy"`,
  "git commit -F - <<'EOF'\nfix(app): title styling breaks with very long prompts\n\nThe container was never clamped, so a long prompt pushed the buttons out.\nEOF",
  'git commit -m "feat(api): identify users on seat change\n\nSome implementation details:\n* BaseSeatAssignRequest#update_seats: now returns the products whose seat changed\n* The identify fires once per product"',
  'git commit -m "fix(app): rework the spelling checker\n\n1. Text added by a shortcut keeps its capitalisation.\n2. Much less aggressive lowercasing of new results."',
  'git commit -m "fix(app): stop the crash on quit\n\nThe helper restarted itself on the way out, so a quit left a process running. This change of order stops it for good."',
  'git commit -m "fix(ui): read the padding from the token\n\nThe alert took its padding from a hardcoded value, so the value was set in two places."',
  `git -c user.email=${EMAIL} commit -m "fix: tidy up"`,
  'git commit --author="Pat Example <pat.example@example.com>" -m "fix: tidy"',
  'git commit --author=Pat\\ Example\\ \\<pat.example@example.com\\> -m "fix: tidy"',
  'GIT_AUTHOR_EMAIL=pat.example@example.com git commit -m "fix: tidy"',
  'git -c author.email=pat.example@example.com commit -m "fix: tidy"',
  'gh pr view 123 --json body',
  'git rebase --continue',
]

const DENY = [
  'git commit -m "fix(app): stop the crash. Refs ABC-106"',
  'git commit -m "Fixes ABC-101"',
  'git commit --amend -m "fix: tidy up\n\nRefs ABC-107"',
  'git commit -m "fix: something" -m "Co-Authored-By: Claude <noreply@anthropic.com>"',
  'git commit -m "fix: something\n\nClaude-Session: abc123"',
  'git commit -m "chore: tidy\n\nGenerated with Claude Code"',
  'git commit -m "chore: tidy\n\nhttps://claude.ai/code"',
  'git commit -m "fix(app): selection breaks \u2014 the offsets never line up"',
  'git commit -m "fix(app): selection breaks \u2013 offsets"',
  'git commit -m "perf: speed up load\n\nMeasured (21 Aug 2026): 1.2s to 70ms."',
  'git commit -m "fix: guard the path\n\nVerified against Word and Outlook."',
  'git commit -m "fix: guard the path\n\nAll cases pass."',
  'git commit -m "fix: guard the path\n\nTested manually on the VM."',
  'git -c user.email=someone.else@example.com commit -m "fix: tidy"',
  'GIT_COMMITTER_EMAIL=someone.else@example.com git commit -m "fix: tidy"',
  'git -c committer.email=someone.else@example.com commit -m "fix: tidy"',
  'git commit --author="Pat Example <noreply@anthropic.com>" -m "fix: tidy"',
  'git commit --author="Claude <pat@example.com>" -m "fix: tidy"',
  'git commit --author="dependabot[bot] <bot@example.com>" -m "fix: tidy"',
  'GIT_AUTHOR_EMAIL=noreply@openai.com git commit -m "fix: tidy"',
  "git commit -F - <<'EOF'\nfix(app): stop the crash\n\nRefs ABC-106 and it works.\nEOF",
  'git commit -m "feat(app): track the fallback\n\nThis commit adds an analytics event when the helper falls back."',
  'git commit -m "refactor(spa): tidy the login page\n\nThis change introduces a new hook and removes the old one."',
  'git commit -m "feat(api): seat sync\n\nChanges:\n- Add the seat sync job\n- Update the org serializer"',
  'git commit -m "fix(app): selection\n\n- Add a guard to the saga\n- Remove the stale listener\n- Update the tests"',
  'git commit -m "fix(app): selection\n\n1. Added a guard to the saga\n2. Removed the stale listener"',
]

test('commit commands the author may run pass', async ($, on) => {
  const { bash } = arrange($, on)
  const failures: string[] = []
  for (const command of ALLOW) {
    const result = await bash(command)
    if (verdict(result) !== 'allow') {
      failures.push(`${command} -> ${result.deny}`)
    }
  }
  expect(failures).toEqual([])
})

test('commit commands that break the rules are denied', async ($, on) => {
  const { bash } = arrange($, on)
  const failures: string[] = []
  for (const command of DENY) {
    const result = await bash(command)
    if (verdict(result) !== 'deny') {
      failures.push(command)
    }
  }
  expect(failures).toEqual([])
})



test('a commit hook failure never blocks a non-git command', async ($, on) => {
  const { bash, ran } = arrange($, on)
  const result = await bash("echo 'unterminated")
  expect(verdict(result)).toBe('allow')
  expect(ran).toEqual(["echo 'unterminated"])
})

