import { HEREDOC, stripHeredocs, tokenize } from './shell'

const FLAGS = ['--include=', '--exclude=']
const GLOB = /[*?[]/
const FLAG_TEXT = /(?<=\s)(--include|--exclude)=([^\s'"\\$`;|&<>()]+)(?=\s|$)/g

function globOffenders(command: string) {
  let tokens: string[]
  try {
    tokens = tokenize(stripHeredocs(command), { posix: false }).map(t => t.text)
  } catch {
    return []
  }
  const found: [string, string][] = []
  for (const token of tokens) {
    for (const flag of FLAGS) {
      if (!token.startsWith(flag)) {
        continue
      }
      const value = token.slice(flag.length)
      if (value[0] === "'" || value[0] === '"') {
        continue
      }
      if (GLOB.test(value)) {
        found.push([flag.slice(0, -1), value])
      }
    }
  }
  return found
}

export type GlobPlan = { deny: string } | { rewrite: string; note: string } | undefined

export function globPlan(command: string): GlobPlan {
  if (!FLAGS.some(flag => command.includes(flag))) {
    return undefined
  }
  const found = globOffenders(command)
  if (found.length === 0) {
    return undefined
  }
  const matches = [...command.matchAll(FLAG_TEXT)].filter(m => GLOB.test(m[2]))
  const hasHeredoc = new RegExp(HEREDOC.source, 'm').test(command)
  if (!hasHeredoc && matches.length === found.length) {
    const fixed = command.replace(FLAG_TEXT, (all, flag: string, value: string) => (GLOB.test(value) ? `${flag}='${value}'` : all))
    return { rewrite: fixed, note: 'bash-command-rewrite single-quoted the unquoted --include/--exclude glob, since zsh expands it before grep runs.' }
  }
  const [flag, glob] = found[0]
  return { deny: `zsh expands ${flag}=${glob} before grep runs. Quote it: ${flag}='${glob}'` }
}
