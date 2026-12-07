import { gitRuns, joinPath, splitWordToks, splitWords, type GitRun } from './shell'
import type { Ctx } from './types'

export type TargetPlan = { deny: string } | { rewrite: string; note: string } | undefined

const SWITCH_SUBCOMMANDS = new Set(['checkout', 'switch'])
const WRITE_SUBCOMMANDS = new Set(['commit', 'reset', 'rebase', 'cherry-pick', 'merge', 'push', 'revert', 'am', 'apply', 'restore'])
const FORCE_OPTS = new Set(['-f', '--force', '-F'])
const PIPE = /(?<!\|)\|(?!\|)/
const RELATIVE_CD = /(^|[;&|]\s*|\(\s*)cd\s+(?![/~$])\S/

const pinned = (globals: string[]) => globals.some(token => token.startsWith('-C') || token.startsWith('--git-dir'))

function rewriteKind(sub: string, args: string[]) {
  if (sub === 'commit' && args.includes('--amend')) {
    return 'git commit --amend'
  }
  if (sub === 'reset' && args.includes('--hard')) {
    return 'git reset --hard'
  }
  if (sub === 'rebase' || sub === 'cherry-pick' || sub === 'revert') {
    return `git ${sub}`
  }
  if (sub === 'branch' && args.some(arg => FORCE_OPTS.has(arg))) {
    return 'git branch -f'
  }
  if (sub === 'push' && args.some(arg => arg === '-f' || arg === '--force' || arg.startsWith('--force-with-lease'))) {
    return 'a force push'
  }
  return undefined
}

function splitTopLevel(command: string, separator: string) {
  const parts: string[] = []
  let current = ''
  let quote: string | null = null
  let index = 0
  while (index < command.length) {
    const char = command[index]
    if (quote) {
      current += char
      if (char === quote) {
        quote = null
      }
      index += 1
    } else if (char === "'" || char === '"') {
      quote = char
      current += char
      index += 1
    } else if (command.startsWith(separator, index)) {
      parts.push(current)
      current = ''
      index += separator.length
    } else {
      current += char
      index += 1
    }
  }
  parts.push(current)
  return parts
}

function maskedStatus(command: string) {
  const segments = splitTopLevel(command, '&&')
  if (segments.length < 2) {
    return false
  }
  for (let index = 0; index < segments.length - 1; index += 1) {
    const segment = segments[index]
    if (!segment.includes('git') || !PIPE.test(segment)) {
      continue
    }
    const later = splitWords(segments.slice(index + 1).join('&&'))
    if (!later) {
      return true
    }
    if (gitRuns(later).some(run => WRITE_SUBCOMMANDS.has(run.sub))) {
      return true
    }
  }
  return false
}

const shellQuote = (text: string) => `'${text.replace(/'/g, "'\\''")}'`

function pinnableDirectory(command: string, toks: { text: string }[], limit: number, cwd: string) {
  const cds: number[] = []
  toks.forEach((tok, index) => {
    const before = toks[index - 1]?.text
    if (tok.text === 'cd' && (before === undefined || ['&&', '||', ';', '|', '&'].includes(before))) {
      cds.push(index)
    }
  })
  if (cds.length !== 1 || cds[0] >= limit || !RELATIVE_CD.test(command)) {
    return undefined
  }
  const target = toks[cds[0] + 1]?.text
  if (!target || /[$`*?\[~]|^-|^[;&|]/.test(target) || target.startsWith('/')) {
    return undefined
  }
  return joinPath(cwd, target)
}

export function targetPlan(ctx: Ctx): TargetPlan {
  const { command } = ctx
  if (!command.includes('git')) {
    return undefined
  }
  const toks = splitWordToks(command)
  if (!toks) {
    return undefined
  }
  const words = toks.map(t => t.text)
  const runs = gitRuns(words)
  if (runs.length === 0) {
    return undefined
  }
  const switches = runs.filter(run => SWITCH_SUBCOMMANDS.has(run.sub)).map(run => run.sub)
  const writes = runs.filter(run => WRITE_SUBCOMMANDS.has(run.sub)).map(run => run.sub)
  const moved = switches.length > 0 || RELATIVE_CD.test(command)
  const fixes: GitRun[] = []
  for (const run of runs) {
    const kind = rewriteKind(run.sub, run.args)
    if (kind && moved && !pinned(run.globals)) {
      const dir = switches.length === 0 ? pinnableDirectory(command, toks, run.gitIndex, ctx.cwd) : undefined
      if (!dir) {
        return { deny: `This command moves the checkout and then runs ${kind}, which takes its branch from wherever it ends up. Name the checkout instead: \`git-on <branch> ${run.sub} ...\` or \`git -C <path> ${run.sub} ...\`.` }
      }
      fixes.push(run)
    }
  }
  if (switches.length > 0 && writes.length > 0) {
    return { deny: `This command switches branch (\`git ${switches[0]}\`) and writes (\`git ${writes[0]}\`) in one go, so the write goes ahead on the old branch if the switch fails. Use \`git-on <branch> ${writes[0]} ...\`, or run the two as separate calls and read the first result.` }
  }
  if (writes.length > 0 && maskedStatus(command)) {
    return { deny: 'A git command here is piped and then chained with `&&`. A pipeline exits with the status of its last command, so the write runs even when the git command failed. Drop the pipe, or split the command.' }
  }
  if (fixes.length === 0) {
    return undefined
  }
  const dir = pinnableDirectory(command, toks, fixes[0].gitIndex, ctx.cwd) as string
  let fixed = command
  for (const run of [...fixes].reverse()) {
    const at = toks[run.gitIndex].end
    fixed = fixed.slice(0, at) + ` -C ${shellQuote(dir)}` + fixed.slice(at)
  }
  return { rewrite: fixed, note: `bash-command-rewrite added -C ${dir} to ${fixes.length === 1 ? 'the git command' : 'each git command'} that rewrites history after a cd, so it runs in that directory whatever the shell's directory is.` }
}
