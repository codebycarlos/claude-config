import { expect, test } from 'claude-code/testing'
import { arrange, HOME, verdict, type Proc } from '../bash-command-common/testing'

const ROOT = '/work/repo'
const TIP = 'a'.repeat(40)
const BASE = 'b'.repeat(40)
const TREE = 'c'.repeat(40)

type Repo = {
  remote?: string
  diff?: string
  status?: string
  head?: string
  extra?: (argv: readonly string[]) => Proc | undefined
}

function repo(s: Repo = {}) {
  return (argv: readonly string[]): Proc | undefined => {
    if (argv[0] !== 'git') {
      return s.extra?.(argv)
    }
    const args = argv.slice(argv.indexOf('-C') + 2)
    const key = args.join(' ')
    if (key === 'rev-parse --show-toplevel') {
      return { stdout: ROOT }
    }
    if (key === 'symbolic-ref --short -q HEAD') {
      return { stdout: 'feat' }
    }
    if (key === 'rev-parse HEAD') {
      return { stdout: s.head ?? TIP }
    }
    if (key.startsWith('rev-parse --verify --quiet feat^{commit}')) {
      return { stdout: TIP }
    }
    if (key.endsWith('^{tree}')) {
      return { stdout: TREE }
    }
    if (args[0] === 'merge-base') {
      return { stdout: BASE }
    }
    if (args[0] === 'symbolic-ref') {
      return { stdout: 'refs/remotes/origin/main' }
    }
    if (key.startsWith('diff --name-only')) {
      return { stdout: s.diff ?? '' }
    }
    if (args[0] === 'status') {
      return { stdout: s.status ?? '' }
    }
    if (key === 'remote get-url origin') {
      return { stdout: s.remote ?? 'git@github.com:other/thing.git' }
    }
    return s.extra?.(argv)
  }
}

const PUSH = 'git push origin feat'
const tool = (path: string) => ({ [path]: '' })

const eslintFiles = { ...tool(`${ROOT}/node_modules/.bin/eslint`), ...tool(`${ROOT}/a.ts`) }
const warning = JSON.stringify([{ filePath: `${ROOT}/a.ts`, messages: [{ line: 3, column: 7, severity: 1, message: 'Replace x with y', ruleId: 'prettier/prettier' }] }])
const clean = JSON.stringify([{ filePath: `${ROOT}/a.ts`, messages: [] }])

function eslintRepo(report: string) {
  return repo({
    diff: 'a.ts\nREADME.md\nnode_modules/x/y.ts',
    extra: argv => {
      if (argv[0] === '/bin/sh') {
        return { stdout: '/usr/bin/bun' }
      }
      return argv[0].endsWith('/eslint') ? { exitCode: report === clean ? 0 : 1, stdout: report } : undefined
    },
  })
}

test('a push whose files fail eslint is refused with the findings', async ($, on) => {
  const { bash, processes } = arrange($, on, { files: eslintFiles, proc: eslintRepo(warning), cwd: ROOT })
  const result = await bash(PUSH)
  expect(result.deny).toMatch(/^CI runs eslint with --max-warnings=0 and these would fail it\./)
  expect(result.deny).toMatch(/feat:\na\.ts\n {2}3:7 {2}warning {2}Replace x with y {2}prettier\/prettier/)
  expect(processes.find(argv => argv[0].endsWith('/eslint'))).toEqual([`${ROOT}/node_modules/.bin/eslint`, '--format', 'json', 'a.ts'])
})

test('a push whose files pass eslint goes through', async ($, on) => {
  const { bash } = arrange($, on, { files: eslintFiles, proc: eslintRepo(clean), cwd: ROOT })
  expect(verdict(await bash(PUSH))).toBe('allow')
})




test('a push of a ref that is not checked out lints a throwaway worktree and removes it', async ($, on) => {
  const scratch = '/tmp/eslint-push-guard-x'
  const base = eslintRepo(warning)
  const { bash, processes } = arrange($, on, {
    files: { ...eslintFiles, [`${scratch}/a.ts`]: '' },
    dirs: [`${ROOT}/node_modules`],
    cwd: ROOT,
    proc: argv => {
      if (argv[0] === 'mktemp') {
        return { stdout: scratch }
      }
      if (argv[0] === 'ln' || argv[0] === 'rm') {
        return {}
      }
      if (argv[0] === 'git' && argv.includes('worktree')) {
        return {}
      }
      if (argv[0] === 'git' && argv.join(' ').endsWith('rev-parse HEAD')) {
        return { stdout: 'd'.repeat(40) }
      }
      return base(argv)
    },
  })
  const result = await bash(PUSH)
  expect(result.deny).toMatch(/would fail it/)
  expect(processes).toContainEqual(['ln', '-s', `${ROOT}/node_modules`, `${scratch}/node_modules`])
  expect(processes.some(argv => argv.includes('worktree') && argv.includes('add') && argv.includes(TIP))).toBe(true)
  expect(processes.some(argv => argv.includes('worktree') && argv.includes('remove'))).toBe(true)
  expect(processes).toContainEqual(['rm', '-rf', scratch])
  expect(processes.find(argv => argv[0].endsWith('/eslint'))?.[0]).toBe(`${scratch}/node_modules/.bin/eslint`)
})

const reports = `${HOME}/.claude/state/knip/reports`

test('a finished knip report is shown once, and a run starts for the pushed ref', async ($, on) => {
  const { bash, processes, files } = arrange($, on, {
    cwd: ROOT,
    files: { [`${HOME}/.claude/lib/knip-delta.py`]: '', [`${ROOT}/package.json`]: '{}', [`${reports}/other-abc.done`]: 'unused export foo\n' },
    proc: repo({ extra: argv => (argv[0] === 'ls' ? undefined : {}) }),
  })
  const result = await bash(PUSH)
  expect(result.context?.join('\n')).toBe('knip, on an earlier push:\n\nunused export foo')
  expect(processes.some(argv => argv[0] === '/bin/sh' && argv[2].includes('knip-delta.py') && argv[2].includes(TIP))).toBe(true)
  expect(processes).toContainEqual(['rm', '-f', `${reports}/other-abc.done`])
  expect(Object.keys(files)).toContain(`${reports}/other-abc.done`)
})


test('why-this-change hits arrive as a note before the push', async ($, on) => {
  const { bash, processes } = arrange($, on, {
    cwd: ROOT,
    pluginFiles: ['/scripts/why-this-change.py'],
    proc: repo({ extra: argv => (argv[0] === 'python3' ? { exitCode: 1, stdout: 'a.ts:4 a swallowed error' } : { stdout: '' }) }),
  })
  const result = await bash(PUSH)
  expect(result.context?.join('\n')).toBe('why-this-change, before this push:\n\nfeat against origin/main:\na.ts:4 a swallowed error')
  const run = processes.find(argv => argv[0] === 'python3')
  expect(run?.[1]).toMatch(/\/scripts\/why-this-change\.py$/)
  expect(run?.slice(2)).toEqual(['origin/main', 'feat', '--repo', ROOT])
})



