import { splitWords } from '../../bash-command-common/shell'
import type { Check, Ctx } from '../../bash-command-common/types'

const OPERATORS = new Set(['&&', '||', ';', '|', '&', '\n'])
const VALUE_OPTIONS = new Set(['-C', '-c', '--git-dir', '--work-tree', '--namespace', '--exec-path'])

function gitSubcommandAt(words: string[], index: number) {
  let cursor = index + 1
  while (cursor < words.length) {
    if (VALUE_OPTIONS.has(words[cursor])) {
      cursor += 2
    } else if (words[cursor].startsWith('-')) {
      cursor += 1
    } else {
      break
    }
  }
  return cursor
}

const isGit = (word: string) => word === 'git' || word.endsWith('/git')

export function pushInvocations(command: string) {
  const words = splitWords(command)
  if (!words) {
    return []
  }
  const found: string[][] = []
  words.forEach((word, index) => {
    if (!isGit(word)) {
      return
    }
    const cursor = gitSubcommandAt(words, index)
    if (cursor >= words.length || words[cursor] !== 'push') {
      return
    }
    const args: string[] = []
    for (const next of words.slice(cursor + 1)) {
      if (OPERATORS.has(next)) {
        break
      }
      args.push(next)
    }
    found.push(args)
  })
  return found
}

