export type Tok = { text: string; start: number; end: number }

const PUNCT = ';&|'
const SPACE = /\s/

export function tokenize(src: string, options: { punct?: boolean; posix?: boolean } = {}): Tok[] {
  const punct = options.punct ?? false
  const posix = options.posix ?? true
  const out: Tok[] = []
  const n = src.length
  let cur = ''
  let started = false
  let start = 0
  let i = 0
  const flush = () => {
    if (started) {
      out.push({ text: cur, start, end: i })
    }
    cur = ''
    started = false
  }
  while (i < n) {
    const c = src[i]
    if (SPACE.test(c)) {
      flush()
      i += 1
      continue
    }
    if (punct && PUNCT.includes(c)) {
      flush()
      let j = i
      while (j < n && PUNCT.includes(src[j])) {
        j += 1
      }
      out.push({ text: src.slice(i, j), start: i, end: j })
      i = j
      continue
    }
    const atStart = !started
    if (atStart) {
      started = true
      start = i
    }
    if (c === "'" && (posix || atStart)) {
      const j = src.indexOf("'", i + 1)
      if (j < 0) {
        throw new Error('No closing quotation')
      }
      cur += posix ? src.slice(i + 1, j) : src.slice(i, j + 1)
      i = j + 1
      continue
    }
    if (c === '"' && (posix || atStart)) {
      let j = i + 1
      let buf = posix ? '' : '"'
      for (;;) {
        if (j >= n) {
          throw new Error('No closing quotation')
        }
        const ch = src[j]
        if (posix && ch === '\\' && (src[j + 1] === '"' || src[j + 1] === '\\')) {
          buf += src[j + 1]
          j += 2
          continue
        }
        if (ch === '"') {
          break
        }
        buf += ch
        j += 1
      }
      cur += posix ? buf : buf + '"'
      i = j + 1
      continue
    }
    if (c === '\\' && posix) {
      if (i + 1 >= n) {
        throw new Error('No escaped character')
      }
      cur += src[i + 1]
      i += 2
      continue
    }
    cur += c
    i += 1
  }
  flush()
  return out
}

export function splitRaw(command: string): string[] | null {
  try {
    return tokenize(command).map(t => t.text)
  } catch {
    return null
  }
}

export function splitWordToks(command: string): Tok[] | null {
  let toks: Tok[]
  try {
    toks = tokenize(command, { punct: true })
  } catch {
    return null
  }
  const words: Tok[] = []
  for (const tok of toks) {
    const word = tok.text
    const last = words[words.length - 1]
    const before = words[words.length - 2]
    if (last && last.text === '&' && word.startsWith('>') && (!before || !/[<>]$/.test(before.text))) {
      words[words.length - 1] = { text: '&' + word, start: last.start, end: tok.end }
    } else if (last && /[<>]$/.test(last.text) && word === '&') {
      words[words.length - 1] = { text: last.text + '&', start: last.start, end: tok.end }
    } else if (last && /[<>]&$/.test(last.text)) {
      words[words.length - 1] = { text: last.text + word, start: last.start, end: tok.end }
    } else {
      words.push(tok)
    }
  }
  return words
}

export function splitWords(command: string): string[] | null {
  return splitWordToks(command)?.map(t => t.text) ?? null
}

export const basename = (path: string) => path.replace(/\/+$/, '').split('/').pop() ?? ''

export const GIT_GLOBAL_WITH_VALUE = new Set(['-c', '-C', '--git-dir', '--work-tree', '--exec-path', '--namespace', '--config-env'])

export type GitRun = { gitIndex: number; globals: string[]; sub: string; subIndex: number; args: string[]; end: number }

export function gitRuns(tokens: string[]): GitRun[] {
  const runs: GitRun[] = []
  let index = 0
  while (index < tokens.length) {
    if (basename(tokens[index]) !== 'git') {
      index += 1
      continue
    }
    let cursor = index + 1
    const globals: string[] = []
    while (cursor < tokens.length) {
      const token = tokens[cursor]
      if (GIT_GLOBAL_WITH_VALUE.has(token)) {
        globals.push(token)
        cursor += 2
        continue
      }
      if (token.startsWith('-')) {
        globals.push(token)
        cursor += 1
        continue
      }
      break
    }
    let end = cursor + 1
    while (end < tokens.length && basename(tokens[end]) !== 'git') {
      end += 1
    }
    if (cursor < tokens.length) {
      runs.push({ gitIndex: index, globals, sub: tokens[cursor], subIndex: cursor, args: tokens.slice(cursor + 1, end), end })
      index = end > index ? end : index + 1
    } else {
      index = cursor + 1
    }
  }
  return runs
}

export const HEREDOC = /<<-?\s*(['"]?)([A-Za-z_][A-Za-z0-9_]*)\1[\s\S]*?^\s*\2\s*$/gm

export const stripHeredocs = (command: string) => command.replace(HEREDOC, '')

export const isAssignment = (word: string) => /^[A-Za-z_][A-Za-z0-9_]*=/.test(word)

export function expandUser(path: string, home: string) {
  return path === '~' ? home : path.startsWith('~/') ? home + path.slice(1) : path
}

export const joinPath = (dir: string, path: string) => (path.startsWith('/') ? path : dir.replace(/\/$/, '') + '/' + path)
