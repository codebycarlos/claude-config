import { basename } from '../../bash-command-common/shell'

// Command parsing for the push guard, ported from git-push-guard.py.
// The shared tokenizer already splits `;`, `&` and `|` runs into tokens of their own,
// so a run of arguments ends at the first operator.

export const COMMAND_STARTS = new Set(['&&', '||', 'then', 'else', 'do'])
const GIT_GLOBAL_WITH_VALUE = new Set(['-c', '-C', '--git-dir', '--work-tree', '--exec-path', '--namespace', '--config-env'])
const GH_GLOBAL_WITH_VALUE = new Set(['-R', '--repo'])
const FORCE_FLAGS = ['--force', '-f', '--force-with-lease', '--force-if-includes']
const REDIRECT = /^(\d*|&)(>>?|<)(&\d+|-)?(.*)$/
const OVERRIDE = /^(CLAUDE_ALLOW_[A-Z_]+)=(\S+)$/
const ASSIGNMENT = /^([A-Za-z_][A-Za-z0-9_]*)=(.*?);?$/
const FULL_HASH = /\b[0-9a-f]{40}\b/g
const LEASE_HASH = /--force-with-lease=[^:\s]+:([0-9a-f]{7,40})\b/g

export const isOperator = (token: string) => /^[;&|]+$/.test(token)

export type Sub = { words: string[]; rest: string[] }

/** Each `program <sub>...` run: the first `depth` positional words and the arguments up to the next operator. */
export function subcommands(tokens: string[], program: string, depth: number): Sub[] {
  const found: Sub[] = []
  const valued = program === 'git' ? GIT_GLOBAL_WITH_VALUE : GH_GLOBAL_WITH_VALUE
  let index = 0
  while (index < tokens.length) {
    if (basename(tokens[index]) !== program) {
      index += 1
      continue
    }
    let cursor = index + 1
    while (cursor < tokens.length && !isOperator(tokens[cursor])) {
      if (valued.has(tokens[cursor])) {
        cursor += 2
      } else if (tokens[cursor].startsWith('-')) {
        cursor += 1
      } else {
        break
      }
    }
    const words: string[] = []
    for (let at = cursor; at < tokens.length && words.length < depth && !isOperator(tokens[at]); at += 1) {
      if (!tokens[at].startsWith('-')) {
        words.push(tokens[at])
      }
    }
    let stop = index + 1
    while (stop < tokens.length && !isOperator(tokens[stop])) {
      stop += 1
    }
    found.push({ words, rest: tokens.slice(index, stop) })
    index = cursor > index ? cursor : index + 1
  }
  return found
}

export const isDryRun = (rest: string[]) => rest.includes('--dry-run') || rest.includes('-n')

export const isForce = (rest: string[]) => rest.some(token => FORCE_FLAGS.some(flag => token === flag || token.startsWith(flag + '=')))

export const commandOverrides = (tokens: string[]) => {
  const found: Record<string, string> = {}
  for (const token of tokens) {
    const match = OVERRIDE.exec(token)
    if (match) {
      found[match[1]] = match[2]
    }
  }
  return found
}

const shellAssignments = (tokens: string[]) => {
  const found: Record<string, string> = {}
  for (const token of tokens) {
    const match = ASSIGNMENT.exec(token)
    if (match && !match[1].startsWith('CLAUDE_ALLOW_')) {
      found[match[1]] = match[2]
    }
  }
  return found
}

export function resolvePath(path: string, assigned: Record<string, string>, home: string) {
  let out = path
  for (const [name, value] of Object.entries(assigned)) {
    out = out.split('${' + name + '}').join(value).split('$' + name).join(value)
  }
  out = out.split('${HOME}').join(home).split('$HOME').join(home)
  return out === '~' ? home : out.startsWith('~/') ? home + out.slice(1) : out
}

/** Candidates for the directory a push runs in, best first: `git -C X`, then the last `cd X` that starts a command. */
export function dirCandidates(tokens: string[], home: string) {
  const assigned = shellAssignments(tokens)
  const explicit = tokens.findIndex(token => token === '-C')
  if (explicit >= 0 && explicit + 1 < tokens.length) {
    return { explicit: resolvePath(tokens[explicit + 1], assigned, home), cds: [] as string[] }
  }
  const cds: string[] = []
  for (let index = tokens.length - 2; index >= 0; index -= 1) {
    if (basename(tokens[index]) !== 'cd') {
      continue
    }
    if (index && !(COMMAND_STARTS.has(tokens[index - 1]) || isOperator(tokens[index - 1]))) {
      continue
    }
    cds.push(resolvePath(tokens[index + 1], assigned, home))
  }
  return { explicit: undefined, cds }
}

/** (remote, [(local, remoteBranch)]) for the arguments of one `git push` run. */
export function pushTargets(rest: string[]): [string, [string, string][]] {
  const at = rest.indexOf('push')
  if (at < 0) {
    return ['origin', []]
  }
  const positional: string[] = []
  let skipNext = false
  for (const token of rest.slice(at + 1)) {
    if (basename(token) === 'git' || COMMAND_STARTS.has(token) || isOperator(token)) {
      break
    }
    if (skipNext) {
      skipNext = false
      continue
    }
    const redirect = REDIRECT.exec(token)
    if (redirect) {
      skipNext = !(redirect[3] || redirect[4])
      continue
    }
    if (token.startsWith('-')) {
      continue
    }
    positional.push(token)
  }
  if (positional.length === 0) {
    return ['origin', []]
  }
  const targets: [string, [string, string]][] = []
  for (const raw of positional.slice(1)) {
    const spec = raw.replace(/^\++/, '')
    const colon = spec.indexOf(':')
    const local = colon < 0 ? spec : spec.slice(0, colon)
    const branch = colon < 0 ? '' : spec.slice(colon + 1)
    if (local) {
      targets.push([local, [local, branch || local.split('/').pop() || local]])
    }
  }
  return [positional[0], targets.map(([, pair]) => pair)]
}

/** Every 40-character hash and the hash side of every lease in the arguments. */
export function namedHashes(rest: string[]) {
  const joined = rest.join(' ')
  return [...new Set([...(joined.match(FULL_HASH) ?? []), ...[...joined.matchAll(LEASE_HASH)].map(m => m[1])])].sort()
}

const EXPORTED_DECL = /\bexport\s+(?:default\s+)?(?:async\s+)?(?:const|let|var|function\*?|class|type|interface|enum)\s+([A-Za-z_$][\w$]*)/g
const EXPORTED_LIST = /\bexport\s*\{([^}]*)\}/g

export function exportedNames(line: string) {
  const names = new Set([...line.matchAll(EXPORTED_DECL)].map(m => m[1]))
  for (const group of line.matchAll(EXPORTED_LIST)) {
    for (const part of group[1].split(',')) {
      const word = part.trim().split(/\s+/).pop() ?? ''
      if (/^[A-Za-z_$][\w$]*$/.test(word)) {
        names.add(word)
      }
    }
  }
  return names
}
