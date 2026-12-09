import { expect, test } from 'claude-code/testing'
import { arrange, verdict } from '../bash-command-common/testing'

const OVERRIDE = 'CLAUDE_ALLOW_REPO_GIT_IDENTITY'
const STAR = '*'

async function table(on: unknown, $: unknown, cases: string[], want: 'allow' | 'deny') {
  const { bash } = arrange($, on)
  const failures: string[] = []
  for (const command of cases) {
    const result = await bash(command)
    if (verdict(result) !== want) {
      failures.push(`${command} -> ${result.deny ?? 'allowed'}`)
    }
  }
  return failures
}

const BRANCH_ALLOW = [
  'git checkout -b abc-101-scroll-anchor',
  'git switch -c abc-102-list-selection',
  'git branch abc-103-retry-timeouts',
  'git checkout main',
  'git switch release/2026-08',
  'git branch --list',
  'git branch -d abc-103-old-thing',
  'git branch --show-current',
  'git checkout -- src/index.ts',
  'git worktree add ../repo-worktree-scroll-fixes abc-104-cache-warmup',
  'git worktree add ../wt-x -b abc-104-cache-warmup-anchor',
  'grep -rn "claude/" AGENTS.md',
  'git branch -a --contains HEAD',
  'git checkout -b release-2026-08-hotfix-notes',
  'git checkout -b release/app-desktop/3.8.0',
  'git worktree add ../wt -b release/editor-desktop/3.4.1',
]

const BRANCH_DENY = [
  'git checkout -b abc-105/dashboard-port',
  'git switch -c claude/abc-101-scroll',
  'git checkout -b claude-hooks-guard',
  'git branch abc-103',
  'git checkout -b abc-101',
  'git switch -c gifted-goldwasser-acca5f',
  'git checkout -b session-fierce-stork-77fa',
  'git branch ABC-101-scroll-anchor',
  'git switch -c ABC-102-list',
  'git worktree add ../wt -b abc-104/cache-warmup',
  'git worktree add ../wt -b claude/scratch',
  'git checkout -b agent-abc-101-scroll',
  'git branch codex/experiment',
  'git checkout -b abc-102',
  'git checkout -b release/app-desktop/next',
  'git checkout -b release/App-Desktop/3.8.0',
  'git checkout -b release/app-desktop/3.8.0/notes',
  'git branch -f abc-101-scroll-anchor',
  'git branch -f abc-101-scroll-anchor ""',
]

test('branch names that follow the rule pass', async ($, on) => {
  expect(await table(on, $, BRANCH_ALLOW, 'allow')).toEqual([])
})

test('branch names that break the rule are denied', async ($, on) => {
  expect(await table(on, $, BRANCH_DENY, 'deny')).toEqual([])
})


const IDENTITY: [string, 'allow' | 'deny'][] = [
  ['cd /tmp/wt && git config user.email a@b && git config user.name x', 'deny'],
  [`${OVERRIDE}=1 git config user.email a@b`, 'allow'],
]

for (const [command, want] of IDENTITY) {
  test(`identity write ${want}: ${command}`, async ($, on) => {
    const { bash } = arrange($, on)
    expect(verdict(await bash(command))).toBe(want)
  })
}




for (const command of [
  `cat > n.md <<'EOF'\ndocs\nEOF\ngrep -rn foo --include=${STAR}.ts .`,
]) {
  test(`an uncertain glob rewrite is denied with the fix: ${command.slice(0, 30)}`, async ($, on) => {
    const { bash, ran } = arrange($, on)
    const result = await bash(command)
    expect(result.deny).toMatch(/Quote it/)
    expect(ran).toEqual([])
  })
}



const STATUS: [string, 'allow' | 'deny'][] = [
  ['bun run eslint a.tsx --max-warnings=0 2>&1 | tail -4; echo "eslint exit: $?"', 'deny'],
  ['bun run eslint a.tsx > out.txt 2>&1; echo "exit=$?"', 'allow'],
]

for (const [command, want] of STATUS) {
  test(`check status ${want}: ${command}`, async ($, on) => {
    const { bash } = arrange($, on)
    expect(verdict(await bash(command))).toBe(want)
  })
}


const TEST_RUN: [string, string, Record<string, unknown>, 'allow' | 'deny'][] = [
  ['a seven-minute foreground run', 'cd repo && NODE_ENV=test bun jest ./test/', { timeout: 420000 }, 'deny'],
  ['a mention is not a run', 'grep -rn jest package.json', { timeout: 300000 }, 'allow'],
]

for (const [name, command, extra, want] of TEST_RUN) {
  test(`test run ${want}: ${name}`, async ($, on) => {
    const { bash } = arrange($, on)
    expect(verdict(await bash(command, extra))).toBe(want)
  })
}


