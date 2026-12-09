import type { Register } from 'claude-code'
import { expandHome, joinPath, ok, realpath, type Engine } from '../post-common/run'

const EXEMPT_NAMES = new Set(['AGENTS.md', 'CLAUDE.md'])
const EXEMPT_DIRS = new Set(['agents'])
const SKIP_DIRS = new Set(['node_modules', 'dist', 'build', 'coverage', '.next', '.git', '__pycache__', '.venv', '.turbo', 'out', 'target'])
const MAX_REPOS = 24
const MAX_FILES_SHOWN = 6

export function exempt(rel: string) {
  const parts = rel.split('/')
  if (EXEMPT_NAMES.has(parts[parts.length - 1] ?? '')) {
    return true
  }
  return parts.slice(0, -1).some(part => EXEMPT_DIRS.has(part) || SKIP_DIRS.has(part))
}

/** Paths a `git status --porcelain` lists, as { path: tracked }. */
export function parseDirty(out: string): Record<string, boolean> {
  const found: Record<string, boolean> = {}
  for (const line of out.split('\n')) {
    if (line.length < 4) {
      continue
    }
    const code = line.slice(0, 2)
    let rel = line.slice(3).trim()
    if (rel.includes(' -> ')) {
      rel = rel.split(' -> ')[1] ?? rel
    }
    rel = rel.replace(/^"|"$/g, '').replace(/\/+$/, '')
    if (!rel || exempt(rel)) {
      continue
    }
    const tracked = code !== '??'
    // An untracked file at a repo root is a scratch file; one inside a source tree is work.
    if (!tracked && !rel.includes('/')) {
      continue
    }
    found[rel] = tracked
  }
  return found
}

type Seen = Record<string, Record<string, number>>

/** The trees to check: every worktree of the config repos, the checkouts and the session's repo. */
async function watched($: Engine, home: string, cwd: string, configRepos: string[]): Promise<string[]> {
  const roots = [...configRepos]
  try {
    const text = await $.fs.read(`${home}/Code/claude-config-private/checkouts.json`, { as: 'text' })
    roots.push(...Object.values(JSON.parse(text) as Record<string, string>).map(p => expandHome(p, home)))
  } catch {
    // no checkouts file
  }
  const here = await ok($, ['git', '--no-optional-locks', '-C', cwd, 'rev-parse', '--show-toplevel'], undefined, 8000)
  if (here?.trim()) {
    roots.push(here.trim())
  }
  const trees = await Promise.all(
    [...new Set(roots)].map(async root => {
      const listing = await ok($, ['git', '--no-optional-locks', '-C', root, 'worktree', 'list', '--porcelain'], undefined, 8000)
      const found = listing ? listing.split('\n').filter(l => l.startsWith('worktree ')).map(l => l.slice('worktree '.length).trim()) : []
      return found.length > 0 ? found : [root]
    }),
  )
  const throwaway = `${home}/.cache/betterer-against-branch/`
  const seen = new Set<string>()
  const out: string[] = []
  for (const tree of trees.flat()) {
    const real = await realpath($, tree)
    if (real && !seen.has(real) && !real.startsWith(throwaway)) {
      seen.add(real)
      out.push(real)
    }
  }
  return out.slice(0, MAX_REPOS)
}

export const register: Register = on => {
  const written = new Set<string>()
  const seen: Seen = {}
  let turn = 0
  let promptedThisPrompt = false

  on('tool.call', { tool: /^(Edit|Write|NotebookEdit)$/ }, async ($, e, next) => {
    const result = await next(e)
    // Main loop only: a subagent's writes are not this session's to report.
    if (result.deny !== undefined || result.isError || e.agentId !== undefined) {
      return result
    }
    try {
      const args = e as unknown as { file_path?: string; notebook_path?: string }
      const raw = args.file_path || args.notebook_path
      if (typeof raw === 'string' && raw) {
        const home = (await $.env.get('HOME')) ?? ''
        let path = expandHome(raw, home)
        if (!path.startsWith('/')) {
          path = joinPath(await $.session.cwd(), path)
        }
        written.add((await realpath($, path)) ?? path)
      }
    } catch {
      // recording is best effort
    }
    return result
  }).catch(($, e, next) => next(e))

  // A new author prompt re-arms the single follow-up; the one this mod submits does not.
  on('prompt.submit', async ($, e, next) => {
    if (e.origin?.kind !== 'plugin') {
      promptedThisPrompt = false
    }
    return next(e)
  }).catch(($, e, next) => next(e))

  on('turn.complete', async ($, e, next) => {
    const result = await next(e)
    if (e.agentId !== undefined || e.reason !== 'answer' || written.size === 0) {
      return result
    }
    try {
      const home = (await $.env.get('HOME')) ?? ''
      const cwd = await $.session.cwd()
      const configRepos: string[] = []
      for (const name of ['claude-config', 'claude-config-private']) {
        const real = await realpath($, `${home}/Code/${name}`)
        if (real) {
          configRepos.push(real)
        }
      }
      turn += 1
      const report: [string, string[]][] = []
      for (const repo of await watched($, home, cwd, configRepos)) {
        if (![...written].some(path => path.startsWith(repo + '/'))) {
          continue
        }
        const status = await ok($, ['git', '--no-optional-locks', '-C', repo, 'status', '--porcelain'], undefined, 8000)
        const dirty = status ? parseDirty(status) : {}
        const now: Record<string, boolean> = {}
        for (const rel of Object.keys(dirty)) {
          const real = (await realpath($, joinPath(repo, rel))) ?? joinPath(repo, rel)
          if (written.has(real)) {
            now[rel] = dirty[rel] === true
          }
        }
        const known = (seen[repo] ??= {})
        for (const rel of Object.keys(known)) {
          if (!(rel in now)) {
            delete known[rel]
          }
        }
        const hard = configRepos.includes(repo)
        const fresh: string[] = []
        for (const rel of Object.keys(now).sort()) {
          if (!(rel in known)) {
            known[rel] = turn
          }
          if (hard || (known[rel] ?? turn) < turn) {
            fresh.push(rel)
          }
        }
        if (fresh.length > 0) {
          report.push([repo, fresh])
        }
      }
      if (report.length === 0 || promptedThisPrompt) {
        return result
      }
      const lines: string[] = []
      for (const [repo, files] of report) {
        const branch = ((await ok($, ['git', '--no-optional-locks', '-C', repo, 'rev-parse', '--abbrev-ref', 'HEAD'], undefined, 8000)) ?? '').trim()
        const name = repo.split('/').pop() ?? repo
        let shown = files.slice(0, MAX_FILES_SHOWN).join(', ')
        if (files.length > MAX_FILES_SHOWN) {
          shown += `, and ${files.length - MAX_FILES_SHOWN} more`
        }
        lines.push(`  ${branch ? `${name} (${branch})` : name}: ${shown}`)
      }
      const count = report.reduce((n, [, files]) => n + files.length, 0)
      const head = count === 1 ? '1 file this session changed is not committed:' : `${count} files this session changed are not committed:`
      promptedThisPrompt = true
      void $.prompt.submit({ text: `${head}\n${lines.join('\n')}\nCommit them, or say why they stay uncommitted.` }).catch(() => undefined)
    } catch {
      // a broken check must never interrupt work
    }
    return result
  }).catch(($, e, next) => next(e))
}
