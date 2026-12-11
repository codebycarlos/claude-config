import {
  CEILINGS,
  GH_NO_REPO,
  GH_PR_EDIT,
  GH_REPO_FLAG,
  HTML_TABLE,
  LABEL,
  LONG_OVERRIDE,
  SETUP_REPO,
  SKIP_OVERRIDE,
  cdDirectory,
  extract,
  firstGroup,
  hiddenBodyFiles,
  isExtracted,
  markupToText,
  newLines,
  pendingReview,
  wordCount,
  type Found,
  type Io,
} from './extract'

type Dollar = any
type Event = Record<string, any>

function makeIo($: Dollar, home: string): Io {
  return {
    home,
    isFile: async path => {
      const stat = await $.fs.stat(path).catch(() => undefined)

      return stat?.kind === 'file'
    },
    read: async path => {
      const text = await $.fs.read(path).catch(() => undefined)

      return typeof text === 'string' ? text : undefined
    },
    size: async path => {
      const stat = await $.fs.stat(path).catch(() => undefined)

      return stat?.size
    },
  }
}

export type Memo = { setup: Map<string, boolean> }

export const newMemo = (): Memo => ({ setup: new Map() })

async function inSetupRepo($: Dollar, memo: Memo, cwd: string | undefined) {
  const key = cwd ?? ''
  const known = memo.setup.get(key)
  if (known !== undefined) {
    return known
  }
  const ran = await $.process.run(['git', 'rev-parse', '--show-toplevel'], { cwd, timeoutMs: 5000 }).catch(() => undefined)
  const top = String(ran?.stdout ?? '').trim()
  const result = top.split('/').pop()?.startsWith('claude-config') ?? false
  if (ran) {
    memo.setup.set(key, result)
  }

  return result
}