test('keystroke input is refused when the author declines', async ($, on) => {
  const { bash, asked, ran } = arrange($, on, { answer: 'Refuse' })
  const result = await bash('osascript -e \'tell application "System Events" to keystroke "w"\'')
  expect(result.deny).toMatch(/Synthetic input \(keystroke\) goes to whatever app is frontmost\./)
  expect(asked).toHaveLength(1)
  expect(ran).toEqual([])
})

test('keystroke input runs when the author allows it', async ($, on) => {
  const { bash, ran } = arrange($, on, { answer: 'Allow' })
  const command = 'osascript -e \'tell application "System Events" to key code 13\''
  expect(verdict(await bash(command))).toBe('allow')
  expect(ran).toEqual([command])
})


test('a review fetch filtered to one author carries a warning and still runs', async ($, on) => {
  const { bash, ran } = arrange($, on)
  const command = "gh api repos/o/r/pulls/5/comments --jq '.[] | select(.user.login == \"x\")'"
  const result = await bash(command)
  expect(result.context?.join('\n')).toMatch(/fetch its whole thread/)
  expect(ran).toEqual([command])
})


test('a slopcheck run piped through head carries a warning and still runs', async ($, on) => {
  const { bash, ran } = arrange($, on)
  const command = 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/lib/slopcheck.py --for pr draft.md | head -3'
  const result = await bash(command)
  expect(result.context?.join('\n')).toMatch(/hide its hits/)
  expect(ran).toEqual([command])
})


const KILL_PS: Record<string, string> = { '555': '100', '556': '555', '777': '1', '100': '1' }

function psProc(argv: readonly string[]) {
  if (argv[0] === 'ps') {
    const pid = argv[argv.length - 1]
    const parent = KILL_PS[pid]
    return parent === undefined ? undefined : { stdout: argv[2] === 'ppid=' ? parent : pid }
  }
  if (argv[0] === 'pgrep') {
    return { stdout: argv.includes('mine') ? '556' : '777' }
  }
  return undefined
}

test('kill warns on a process this session did not start, and lets it through', async ($, on) => {
  const { bash } = arrange($, on, { proc: psProc })
  const result = await bash('kill 777')
  expect(result.deny).toBeUndefined()
  expect(result.context?.join(' ')).toMatch(/PID 777 was not started by this session/)
})



const ORPHAN_HOME = '/home/tester'

function orphanProc(table: Record<string, { ppid: string; command: string; cwd: string }>, git: string[] = []) {
  return (argv: readonly string[]) => {
    const pid = argv[argv.indexOf('-p') + 1]
    const row = table[pid]
    if (argv[0] === 'ps') {
      return row === undefined ? undefined : { stdout: argv[2] === 'ppid=' ? row.ppid : argv[2] === 'command=' ? row.command : pid }
    }
    if (argv[0] === 'lsof') {
      return row === undefined ? undefined : { stdout: `p${pid}\nn${row.cwd}\n` }
    }
    if (argv[0] === 'git' && git.some(root => argv[2].startsWith(root))) {
      return { stdout: argv[2] }
    }
    return undefined
  }
}

const ORPHANS = {
  '801': { ppid: '1', command: 'bun src/main.ts', cwd: `${ORPHAN_HOME}/Code/myrepo-worktrees/a` },
  '802': { ppid: '1', command: 'bun src/main.ts', cwd: '/Users/x/elsewhere' },
  '803': { ppid: '1', command: 'python3 pre-review-all.py', cwd: `${ORPHAN_HOME}/Code/myrepo-worktrees/a` },
  '808': { ppid: '1', command: 'claude --resume', cwd: `${ORPHAN_HOME}/Code/myrepo-worktrees/a` },
  '804': { ppid: '300', command: 'bun src/main.ts', cwd: `${ORPHAN_HOME}/Code/myrepo-worktrees/a` },
  '805': { ppid: '1', command: '/Applications/Example.app/Contents/MacOS/Example', cwd: '/Applications/Example.app' },
  '806': { ppid: '1', command: 'build/focus-watch /x/', cwd: '/private/tmp/claude-501/s/scratchpad' },
  '300': { ppid: '1', command: 'zsh', cwd: '/' },
}

test('an orphan helper in a worktree or scratchpad may be killed', async ($, on) => {
  const { bash } = arrange($, on, { proc: orphanProc(ORPHANS, [`${ORPHAN_HOME}/Code/`]) })
  for (const command of ['kill 801', 'kill 806']) {
    expect(verdict(await bash(command))).toBe('allow')
  }
})



test('an orphaned claude in a worktree is killed with a warning', async ($, on) => {
  const { bash } = arrange($, on, { proc: orphanProc(ORPHANS, [`${ORPHAN_HOME}/Code/`]) })
  const result = await bash('kill 808')
  expect(result.deny).toBeUndefined()
  expect(result.context?.join(' ')).toMatch(/never killed/)
})



