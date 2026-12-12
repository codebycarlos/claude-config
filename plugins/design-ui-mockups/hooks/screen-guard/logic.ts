// Port of the screen-guard.py decision logic. The shell splitter follows Python's
// shlex.shlex(posix=True, punctuation_chars=";&|\n") with whitespace " \t\r", so the
// same command text splits the same way. One deliberate difference: a # starts a comment
// only at the start of a word and leaves its newline, as in a shell. Python's shlex ends
// a command at a # inside a word ("echo a#b; zed f") and drops the newline after a comment.

const FORWARD =
  /\b(orderFrontRegardless|makeKeyAndOrderFront|orderFront|makeKeyWindow)\s*\(|\bNSApp(lication\.shared)?\s*\.\s*activate\b|\bactivate\s*\(\s*ignoringOtherApps|\.setActivationPolicy\s*\(\s*\.regular/
const WRITES_CODE =
  /<<|\bsed\s+-i|\bswiftc\b|\bswift\s+\S+\.swift|\bpython3?\s+-\s|\bperl\s+-[a-z]*i|>\s*\S+\.(swift|m|mm|py)\b/
const TEMP_PATH = /(^|[\s'"=])(\/private)?(\/tmp|\/var\/folders)\//
const CODE_TREE = /(~|\/Users\/[^/\s]+)\/Code\/[^/\s]+\//
const CODE_FILE = /\.(swift|m|mm|py|js|ts)$/
const EDITORS = new Set(['zed', 'code', 'cursor'])
const APP_TARGET = /\.app\/?$/
const SHOWS =
  /\bwebbrowser\.open|\bpython3?\s+-m\s+webbrowser|\bheadless\s*[:=]\s*(False|false)\b|--headed\b|\bosascript\b.*\bactivate\b|\bxdg-open\b/
export const ASK_TOOLS = [
  'mcp__claude-in-chrome__navigate',
  'mcp__claude-in-chrome__tabs_create_mcp',
  'mcp__open-diffs-in-zed__open-zed-diff',
]
export const ASK = "This puts something on the author's screen."
export const REFUSED =
  "Refused: this brings a window in front of the author's apps. Draw it through the " +
  "project's test runner or render offscreen."

export type Decision = { kind: 'ask' | 'deny'; reason: string } | undefined

export type Env = {
  home: string
  cwd: string
  // Where a path lands with every link followed, or undefined when it leads nowhere.
  real: (path: string) => Promise<string | undefined>
}

const PUNCT = ';&|\n'
const BLANK = ' \t\r'

export function shlexSplit(command: string): string[] {
  const out: string[] = []
  const chars = [...command]
  let i = 0
  let token = ''
  let quoted = false
  let state: ' ' | 'a' | 'c' = ' '
  const flush = () => {
    if (token !== '' || quoted) {
      out.push(token)
    }
    token = ''
    quoted = false
    state = ' '
  }
  const skipComment = () => {
    while (i < chars.length && chars[i] !== '\n') {
      i += 1
    }
  }
  const readQuote = (q: string) => {
    for (;;) {
      if (i >= chars.length) {
        throw new Error('No closing quotation')
      }
      const ch = chars[i++]!
      if (ch === q) {
        return
      }
      if (q === '"' && ch === '\\') {
        if (i >= chars.length) {
          throw new Error('No closing quotation')
        }
        const next = chars[i]!
        if (next === '"' || next === '\\') {
          token += next
          i += 1
        } else {
          token += ch
        }
      } else {
        token += ch
      }
    }
  }
  while (i < chars.length) {
    const ch = chars[i++]!
    if (state === ' ') {
      if (BLANK.includes(ch)) {
        continue
      }
      if (ch === '#') {
        skipComment()
      } else if (PUNCT.includes(ch)) {
        token = ch
        state = 'c'
      } else if (ch === '\\') {
        if (i >= chars.length) {
          throw new Error('No escaped character')
        }
        token = chars[i++]!
        quoted = true
        state = 'a'
      } else if (ch === "'" || ch === '"') {
        quoted = true
        readQuote(ch)
        state = 'a'
      } else {
        token = ch
        state = 'a'
      }
    } else if (state === 'c') {
      if (PUNCT.includes(ch)) {
        token += ch
      } else {
        if (!BLANK.includes(ch)) {
          i -= 1
        }
        flush()
      }
    } else if (BLANK.includes(ch)) {
      flush()
    } else if (PUNCT.includes(ch)) {
      i -= 1
      flush()
    } else if (ch === '\\') {
      if (i >= chars.length) {
        throw new Error('No escaped character')
      }
      token += chars[i++]!
      quoted = true
    } else if (ch === "'" || ch === '"') {
      quoted = true
      readQuote(ch)
    } else {
      token += ch
    }
  }
  if (state === 'c' || token !== '' || quoted) {
    out.push(token)
  }
  return out
}

function fallbackSplit(command: string): string[] {
  return command.split(/(&&|\|\||;|\||\n)|\s+/).filter((t): t is string => !!t)
}

export function simpleCommands(command: string): string[][] {
  let tokens: string[]
  try {
    tokens = shlexSplit(command)
  } catch {
    tokens = fallbackSplit(command)
  }
  const result: string[][] = []
  let words: string[] = []
  for (const token of tokens) {
    if (!token) {
      continue
    }
    if ([...token].every(c => PUNCT.includes(c))) {
      if (words.length) {
        result.push(words)
      }
      words = []
    } else {
      words.push(token)
    }
  }
  if (words.length) {
    result.push(words)
  }
  return result
}

const isOption = (word: string) => word.startsWith('-')
const hasLetter = (flags: string[], letters: string) =>
  flags.some(flag => [...letters].some(letter => flag.includes(letter)))
const basename = (path: string) => path.replace(/\/+$/, '').split('/').pop() ?? ''

const ENV_ASSIGNMENT = /^[A-Za-z_][A-Za-z0-9_]*=/

export function segmentShows(allWords: string[]): boolean {
  const first = allWords.findIndex(word => !ENV_ASSIGNMENT.test(word))
  const words = first === -1 ? [] : allWords.slice(first)
  const command = words.length ? basename(words[0]!) : ''
  if (EDITORS.has(command)) {
    return true
  }
  if (command !== 'open') {
    return false
  }
  const flags = words.slice(1).filter(isOption).map(w => w.slice(1))
  const targets = words.slice(1).filter(w => !isOption(w))
  const appLaunch = hasLetter(flags, 'ab') || targets.some(t => APP_TARGET.test(t))
  return !(appLaunch && hasLetter(flags, 'g'))
}

export function bashDecision(command: string): Decision {
  const writesForwardCode = FORWARD.test(command) && WRITES_CODE.test(command)
  const scratch = TEMP_PATH.test(command) || !CODE_TREE.test(command)
  if (writesForwardCode && scratch) {
    return { kind: 'deny', reason: REFUSED }
  }
  if (simpleCommands(command).some(segmentShows) || SHOWS.test(command)) {
    return { kind: 'ask', reason: ASK }
  }
  return undefined
}

// ~ and ~/x expand against home; a relative path is read against cwd; . and .. fold;
// then the deepest ancestor that exists is resolved through its links and the rest of
// the spelling is kept, as Python's os.path.realpath does for a file not there yet.
export async function realpath(path: string, env: Env): Promise<string> {
  let full = path
  if (full === '~' || full.startsWith('~/')) {
    full = env.home + full.slice(1)
  }
  if (!full.startsWith('/')) {
    full = `${env.cwd}/${full}`
  }
  const parts: string[] = []
  for (const part of full.split('/')) {
    if (part === '' || part === '.') {
      continue
    }
    if (part === '..') {
      parts.pop()
    } else {
      parts.push(part)
    }
  }
  for (let keep = parts.length; keep >= 0; keep -= 1) {
    const prefix = '/' + parts.slice(0, keep).join('/')
    const landed = keep === 0 ? '/' : await env.real(prefix)
    if (landed !== undefined) {
      const rest = parts.slice(keep).join('/')
      return rest ? `${landed.replace(/\/$/, '')}/${rest}` : landed
    }
  }
  return '/' + parts.join('/')
}

export async function inScratch(path: string, env: Env): Promise<boolean> {
  const full = await realpath(path, env)
  const inTemp = TEMP_PATH.test(' ' + full)
  const inCode = full.startsWith(env.home + '/Code/')
  return inTemp || !inCode
}

export async function fileDecision(input: Record<string, unknown>, env: Env): Promise<Decision> {
  const path = String(input.file_path ?? '')
  const text = String(input.content || input.new_string || '')
  if (CODE_FILE.test(path) && FORWARD.test(text) && (await inScratch(path, env))) {
    return { kind: 'deny', reason: REFUSED }
  }
  return undefined
}

export async function decision(tool: string, input: Record<string, unknown>, env: Env): Promise<Decision> {
  if (tool === 'Bash') {
    return bashDecision(String(input.command ?? ''))
  }
  if (tool === 'Write' || tool === 'Edit') {
    return fileDecision(input, env)
  }
  if (ASK_TOOLS.includes(tool)) {
    return { kind: 'ask', reason: ASK }
  }
  if (tool === 'Artifact' && input.action === 'open') {
    return { kind: 'ask', reason: ASK }
  }
  return undefined
}