async function livePrLines($: Dollar, io: Io, command: string, cwd: string | undefined) {
  const target = command.match(GH_PR_EDIT)
  if (!target) {
    return new Set<string>()
  }
  const args = ['gh', 'pr', 'view', target[1], '--json', 'body', '-q', '.body']
  const repo = command.match(GH_REPO_FLAG)
  if (repo) {
    args.push('--repo', (repo[1] ?? '').replace(/^['"]|['"]$/g, ''))
  }
  const ran = await $.process.run(args, { cwd: cdDirectory(command, io) ?? cwd, timeoutMs: 15000 }).catch(() => undefined)
  const lines = String(ran?.stdout ?? '').split(/\r?\n/).map(line => line.trim()).filter(Boolean)

  return new Set<string>(lines)
}

type Verdict = { problem: string | null; digests: string[] } | undefined

async function confirmed($: Dollar, home: string, label: string, text: string, raw: string, stampText: string, dest: string | undefined): Promise<Verdict> {
  const script = $.plugin.root + '/hooks/lib/slopcheck-confirmed.py'
  const ran = await $.process
    .run(['python3', '-S', script], { stdin: JSON.stringify({ label, text, raw, stampText, dest }), timeoutMs: 15000 })
    .catch(() => undefined)
  if (!ran || ran.exitCode !== 0) {
    return undefined
  }
  try {
    return JSON.parse(ran.stdout) as Verdict
  } catch {
    return undefined
  }
}

function proseOnly(text: string, raw: string) {
  const table = new RegExp(HTML_TABLE.source, HTML_TABLE.flags)

  return raw && table.test(raw) ? markupToText(raw.replace(new RegExp(HTML_TABLE.source, HTML_TABLE.flags), ' ')) : text
}

function overCeiling(label: string, text: string, surface: string) {
  const ceiling = CEILINGS[surface]
  const words = wordCount(text)
  if (!ceiling || words <= ceiling) {
    return undefined
  }

  return (
    label + ' runs ' + words + ' words against a ceiling of ' + ceiling + ' for a ' + surface + '. ' +
    'Cut about ' + (words - ceiling) + ' words, then send it through the writing-critic agent again. ' +
    'Only where the author has said to go over: set CLAUDE_ALLOW_LONG_EMISSION=1 before the command.'
  )
}

function unstamped(label: string) {
  return (
    label + ' has no critic stamp. Write it to a file, spawn the writing-critic agent with the path, ' +
    'and emit the text it hands back unchanged: it stamps what it passes, and any edit after that needs another pass.'
  )
}

async function refusal($: Dollar, memo: Memo, io: Io, home: string, cwd: string | undefined, command: string, found: Found) {
  const { text, surface, raw } = found
  const isSetupCommit = surface === 'commit' && ((await inSetupRepo($, memo, cwd)) || SETUP_REPO.test(command))
  const dest = isSetupCommit ? 'chat' : undefined
  const label = LABEL[surface] ?? ''
  const isLongAllowed = (await $.env.get('CLAUDE_ALLOW_LONG_EMISSION')) === '1' || LONG_OVERRIDE.test(command)
  const checked = surface === 'pr' ? newLines(text, await livePrLines($, io, command, cwd)) : text
  const verdict = await confirmed($, home, label, checked, raw, text, dest)
  if (verdict?.problem) {
    return verdict.problem
  }
  const long = isLongAllowed ? undefined : overCeiling(label, proseOnly(text, raw), surface)
  if (long) {
    return long
  }
  if (isSetupCommit || !verdict || (await pendingReview(command, io))) {
    return undefined
  }
  const stamps = ((await $.store.get('stamps')) as Array<{ digest?: string }> | undefined) ?? []
  const isStamped = stamps.some(entry => entry.digest !== undefined && verdict.digests.includes(entry.digest))

  return isStamped ? undefined : unstamped(label)
}

export async function guard($: Dollar, e: Event, cwd: string | undefined, memo: Memo): Promise<string | undefined> {
  const tool = String(e.tool ?? '')
  if (!isExtracted(tool)) {
    return undefined
  }
  const isSkipped =
    (await $.env.get('CLAUDE_SKIP_WRITING_CHECKS')) === '1' || SKIP_OVERRIDE.test(String(e.command ?? ''))
  if (isSkipped) {
    return undefined
  }
  const home = (await $.env.get('HOME')) ?? ''
  const io = makeIo($, home)
  const command = String(e.command ?? '')
  const hint = GH_NO_REPO.test(command)
    ? ' This gh command names no repo, so it targets the repo of the working directory.'
    : ''
  const hidden = tool === 'Bash' ? await hiddenBodyFiles(command, io) : []
  if (hidden.length) {
    return (
      'This gh command names a body file the guard cannot read: ' + hidden.join(', ') +
      '. Give the flag a literal path, so the text can be checked before it goes out.' + hint
    )
  }
  const found = await extract(tool, e, io)
  if (!found?.length) {
    return undefined
  }
  for (const item of found ?? []) {
    const reason = await refusal($, memo, io, home, cwd, command, item)
    if (reason) {
      return reason + hint
    }
  }

  return undefined
}

export async function runScripts($: Dollar, input: Event) {
  const hasText = typeof input.text === 'string' && input.text !== ''
  const hasFile = typeof input.file === 'string' && input.file !== ''
  if (hasText === hasFile) {
    return { text: 'Give exactly one of text or file.', isError: true }
  }
  const target = hasFile ? String(input.file) : '-'
  const stdin = hasFile ? undefined : String(input.text)
  const dest = typeof input.for === 'string' && input.for ? input.for : 'chat'
  const own = $.plugin.root + '/hooks/lib/'
  const [slop, read] = await Promise.all([
    $.process.run(['python3', own + 'slopcheck.py', '--for', dest, target], { stdin, timeoutMs: 120000 }),
    $.process.run(['python3', own + 'readability.py', target], { stdin, timeoutMs: 60000 }),
  ])
  const part = (name: string, ran: { exitCode: number; stdout: string; stderr: string }) =>
    name + ' (exit ' + ran.exitCode + '):\n' + (ran.stdout + ran.stderr).trim()

  return { text: part('slopcheck', slop) + '\n\n' + part('readability', read), isError: false }
}
