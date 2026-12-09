import type { Register } from 'claude-code'
import { splitWords } from '../bash-command-common/shell'
import { commandOverrides, dirCandidates, isDryRun, isForce, pushTargets, subcommands } from './lib/parse'
import { emptyingPush, isOwnRepo, leakingPush, strandingPush, uncheckedStackPush, unknownHash, type Host } from './lib/rules'

type Verdict = { deny: string } | { note: string } | undefined

const MERGE_REASON = "Never merge from an agent: the repo's own rules say when a merge is allowed. Hand the author the exact command instead."

export async function decide($: any, command: string): Promise<Verdict> {
  const mentionsGithubWork = command.includes('push') || command.includes('pr ')
  if (!mentionsGithubWork) {
    return undefined
  }
  const tokens = splitWords(command)
  if (!tokens) {
    return undefined
  }
  const home = ((await $.env.get('HOME')) as string | undefined) ?? ''
  const cwd = (await $.session.cwd()) as string
  const host: Host = {
    home,
    pluginRoot: $.plugin.root,
    env: async name => {
      switch (name) {
        case 'CLAUDE_OWN_REPO':
          return (await $.env.get('CLAUDE_OWN_REPO')) as string | undefined
        case 'CLAUDE_ALLOW_UNCHECKED_HASH':
          return (await $.env.get('CLAUDE_ALLOW_UNCHECKED_HASH')) as string | undefined
        case 'CLAUDE_ALLOW_EMPTYING_PUSH':
          return (await $.env.get('CLAUDE_ALLOW_EMPTYING_PUSH')) as string | undefined
        case 'CLAUDE_ALLOW_STRANDING_PUSH':
          return (await $.env.get('CLAUDE_ALLOW_STRANDING_PUSH')) as string | undefined
        case 'CLAUDE_ALLOW_LEAKING_PUSH':
          return (await $.env.get('CLAUDE_ALLOW_LEAKING_PUSH')) as string | undefined
        case 'CLAUDE_ALLOW_MERGE':
          return (await $.env.get('CLAUDE_ALLOW_MERGE')) as string | undefined
        default:
          return undefined
      }
    },
    run: async (argv, init) => {
      try {
        return await $.process.run(argv, init)
      } catch {
        return null
      }
    },
    read: async path => {
      try {
        return await $.fs.read(path, { as: 'text' })
      } catch {
        return null
      }
    },
  }
  const overrides = commandOverrides(tokens)
  const allowed = async (name: string) => {
    if ((await host.env(name)) === '1') {
      return true
    }
    return overrides[name] === '1'
  }

  const pushes = subcommands(tokens, 'git', 1).filter(s => s.words[0] === 'push').filter(s => !isDryRun(s.rest))
  const merges = subcommands(tokens, 'gh', 2).filter(s => s.words[0] === 'pr').filter(s => s.words[1] === 'merge')

  let directoryCache: string | undefined
  const directory = async () => {
    if (directoryCache !== undefined) {
      return directoryCache
    }
    const { explicit, cds } = dirCandidates(tokens, home)
    directoryCache = explicit ?? cwd
    if (explicit !== undefined) {
      return directoryCache
    }
    for (const candidate of cds) {
      const stat = await $.fs.stat(candidate).catch(() => undefined)
      if (stat?.kind === 'dir') {
        directoryCache = candidate
        break
      }
    }
    return directoryCache as string
  }

  if (!(await allowed('CLAUDE_ALLOW_UNCHECKED_HASH'))) {
    for (const { rest } of pushes) {
      const missing = await unknownHash(host, await directory(), rest)
      if (missing) {
        return { deny: `\`${missing}\` is not a commit this repo holds, so it was typed rather than read. Take the full hash from \`git rev-parse ${missing.slice(0, 10)}\` or \`git rev-parse <branch>\` and push with that. Set CLAUDE_ALLOW_UNCHECKED_HASH=1 to override.` }
      }
    }
  }

  if (!(await allowed('CLAUDE_ALLOW_EMPTYING_PUSH'))) {
    for (const { rest } of pushes.filter(s => isForce(s.rest))) {
      const [remote, targets] = pushTargets(rest)
      const reason = await emptyingPush(host, await directory(), remote, targets)
      if (reason) {
        return { deny: reason }
      }
    }
  }

  let stranding: string | undefined
  if (!(await allowed('CLAUDE_ALLOW_STRANDING_PUSH'))) {
    for (const { rest } of pushes) {
      const [remote, targets] = pushTargets(rest)
      stranding = await strandingPush(host, await directory(), remote, targets)
      if (stranding) {
        break
      }
    }
  }

  if (!(await allowed('CLAUDE_ALLOW_LEAKING_PUSH'))) {
    for (const { rest } of pushes) {
      const [remote, targets] = pushTargets(rest)
      const reason = await leakingPush(host, await directory(), remote, targets)
      if (reason) {
        return { deny: reason }
      }
    }
  }

  const mergeNeedsOwner = merges.length > 0 ? !(await allowed('CLAUDE_ALLOW_MERGE')) : false
  if (mergeNeedsOwner) {
    if (!(await isOwnRepo(host, await directory()))) {
      return { deny: MERGE_REASON }
    }
  }

  let unchecked: string | undefined
  for (const { rest } of pushes) {
    unchecked = await uncheckedStackPush(host, await directory(), pushTargets(rest)[1])
    if (unchecked) {
      break
    }
  }

  const notes = [stranding, unchecked].filter((note): note is string => Boolean(note))
  return notes.length ? { note: notes.join('\n\n') } : undefined
}

export const register: Register = on => {
  on('tool.call', { tool: 'Bash' }, async ($, e, next) => {
    const verdict = await decide($, e.command).catch(error => ({
      deny: `git-push-guard failed (${error instanceof Error ? error.message : String(error)}), so this command is held back. Run it again; if it keeps failing, hand the author the command.`,
    }))
    if (!verdict) {
      return next(e)
    }
    if ('deny' in verdict) {
      return { deny: verdict.deny }
    }
    const result = await next(e)
    if (result.deny !== undefined) {
      return result
    }
    return { ...result, context: [...(result.context ?? []), verdict.note] }
  })
}
