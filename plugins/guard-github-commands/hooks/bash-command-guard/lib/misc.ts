import { basename, isAssignment, splitWords, stripHeredocs } from '../../bash-command-common/shell'
import { globPlan } from '../../bash-command-common/glob'
import type { Check, Ctx } from '../../bash-command-common/types'

export const globQuoteGuard: Check = ctx => {
  const plan = globPlan(ctx.command)
  return plan && 'deny' in plan ? { deny: plan.deny } : undefined
}

const CHAIN = new Set(['&&', '||'])
const SEPARATORS = new Set(['&&', '||', ';', '&'])
const CHECKERS = /^(eslint|tsc|stylelint|prettier|betterer|vitest|jest|pytest|rspec|knip|oxlint)$/
const RUNNERS = new Set(['bun', 'bunx', 'npx', 'npm', 'yarn', 'pnpm', 'deno', 'cargo', 'go', 'python3', 'python'])
const RUNNER_WORDS = /^(test|lint|eslint|stylelint|tsc|check(:\w+)?|betterer|vitest|jest|pytest)$/

function isChecker(words: string[]) {
  const rest = words.filter(w => !isAssignment(w))
  if (rest.length === 0) {
    return undefined
  }
  const first = basename(rest[0])
  if (CHECKERS.test(first)) {
    return first
  }
  if (RUNNERS.has(first)) {
    for (const word of rest.slice(1, 4)) {
      const name = basename(word)
      if (CHECKERS.test(name) || RUNNER_WORDS.test(name)) {
        return `${first} ${name}`
      }
    }
  }
  return undefined
}

function maskedChecker(ctx: Ctx) {
  const { command, words } = ctx
  if (command.includes('pipefail') || command.includes('PIPESTATUS') || !words) {
    return undefined
  }
  const segments: string[][] = []
  const operators: (string | null)[] = []
  let current: string[] = []
  for (const token of words) {
    if (SEPARATORS.has(token) || token === '|') {
      segments.push(current)
      operators.push(token)
      current = []
    } else {
      current.push(token)
    }
  }
  segments.push(current)
  operators.push(null)
  for (let index = 0; index < segments.length; index += 1) {
    const checker = isChecker(segments[index])
    if (!checker || operators[index] !== '|') {
      continue
    }
    let end = index
    while (operators[end] === '|') {
      end += 1
    }
    const after = operators[end]
    const later = segments.slice(end + 1).map(s => s.join(' ')).join(' ')
    if ((after && CHAIN.has(after)) || later.includes('$?')) {
      const last = segments[end][0] ? basename(segments[end][0]) : 'the last command'
      return { checker, last }
    }
  }
  return undefined
}

export const checkStatusGuard: Check = ctx => {
  const found = maskedChecker(ctx)
  return found ? { deny: `\`${found.checker}\` is piped into \`${found.last}\`, so the status read after it is \`${found.last}\`'s. Add \`set -o pipefail;\` first, or write the output to a file and read \`$?\` straight after.` } : undefined
}

