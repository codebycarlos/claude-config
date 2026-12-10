import { expect, test } from 'claude-code/testing'
import { arrange, type Host, type Proc } from '../bash-command-common/testing'

const MAIN = '/work/repo'
const WT = '/work/repo-worktrees/feat'
const LISTING = `worktree ${MAIN}\nHEAD aaa\nbranch refs/heads/main\n\nworktree ${WT}\nHEAD bbb\nbranch refs/heads/feat\n`

type S = { state?: string; status?: string; lsof?: Proc; listing?: string }

const world = (s: S = {}): Host => ({
  env: { CLAUDE_ALLOW_MERGE: '1' },
  dirs: [MAIN, WT],
  proc: (argv, cwd) => {
    const key = argv.join(' ')
    if (key.startsWith('gh pr view')) return { stdout: JSON.stringify({ state: s.state ?? 'MERGED', headRefName: 'feat' }) }
    if (key.includes('--git-common-dir')) return { stdout: `${MAIN}/.git\n` }
    if (key.includes('worktree list')) return { stdout: s.listing ?? LISTING }
    if (argv[0] === 'git' && argv[1] === 'status') return { stdout: s.status ?? '' }
    if (argv[0] === 'lsof') return s.lsof ?? { stdout: `p1\nn${MAIN}\np2\nn/elsewhere\n` }
    if (key.startsWith('git worktree remove')) return { stdout: '' }
    return undefined
  },
})
const removed = (processes: string[][]) => processes.some(argv => argv[0] === 'git' && argv[1] === 'worktree' && argv[2] === 'remove')
const merge = 'gh pr merge 12 --squash'

test('a clean, idle worktree of a merged PR is removed and the branch kept', async ($, on) => {
  const host = arrange($, on, world())
  const r = await host.bash(merge)
  expect(removed(host.processes)).toBe(true)
  expect((r.context ?? []).join('')).toContain(`Removed worktree ${WT}; branch feat kept.`)
})

test('uncommitted changes keep the worktree', async ($, on) => {
  const host = arrange($, on, world({ status: ' M a.ts\n' }))
  const r = await host.bash(merge)
  expect(removed(host.processes)).toBe(false)
  expect((r.context ?? []).join('')).toContain('kept: it has uncommitted changes')
})

test('a process with its working directory inside keeps the worktree', async ($, on) => {
  const host = arrange($, on, world({ lsof: { stdout: `p9\nn${WT}/packages/app\n` } }))
  const r = await host.bash(merge)
  expect(removed(host.processes)).toBe(false)
  expect((r.context ?? []).join('')).toContain('a process has its working directory there')
})

test('a prefix sibling of the worktree path does not count as inside it', async ($, on) => {
  const host = arrange($, on, world({ lsof: { stdout: `p9\nn${WT}-other\n` } }))
  await host.bash(merge)
  expect(removed(host.processes)).toBe(true)
})

test('lsof failing keeps the worktree', async ($, on) => {
  const host = arrange($, on, world({ lsof: { exitCode: 1 } }))
  await host.bash(merge)
  expect(removed(host.processes)).toBe(false)
})

test('an unmerged PR, the main checkout and a branch with no worktree are left alone', async ($, on) => {
  const open = arrange($, on, world({ state: 'OPEN' }))
  await open.bash(merge)
  expect(removed(open.processes)).toBe(false)
})

test('the main checkout is never removed', async ($, on) => {
  const host = arrange($, on, world({ listing: `worktree ${MAIN}\nHEAD aaa\nbranch refs/heads/feat\n` }))
  await host.bash(merge)
  expect(removed(host.processes)).toBe(false)
})
