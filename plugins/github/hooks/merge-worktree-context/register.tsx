import type { Register } from 'claude-code'
import { splitWords } from '../bash-command-common/shell'
import { dirname, expandHome, joinPath, ok, realpath, type Engine } from '../post-common/run'

/** The repo directory and PR argument of a `gh pr merge` call, or null. */
export function parseMerge(command: string, cwd: string, home: string): { directory: string; pr?: string } | null {
  const words = splitWords(command)
  if (!words) {
    return null
  }
  let directory = cwd
  for (let i = 0; i < words.length; i++) {
    if (words[i] === 'cd' && i + 1 < words.length) {
      const target = expandHome(words[i + 1] ?? '', home)
      directory = target.startsWith('/') ? target : joinPath(directory, target)
    }
    if (words[i] === 'gh' && words[i + 1] === 'pr' && words[i + 2] === 'merge') {
      const pr = words.slice(i + 3).find(w => !w.startsWith('-') && !['&&', ';', '|'].includes(w))
      return { directory, pr }
    }
  }
  return null
}

export function worktreeFor(listing: string, branch: string): string | null {
  let path: string | null = null
  for (const line of listing.split('\n')) {
    if (line.startsWith('worktree ')) {
      path = line.slice('worktree '.length)
    } else if (line === `branch refs/heads/${branch}`) {
      return path
    }
  }
  return null
}

/**
 * Whether any process has its working directory at or under `real`.
 * Fails safe: when lsof cannot run, the worktree counts as busy.
 */
export async function busy($: Engine, real: string): Promise<boolean> {
  const out = await ok($, ['lsof', '-d', 'cwd', '-Fn'], undefined, 20000)
  if (out === null) {
    return true
  }
  return out.split('\n').some(line => line.startsWith('n') && (line.slice(1) === real || line.slice(1).startsWith(real + '/')))
}

export async function cleanup($: Engine, directory: string, pr?: string): Promise<string | null> {
  const view = await ok($, ['gh', 'pr', 'view', ...(pr ? [pr] : []), '--json', 'state,headRefName'], directory, 20000)
  if (!view) {
    return null
  }
  let info: { state?: string; headRefName?: string }
  try {
    info = JSON.parse(view)
  } catch {
    return null
  }
  if (info.state !== 'MERGED' || !info.headRefName) {
    return null
  }
  const branch = info.headRefName
  const common = await ok($, ['git', 'rev-parse', '--path-format=absolute', '--git-common-dir'], directory, 20000)
  if (!common) {
    return null
  }
  const repo = dirname(common.trim())
  const listing = await ok($, ['git', 'worktree', 'list', '--porcelain'], repo, 20000)
  const path = listing ? worktreeFor(listing, branch) : null
  if (!path) {
    return null
  }
  const real = await realpath($, path)
  const realRepo = await realpath($, repo)
  if (!real || !realRepo) {
    return `Worktree ${path} kept: its path could not be resolved.`
  }
  if (real === realRepo) {
    return null
  }
  if ((await ok($, ['git', 'status', '--porcelain'], path, 20000)) !== '') {
    return `Worktree ${path} kept: it has uncommitted changes.`
  }
  if (await busy($, real)) {
    return `Worktree ${path} kept: a process has its working directory there.`
  }
  if ((await ok($, ['git', 'worktree', 'remove', path], directory, 20000)) === null) {
    return `Worktree ${path} kept: git worktree remove failed.`
  }
  return `Removed worktree ${path}; branch ${branch} kept.`
}

export const register: Register = on => {
  on('tool.call', { tool: 'Bash' }, async ($, e, next) => {
    const result = await next(e)
    if (result.deny !== undefined || !e.command.includes('gh pr merge')) {
      return result
    }
    try {
      const home = (await $.env.get('HOME')) ?? ''
      const parsed = parseMerge(e.command, await $.session.cwd(), home)
      const message = parsed ? await cleanup($, parsed.directory, parsed.pr) : null
      return message ? { ...result, context: [...(result.context ?? []), message] } : result
    } catch {
      return result
    }
  }).catch(($, e, next) => next(e))
}
