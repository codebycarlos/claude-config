import { expect, test } from 'claude-code/testing'
import { arrange, type Proc } from '../bash-command-common/testing'
import { WARNING } from './register'

const mainCheckout = (argv: readonly string[]): Proc | undefined => {
  const key = argv.slice(argv.indexOf('-C') + 2).join(' ')
  return key === 'rev-parse --git-dir' || key === 'rev-parse --git-common-dir' ? { stdout: '.git' } : undefined
}

const linkedWorktree = (argv: readonly string[]): Proc | undefined => {
  const key = argv.slice(argv.indexOf('-C') + 2).join(' ')
  if (key === 'rev-parse --git-dir') {
    return { stdout: '/work/repo/.git/worktrees/feature' }
  }
  return key === 'rev-parse --git-common-dir' ? { stdout: '/work/repo/.git' } : undefined
}

const warned = (result: { context?: readonly string[] }) => (result.context ?? []).includes(WARNING)

test('moving the main checkout off main is warned about', async ($, on) => {
  const { bash } = arrange($, on, { proc: mainCheckout })
  for (const command of [
    'git switch feature',
    'git switch -c new-branch',
    'git switch --detach HEAD~1',
    'git checkout feature',
    'git checkout -b new-branch',
    'git -C /work/other switch feature',
    'cd /work/other && git checkout feature',
  ]) {
    expect(warned(await bash(command))).toBe(true)
  }
})

test('moving the main checkout back to main is quiet', async ($, on) => {
  const { bash } = arrange($, on, { proc: mainCheckout })
  for (const command of ['git switch main', 'git checkout main', 'git -C /work/other switch master']) {
    expect(warned(await bash(command))).toBe(false)
  }
})

test('a file restore is not a switch', async ($, on) => {
  const { bash } = arrange($, on, { proc: mainCheckout, files: { '/work/repo/README.md': 'x' } })
  for (const command of ['git checkout -- README.md', 'git checkout HEAD -- README.md', 'git checkout README.md', 'git restore README.md', 'git checkout -p', 'git status']) {
    expect(warned(await bash(command))).toBe(false)
  }
})

test('a switch inside a linked worktree is quiet', async ($, on) => {
  const { bash } = arrange($, on, { proc: linkedWorktree })
  expect(warned(await bash('git switch feature'))).toBe(false)
  expect(warned(await bash('git checkout -b other'))).toBe(false)
})

test('the opt-out, set in the environment or inline, silences the warning', async ($, on) => {
  const withEnv = arrange($, on, { proc: mainCheckout, env: { CLAUDE_ALLOW_BRANCH_SWITCH: '1' } })
  expect(warned(await withEnv.bash('git switch feature'))).toBe(false)
})

test('the inline opt-out silences the warning', async ($, on) => {
  const { bash } = arrange($, on, { proc: mainCheckout })
  expect(warned(await bash('CLAUDE_ALLOW_BRANCH_SWITCH=1 git switch feature'))).toBe(false)
})

test('a path that is not a repository is quiet', async ($, on) => {
  const { bash } = arrange($, on, { proc: () => undefined })
  expect(warned(await bash('git switch feature'))).toBe(false)
})
