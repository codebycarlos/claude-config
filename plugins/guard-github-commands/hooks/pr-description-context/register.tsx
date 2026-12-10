import type { Register } from 'claude-code'
import { splitWords } from '../bash-command-common/shell'
import { basename, expandHome, ok } from '../post-common/run'

// A push that only reports what it would do leaves the remote alone.
const DRY_RUN_FLAGS = ['--dry-run', '-n']
const MAX_FALLBACK = 15
// Flags whose value is the next word, so that word is not a branch.
const TAKES_A_VALUE = new Set(['-C', '--repo', '--exec', '-o', '--push-option', '--receive-pack'])
// A separator stuck to the word before it ("c;") ends the git command there.
const SEPARATOR_CHARS = ';&|'
const STOP_WORDS = new Set(['do', 'done', 'then', 'else', 'elif', 'fi'])
const LISTED = /^\s*\d+\.\s+`([^`]+)`/gm
const SCOPED = /^[a-z]+(?:\([^)]*\))?:\s*/

type Pr = { number: number; url: string; state: string; title: string; body?: string; commits?: { messageHeadline?: string }[] }

export function pushes(tokens: string[]) {
  for (let i = 0; i < tokens.length; i++) {
    const program = basename(tokens[i] ?? '')
    const rest = tokens.slice(i + 1)
    if (program === 'git' && rest.includes('push')) {
      return !DRY_RUN_FLAGS.some(flag => rest.includes(flag))
    }
    if (program === 'gh' && rest[0] === 'stack' && rest[1] === 'push') {
      return true
    }
  }
  return false
}

export function pushedBranches(tokens: string[]): string[] {
  const start = tokens.findIndex(token => basename(token) === 'git')
  if (start < 0) {
    return []
  }
  const names: string[] = []
  let skipNext = false
  for (const token of tokens.slice(start + 1)) {
    if (skipNext) {
      skipNext = false
      continue
    }
    const stripped = token.replace(/[;&|]+$/, '')
    const ended = stripped !== token
    if (!stripped || STOP_WORDS.has(stripped)) {
      break
    }
    if (TAKES_A_VALUE.has(stripped)) {
      skipNext = true
      if (ended) {
        break
      }
      continue
    }
    if (!(stripped === 'push' || stripped.startsWith('-') || stripped.includes('$') || stripped.includes('`'))) {
      const name = stripped.split(':').pop() ?? ''
      if (name && !names.includes(name)) {
        names.push(name)
      }
    }
    if (ended) {
      break
    }
  }
  // The first bare word after the flags is the remote, not a branch.
  return names.length > 1 ? names.slice(1) : []
}

const bare = (subject: string) => subject.trim().replace(SCOPED, '').toLowerCase()

function names(entry: string, subject: string) {
  const listed = bare(entry)
  const real = bare(subject)
  return real.endsWith('…') ? listed.startsWith(real.slice(0, -1)) : listed === real
}

export function commitListFaults(pr: Pr): string[] {
  const commits = (pr.commits ?? []).map(c => c.messageHeadline ?? '')
  if (commits.length === 0) {
    return []
  }
  const listed = [...(pr.body ?? '').matchAll(LISTED)].map(m => m[1] ?? '')
  if (listed.length === 0) {
    return [`its description carries no commit list, and the PR has ${commits.length} commit${commits.length > 1 ? 's' : ''}`]
  }
  const faults: string[] = []
  for (const subject of commits) {
    if (!listed.some(entry => names(entry, subject))) {
      faults.push(`no list entry names the commit "${subject}"`)
    }
  }
  for (const entry of listed) {
    if (!commits.some(subject => names(entry, subject))) {
      faults.push(`the list names "${entry}", which is not a commit on the PR`)
    }
  }
  const paired = listed.slice(0, Math.min(listed.length, commits.length)).every((entry, i) => names(entry, commits[i] ?? ''))
  if (faults.length === 0 && !paired) {
    faults.push('the list is in a different order from the commits')
  }
  return faults
}

export const register: Register = on => {
  on('tool.call', { tool: 'Bash' }, async ($, e, next) => {
    const result = await next(e)
    if (result.deny !== undefined) {
      return result
    }
    try {
      const home = (await $.env.get('HOME')) ?? ''
      const tokens = splitWords(e.command) ?? e.command.split(/\s+/)
      if (!pushes(tokens)) {
        return result
      }
      const flag = tokens.indexOf('-C')
      const directory = flag >= 0 && flag + 1 < tokens.length ? expandHome(tokens[flag + 1] ?? '', home) : await $.session.cwd()

      const view = async (branch?: string): Promise<Pr | null> => {
        const out = await ok($, ['gh', 'pr', 'view', ...(branch ? [branch] : []), '--json', 'number,url,state,title,body,commits'], directory)
        try {
          const pr = out ? (JSON.parse(out) as Pr) : null
          return pr && pr.state === 'OPEN' ? pr : null
        } catch {
          return null
        }
      }
      const fallback = async (): Promise<string[]> => {
        const out = await ok($, ['gh', 'pr', 'list', '--author', '@me', '--state', 'open', '--json', 'headRefName'], directory)
        let listed: string[]
        try {
          listed = (JSON.parse(out ?? '') as { headRefName: string }[]).map(pr => pr.headRefName)
        } catch {
          return []
        }
        const here: string[] = []
        for (const name of listed.slice(0, MAX_FALLBACK)) {
          const local = await ok($, ['git', 'rev-parse', '--verify', '--quiet', name], directory)
          const remote = await ok($, ['git', 'rev-parse', '--verify', '--quiet', `origin/${name}`], directory)
          if (local !== null && remote !== null && local.trim() === remote.trim()) {
            here.push(name)
          }
        }
        return here
      }

      const named = pushedBranches(tokens)
      const branches = (named.length > 0 ? named : await fallback()).slice(0, MAX_FALLBACK)
      let requests: Pr[] = []
      for (const branch of branches) {
        const found = await view(branch)
        if (found) {
          requests.push(found)
        }
      }
      if (requests.length === 0) {
        const found = await view()
        requests = found ? [found] : []
      }
      const lines: string[] = []
      for (const pr of requests) {
        const faults = commitListFaults(pr)
        if (requests.length > 1 && faults.length === 0) {
          continue
        }
        lines.push(`Pushed to #${pr.number}: ${pr.title}. Re-read its description and update what these commits made wrong: ${pr.url}`)
        for (const fault of faults) {
          lines.push(`  ${fault}`)
        }
      }
      return lines.length === 0 ? result : { ...result, context: [...(result.context ?? []), lines.join('\n')] }
    } catch {
      return result
    }
  }).catch(($, e, next) => next(e))
}