export function refsPushed(args: string[], current: string | null): [string, string][] {
  if (['--dry-run', '-n', '--delete', '-d'].some(flag => args.includes(flag))) {
    return []
  }
  const positional = args.filter(a => !a.startsWith('-'))
  const refspecs = positional.slice(1)
  if (refspecs.length === 0) {
    return current ? [[current, current]] : []
  }
  const pairs: [string, string][] = []
  for (const raw of refspecs) {
    const spec = raw.replace(/^\++/, '')
    const at = spec.indexOf(':')
    const local = at < 0 ? spec : spec.slice(0, at)
    if (!local) {
      continue
    }
    const remote = at < 0 ? '' : spec.slice(at + 1)
    pairs.push([local, remote ? remote.replace(/^refs\/heads\//, '') : local.split('/').pop() ?? local])
  }
  return pairs
}

async function baseFor(ctx: Ctx, root: string, remoteBranch: string, tip: string) {
  const remoteRef = `origin/${remoteBranch}`
  if (await ctx.git(root, 'rev-parse', '--verify', '--quiet', remoteRef)) {
    return ctx.git(root, 'merge-base', remoteRef, tip)
  }
  const head = (await ctx.git(root, 'symbolic-ref', '--quiet', 'refs/remotes/origin/HEAD')) ?? 'origin/main'
  return ctx.git(root, 'merge-base', head, tip)
}

const EXTENSIONS = new Set(['.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs', '.mts', '.cts'])
const SKIP_PARTS = ['/node_modules/', '/dist/', '/build/', '/coverage/']
const MAX_FILES = 400

const extension = (path: string) => {
  const name = path.split('/').pop() ?? ''
  const dot = name.lastIndexOf('.')
  return dot > 0 ? name.slice(dot) : ''
}

function lintable(files: string[]) {
  return [...new Set(files)]
    .sort()
    .filter(path => path && EXTENSIONS.has(extension(path)) && !SKIP_PARTS.some(part => `/${path}`.includes(part)) && !(path.split('/').pop() ?? '').startsWith('.eslintrc'))
    .slice(0, MAX_FILES)
}

async function notConfigured(ctx: Ctx, checkout: string, path: string) {
  const root = (await ctx.realpath(checkout)) ?? checkout
  let directory = ((await ctx.realpath(path)) ?? path).replace(/\/[^/]*$/, '')
  while (directory.startsWith(root)) {
    for (const name of ['.eslintrc.cjs', '.eslintrc.js', '.eslintrc.json', '.eslintrc.yml', '.eslintrc.yaml', '.eslintrc']) {
      if (await ctx.exists(`${directory}/${name}`)) {
        return false
      }
    }
    const pkg = await ctx.read(`${directory}/package.json`)
    if (pkg !== null) {
      try {
        if ('eslintConfig' in JSON.parse(pkg)) {
          return false
        }
      } catch {
        directory = directory.replace(/\/$/, '')
      }
    }
    if (directory === root) {
      break
    }
    directory = directory.replace(/\/[^/]*$/, '')
  }
  return true
}

type EslintMessage = { message?: string; severity?: number; line?: number; column?: number; ruleId?: string | null }

async function lint(ctx: Ctx, checkout: string, files: string[]): Promise<{ code: number; lines: string[] }> {
  const present: string[] = []
  for (const file of files) {
    if (await ctx.isFile(`${checkout}/${file}`)) {
      present.push(file)
    }
  }
  if (present.length === 0) {
    return { code: 0, lines: [] }
  }
  const run = await ctx.run([`${checkout}/node_modules/.bin/eslint`, '--format', 'json', ...present], { cwd: checkout, timeoutMs: 240000 })
  if (!run) {
    return { code: 2, lines: [] }
  }
  let report: { filePath: string; messages?: EslintMessage[] }[]
  try {
    report = JSON.parse(run.stdout)
  } catch {
    return { code: 2, lines: (run.stdout + run.stderr).split('\n') }
  }
  const real = (await ctx.realpath(checkout)) ?? checkout
  const lines: string[] = []
  let problems = 0
  for (const entry of report) {
    const messages = entry.messages ?? []
    if (messages.some(m => (m.message ?? '').includes('File ignored'))) {
      continue
    }
    if (messages.some(m => (m.message ?? '').startsWith('Parsing error')) && (await notConfigured(ctx, checkout, entry.filePath))) {
      continue
    }
    if (messages.length === 0) {
      continue
    }
    problems += messages.length
    const path = (await ctx.realpath(entry.filePath)) ?? entry.filePath
    lines.push(path.startsWith(real + '/') ? path.slice(real.length + 1) : path)
    for (const m of messages) {
      lines.push(`  ${m.line}:${m.column}  ${m.severity === 2 ? 'error' : 'warning'}  ${m.message}  ${m.ruleId ?? ''}`)
    }
  }
  return { code: problems ? 1 : 0, lines }
}

export const eslintPushGuard: Check = async ctx => {
  if (ctx.env.CLAUDE_SKIP_ESLINT_PUSH_GUARD === '1') {
    return undefined
  }
  const invocations = pushInvocations(ctx.command)
  if (invocations.length === 0) {
    return undefined
  }
  const root = await ctx.git(ctx.cwd, 'rev-parse', '--show-toplevel')
  if (!root || !(await ctx.isFile(`${root}/node_modules/.bin/eslint`))) {
    return undefined
  }
  const bun = await ctx.run(['/bin/sh', '-c', 'command -v bun'])
  if (!bun || bun.exitCode !== 0) {
    return undefined
  }
  const current = await ctx.git(root, 'symbolic-ref', '--short', '-q', 'HEAD')
  const headSha = await ctx.git(root, 'rev-parse', 'HEAD')
  const failures: string[] = []
  for (const args of invocations) {
    for (const [local, remoteBranch] of refsPushed(args, current)) {
      const tip = await ctx.git(root, 'rev-parse', '--verify', '--quiet', `${local}^{commit}`)
      if (!tip) {
        continue
      }
      const base = await baseFor(ctx, root, remoteBranch, tip)
      if (!base || base === tip) {
        continue
      }
      const files = lintable(((await ctx.git(root, 'diff', '--name-only', base, tip)) ?? '').split('\n'))
      if (files.length === 0) {
        continue
      }
      let result: { code: number; lines: string[] }
      if (tip === headSha && !(await ctx.git(root, 'status', '--porcelain', '--', ...files))) {
        result = await lint(ctx, root, files)
      } else {
        const made = await ctx.run(['mktemp', '-d', '-t', 'eslint-push-guard'])
        const scratch = made?.stdout.trim()
        if (!scratch) {
          continue
        }
        try {
          await ctx.git(root, 'worktree', 'add', '--detach', '-q', scratch, tip)
          if (await ctx.isDir(`${root}/node_modules`)) {
            await ctx.run(['ln', '-s', `${root}/node_modules`, `${scratch}/node_modules`])
          }
          result = await lint(ctx, scratch, files)
        } finally {
          await ctx.git(root, 'worktree', 'remove', '--force', scratch)
          await ctx.run(['rm', '-rf', scratch])
        }
      }
      if (result.code === 1) {
        failures.push(`${remoteBranch}:\n` + result.lines.slice(0, 16).join('\n'))
      }
    }
  }
  return failures.length
    ? { deny: 'CI runs eslint with --max-warnings=0 and these would fail it. Fix them (bun run eslint <files> --fix clears prettier and import-order warnings), amend, then push.\n\n' + failures.join('\n\n') }
    : undefined
}

export const knipDeltaGuard: Check = async ctx => {
  if (ctx.env.CLAUDE_SKIP_KNIP_DELTA === '1') {
    return undefined
  }
  const script = `${ctx.home}/.claude/lib/knip-delta.py`
  const invocations = pushInvocations(ctx.command)
  if (invocations.length === 0 || !(await ctx.exists(script))) {
    return undefined
  }
  const root = await ctx.git(ctx.cwd, 'rev-parse', '--show-toplevel')
  if (!root || !(await ctx.exists(`${root}/package.json`))) {
    return undefined
  }
  const reports = `${ctx.home}/.claude/state/knip/reports`
  const current = await ctx.git(root, 'symbolic-ref', '--short', '-q', 'HEAD')
  for (const args of invocations) {
    for (const [ref] of refsPushed(args, current)) {
      const tip = await ctx.git(root, 'rev-parse', '--verify', '--quiet', `${ref}^{commit}`)
      if (!tip) {
        continue
      }
      const stem = `${reports}/${root.split('/').pop()}-${tip.slice(0, 12)}`
      if ((await ctx.exists(stem + '.done')) || (await ctx.exists(stem + '.running'))) {
        continue
      }
      await ctx.run(['mkdir', '-p', reports])
      const quote = (s: string) => `'${s.replace(/'/g, "'\\''")}'`
      const job = `touch ${quote(stem + '.running')}; python3 ${quote(script)} ${quote(tip)} --repo ${quote(root)} > ${quote(stem + '.part')} 2>/dev/null; mv ${quote(stem + '.part')} ${quote(stem + '.done')}; rm -f ${quote(stem + '.running')}`
      await ctx.run(['/bin/sh', '-c', `(${job}) </dev/null >/dev/null 2>&1 &`])
    }
  }
  const ready: string[] = []
  for (const name of (await ctx.list(reports)).filter(n => n.endsWith('.done')).sort()) {
    const path = `${reports}/${name}`
    const text = ((await ctx.read(path)) ?? '').trim()
    await ctx.run(['rm', '-f', path])
    if (text) {
      ready.push(text)
    }
  }
  return ready.length ? { note: 'knip, on an earlier push:\n\n' + ready.join('\n\n') } : undefined
}

function pushedBranches(words: string[]) {
  const branches: string[] = []
  words.forEach((token, index) => {
    if (token !== 'push') {
      return
    }
    let positional = words.slice(index + 1).filter(t => !t.startsWith('-') && !['&&', ';', '||'].includes(t))
    if (positional[0] === 'origin') {
      positional = positional.slice(1)
    }
    for (const spec of positional) {
      const local = spec.replace(/^\++/, '').split(':')[0]
      if (local && !local.includes('/')) {
        branches.push(local)
      }
    }
  })
  return branches
}

export const whyThisChangeGuard: Check = async ctx => {
  const { command, words } = ctx
  if (ctx.env.CLAUDE_SKIP_WHY_THIS_CHANGE === '1' || !command.includes('git push') || command.includes('--dry-run') || !words) {
    return undefined
  }
  const script = `${ctx.pluginRoot}/scripts/why-this-change.py`
  if (!(await ctx.exists(script))) {
    return undefined
  }
  const reports: string[] = []
  const locals = pushedBranches(words)
  for (const local of locals.length ? locals : ['HEAD']) {
    const branch = local !== 'HEAD' ? local : ((await ctx.git(ctx.cwd, 'symbolic-ref', '--short', '-q', 'HEAD')) ?? 'HEAD')
    const pr = (await ctx.run(['gh', 'pr', 'list', '--head', branch, '--state', 'open', '--json', 'baseRefName', '--jq', '.[0].baseRefName // empty'], { cwd: ctx.cwd, timeoutMs: 30000 }))?.stdout.trim()
    const base = pr ? `origin/${pr}` : 'origin/main'
    const result = await ctx.run(['python3', script, base, local, '--repo', ctx.cwd], { timeoutMs: 60000 })
    if (result && result.exitCode === 1 && result.stdout.trim()) {
      reports.push(`${local} against ${base}:\n${result.stdout.trim()}`)
    }
  }
  return reports.length ? { note: 'why-this-change, before this push:\n\n' + reports.join('\n\n') } : undefined
}
