import { expect, test } from 'claude-code/testing'
import { arrange, type Proc } from '../bash-command-common/testing'

const SKIP = { CLAUDE_SKIP_ESLINT_PUSH_GUARD: '1', CLAUDE_SKIP_KNIP_DELTA: '1', CLAUDE_SKIP_WHY_THIS_CHANGE: '1' }

const pr = (body: string, commits: string[], state = 'OPEN') =>
  JSON.stringify({ number: 7, url: 'https://github.com/o/r/pull/7', state, title: 'Fix the thing', body, commits: commits.map(messageHeadline => ({ messageHeadline })) })

const gh = (out: string | undefined) => (argv: readonly string[]): Proc | undefined => (argv[0] === 'gh' && argv[2] === 'view' ? (out ? { stdout: out } : { exitCode: 1 }) : undefined)

test('a push to a PR whose list misses a commit names the fault', async ($, on) => {
  const host = arrange($, on, { env: SKIP, proc: gh(pr('1. `fix: one` - a', ['fix: one', 'fix: two'])) })
  const r = await host.bash('git push origin feat')
  expect(r.deny).toBeUndefined()
  const text = (r.context ?? []).join('\n')
  expect(text).toContain('Pushed to #7: Fix the thing.')
  expect(text).toContain('no list entry names the commit "fix: two"')
})

test('a list that matches still gets the re-read reminder for a single PR', async ($, on) => {
  arrange($, on, { env: SKIP, proc: gh(pr('1. `fix: one` - a\n2. `two` - b', ['fix: one', 'fix: two'])) })
  const r = await $.tool.call({ tool: 'Bash', command: 'git push origin feat' })
  const text = (r.context ?? []).join('\n')
  expect(text).toContain('Pushed to #7')
  expect(text).not.toContain('  ')
})

test('a dry run and a command with no push stay silent and ask nothing of gh', async ($, on) => {
  const host = arrange($, on, { env: SKIP, proc: gh(pr('', ['a'])) })
  expect((await host.bash('git push --dry-run origin feat')).context ?? []).toEqual([])
  expect((await host.bash('git status')).context ?? []).toEqual([])
  expect(host.processes.filter(argv => argv[0] === 'gh')).toEqual([])
})

test('no open PR, or a merged one, stays silent', async ($, on) => {
  const host = arrange($, on, { env: SKIP, proc: gh(pr('', ['a'], 'MERGED')) })
  expect((await host.bash('git push origin feat')).context ?? []).toEqual([])
})