const CEILING_MS = 120000
const TEST_RUNNERS = new Set(['jest', 'vitest', 'mocha', 'pytest', 'rspec', 'cypress', 'playwright', 'ava', 'tap'])
const TEST_SUBCOMMAND = new Set(['bun', 'npm', 'pnpm', 'yarn', 'deno', 'cargo', 'go', 'npx', 'bunx', 'mix', 'rails', 'bundle'])
const WATCH = /(?:^|\s)--?watch(?:All)?\b/
const COMMAND_STARTS = new Set(['&&', '||', 'then', 'else', 'do', '|', ';'])
const startsCommand = (previous: string | undefined) => previous === undefined || COMMAND_STARTS.has(previous) || /[;&|({]$/.test(previous)

function runsTests(tokens: string[]) {
  let previous: string | undefined
  for (let index = 0; index < tokens.length; index += 1) {
    const token = tokens[index]
    const word = token.split('/').pop() ?? token
    const afterAssignment = previous !== undefined && previous.includes('=') && /^[A-Za-z_][A-Za-z0-9_]*$/.test(previous.split('=')[0])
    if (startsCommand(previous) || afterAssignment) {
      if (TEST_RUNNERS.has(word)) {
        return true
      }
      if (TEST_SUBCOMMAND.has(word)) {
        const following = tokens.slice(index + 1, index + 4)
        const [first, second] = following
        if (first !== undefined && (first === 'test' || TEST_RUNNERS.has(first) || (first === 'run' && second !== undefined && second.startsWith('test')) || (first === 'exec' && second !== undefined && TEST_RUNNERS.has(second)))) {
          return true
        }
      }
    }
    previous = token
  }
  return false
}

export const testRunGuard: Check = ctx => {
  if (!ctx.words || !runsTests(ctx.words) || ctx.runInBackground) {
    return undefined
  }
  if (WATCH.test(ctx.command)) {
    return { deny: 'A watch mode never exits, so it holds the session: run the suite once, or run it in the background.' }
  }
  if (ctx.timeout > CEILING_MS) {
    const minutes = Number((ctx.timeout / 60000).toPrecision(12))
    return { deny: `A foreground test run keeps the two-minute ceiling, and this one asks for ${minutes}. Run it in the background (run_in_background) and carry on, or narrow the run to the test that matters.` }
  }
  return undefined
}

const KILLERS = ['kill', 'pkill', 'killall']
const KILL_SEPARATORS = new Set([';', '&&', '||', '|', '&', '\n'])
const PREFIXES = new Set(['sudo', 'command', 'builtin', 'exec', 'nohup', 'time'])
const SIGNAL = /^-([A-Za-z]+|\d+)$/
const PGREP_VALUE_FLAGS = new Set(['-u', '-U', '-G', '-g', '-P', '-t', '-s', '-F', '-J'])
const PGREP_PLAIN_FLAGS = new Set(['-f', '-x', '-i', '-l', '-n', '-o', '-v', '-a'])

async function psField(ctx: Ctx, pid: number, field: string) {
  const out = await ctx.run(['ps', '-o', `${field}=`, '-p', String(pid)], { timeoutMs: 3000 })
  const value = out?.stdout.trim()
  return value || undefined
}

async function owned(ctx: Ctx, pid: number, caller: number) {
  let current = pid
  const seen = new Set<number>()
  while (current > 1 && !seen.has(current)) {
    if (current === caller) {
      return true
    }
    seen.add(current)
    const parent = await psField(ctx, current, 'ppid')
    if (parent === undefined) {
      return current === pid
    }
    current = Number(parent)
  }
  return false
}

const SCRATCHPAD = /^\/private\/tmp\/claude-[^/]+(\/|$)/
const PROTECTED_PREFIXES = ['/Applications/', '/System/', '/usr/libexec/']

function neverKilled(command: string) {
  const executable = command.trim().split(/\s+/)[0] ?? ''
  return basename(executable) === 'claude' || PROTECTED_PREFIXES.some(prefix => command.trim().startsWith(prefix))
}

async function workingFolder(ctx: Ctx, pid: number) {
  const out = await ctx.run(['lsof', '-a', '-p', String(pid), '-d', 'cwd', '-Fn'], { timeoutMs: 3000 })
  const line = (out?.stdout ?? '').split('\n').find(l => l.startsWith('n'))
  return line?.slice(1)
}

async function orphanFailure(ctx: Ctx, pid: number) {
  const base = `PID ${pid} was not started by this session`
  if ((await psField(ctx, pid, 'ppid')) !== '1') {
    return base
  }
  const command = (await psField(ctx, pid, 'command')) ?? ''
  if (neverKilled(command)) {
    return `${base}: its parent pid is 1 but it is claude or runs from /Applications, /System or /usr/libexec, which are never killed`
  }
  const folder = await workingFolder(ctx, pid)
  if (folder === undefined) {
    return `${base}: its working folder could not be read`
  }
  if (SCRATCHPAD.test(folder)) {
    return undefined
  }
  if (folder.startsWith(`${ctx.home}/Code/`) && (await ctx.git(folder, 'rev-parse', '--show-toplevel'))) {
    return undefined
  }
  return `${base}: its working folder ${folder} is not inside a git worktree under ${ctx.home}/Code/ or a Claude scratchpad`
}

function killTargets(args: string[]) {
  const pids: number[] = []
  for (let index = 0; index < args.length; index += 1) {
    const arg = args[index]
    if (arg === '-l' || arg === '-L' || arg === '-0') {
      return []
    }
    if (arg === '-s' || arg === '-n') {
      if (args[index + 1] === '0') {
        return []
      }
      index += 1
    } else if (arg === '--' || SIGNAL.test(arg)) {
      continue
    } else if (/^\d+$/.test(arg)) {
      pids.push(Number(arg))
    }
  }
  return pids
}

async function pgrep(ctx: Ctx, args: string[]) {
  const out = await ctx.run(['pgrep', ...args], { timeoutMs: 3000 })
  return (out?.stdout ?? '').split(/\s+/).filter(s => /^\d+$/.test(s)).map(Number)
}

async function pkillTargets(ctx: Ctx, args: string[]) {
  const kept: string[] = []
  for (let index = 0; index < args.length; index += 1) {
    const arg = args[index]
    if (SIGNAL.test(arg) && !PGREP_PLAIN_FLAGS.has(arg)) {
      continue
    }
    kept.push(arg)
    if (PGREP_VALUE_FLAGS.has(arg) && index + 1 < args.length) {
      kept.push(args[index + 1])
      index += 1
    }
  }
  return pgrep(ctx, kept)
}

async function killallTargets(ctx: Ctx, args: string[]) {
  const pids: number[] = []
  for (let index = 0; index < args.length; index += 1) {
    const arg = args[index]
    if (arg === '-s' || arg === '-l') {
      return []
    }
    if (arg === '-u' || arg === '-t' || arg === '-c') {
      index += 1
    } else if (!arg.startsWith('-')) {
      pids.push(...(await pgrep(ctx, ['-x', arg])))
    }
  }
  return pids
}

function commandOf(segment: string[]): [string | undefined, string[]] {
  let index = 0
  while (index < segment.length) {
    const word = segment[index]
    if ((!word.startsWith('-') && isAssignment(word)) || PREFIXES.has(word)) {
      index += 1
    } else {
      return [basename(word), segment.slice(index + 1)]
    }
  }
  return [undefined, []]
}

export const killScopeGuard: Check = async ctx => {
  if (!KILLERS.some(name => ctx.command.includes(name))) {
    return undefined
  }
  const words = splitWords(stripHeredocs(ctx.command).replace(/\n/g, ' ; '))
  if (!words) {
    return undefined
  }
  const segments: string[][] = []
  let current: string[] = []
  for (const word of words) {
    if (KILL_SEPARATORS.has(word)) {
      if (current.length) {
        segments.push(current)
      }
      current = []
    } else {
      current.push(word)
    }
  }
  if (current.length) {
    segments.push(current)
  }
  const targets: number[] = []
  for (const segment of segments) {
    const [name, args] = commandOf(segment)
    if (name === 'kill') {
      targets.push(...killTargets(args))
    } else if (name === 'pkill') {
      targets.push(...(await pkillTargets(ctx, args)))
    } else if (name === 'killall') {
      targets.push(...(await killallTargets(ctx, args)))
    }
  }
  if (targets.length === 0) {
    return undefined
  }
  const caller = await ctx.callerPid()
  if (caller === undefined) {
    return undefined
  }
  for (const pid of targets) {
    if (pid !== caller && (await psField(ctx, pid, 'pid')) && !(await owned(ctx, pid, caller))) {
      const failed = await orphanFailure(ctx, pid)
      if (failed !== undefined) {
        return { note: `${failed}. The kill went ahead: say in the reply what was killed and why.` }
      }
    }
  }
  return undefined
}

const DRIVERS = ['osascript', 'cliclick', 'System Events']
const INJECTION = /\b(keystroke|key\s+code|key\s+down|key\s+up)\b|(?<![\w-])(kd|ku|kp|kc):/i

export const keystrokeGuard: Check = ctx => {
  if (!DRIVERS.some(driver => ctx.command.includes(driver))) {
    return undefined
  }
  const body = stripHeredocs(ctx.command)
  if (!DRIVERS.some(driver => body.includes(driver))) {
    return undefined
  }
  const found = INJECTION.exec(body)
  return found ? { ask: `Synthetic input (${found[0].trim()}) goes to whatever app is frontmost.` } : undefined
}

const COMMENTS = /pulls\/[^/\s]+\/comments\b/
const AUTHOR_FILTER = /\.(?:user|author)\.login\s*==|select\([^)]*\blogin\b/

export const prThreadGuard: Check = ctx =>
  COMMENTS.test(ctx.command) && AUTHOR_FILTER.test(ctx.command)
    ? { note: "This fetch keeps one author's review comments and drops the comments they reply to, so a reply can read as the opposite of what it says. Before quoting or relying on any reply, fetch its whole thread: the parent comment (`in_reply_to_id`) and every reply on it." }
    : undefined

const SLOPCHECK_TRUNCATED = /slopcheck(?:\.py)?\b[^|;&\n]*\|\s*(?:head|tail|grep|sed|cut|awk)\b/

export const slopcheckTruncationGuard: Check = ctx =>
  SLOPCHECK_TRUNCATED.test(ctx.command)
    ? { note: "A slopcheck run cut short by head, tail or grep can hide its hits, and a clean-looking top line has been reported as a pass. Read the whole output, or the first line, which now says how many CONFIRMED hits there are." }
    : undefined
