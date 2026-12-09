import type { Register } from 'claude-code'
import { splitRaw, splitWords } from './shell'
import type { Check, Ctx } from './types'

export function registerBash(on: Parameters<Register>[0], checks: Check[]) {
  on('tool.call', { tool: 'Bash' }, async ($, e, next) => {
    const env: Ctx['env'] = {
      CLAUDE_ALLOW_BRANCH_SWITCH: await $.env.get('CLAUDE_ALLOW_BRANCH_SWITCH'),
      CLAUDE_ALLOW_TICKET_KEYS: await $.env.get('CLAUDE_ALLOW_TICKET_KEYS'),
      CLAUDE_ALLOW_NEW_COMMIT: await $.env.get('CLAUDE_ALLOW_NEW_COMMIT'),
      CLAUDE_ALLOW_NO_PROOF: await $.env.get('CLAUDE_ALLOW_NO_PROOF'),
      CLAUDE_ALLOW_REPO_GIT_IDENTITY: await $.env.get('CLAUDE_ALLOW_REPO_GIT_IDENTITY'),
      CLAUDE_SKIP_ESLINT_PUSH_GUARD: await $.env.get('CLAUDE_SKIP_ESLINT_PUSH_GUARD'),
      CLAUDE_SKIP_WHY_THIS_CHANGE: await $.env.get('CLAUDE_SKIP_WHY_THIS_CHANGE'),
    }
    const home = (await $.env.get('HOME')) ?? ''
    const identityFile = (await $.env.get('CLAUDE_IDENTITY')) || `${home}/.claude/identity.json`
    const cwd = await $.session.cwd()
    let identityCache: Record<string, string> | undefined

    const base = {
      cwd,
      home,
      pluginRoot: $.plugin.root,
      env,
      runInBackground: e.run_in_background === true,
      timeout: e.timeout ?? 0,
      agentId: e.agentId,
      run: async (argv: readonly string[], init?: { cwd?: string; timeoutMs?: number; stdin?: string }) => {
        try {
          return await $.process.run(argv, init)
        } catch {
          return null
        }
      },
      read: async (path: string, options?: { offset?: number; length?: number }) => {
        try {
          return await $.fs.read(path, { ...options, as: 'text' })
        } catch {
          return null
        }
      },
      stat: async (path: string) => {
        try {
          return await $.fs.stat(path)
        } catch {
          return undefined
        }
      },
      exists: async (path: string) => {
        try {
          return await $.fs.exists(path)
        } catch {
          return false
        }
      },
      realpath: async (path: string) => {
        try {
          return (await $.fs.stat(path, { resolve: true })).realPath
        } catch {
          return undefined
        }
      },
      list: async (path: string) => {
        try {
          return (await $.fs.list(path)).map(entry => entry.name)
        } catch {
          return []
        }
      },
      identityPath: () => identityFile,
      transcriptPath: async () => (await $.session.info()).transcriptPath,
      callerPid: async () => {
        const pid = Number((await $.process.hookEnv()).CLAUDE_PID)
        return Number.isInteger(pid) && pid > 1 ? pid : undefined
      },
      ask: async (question: string) => {
        try {
          return (await $.ui.ask(question, ['Allow', 'Refuse'])) === 'Allow'
        } catch {
          return false
        }
      },
    }

    const build = (command: string): Ctx => ({
      ...base,
      command,
      words: splitWords(command),
      raw: splitRaw(command),
      git: async (dir, ...args) => {
        const out = await base.run(['git', '-C', dir, ...args], { timeoutMs: 30000 })
        return out && out.exitCode === 0 ? out.stdout.trim() : null
      },
      isFile: async path => (await base.stat(path))?.kind === 'file',
      isDir: async path => (await base.stat(path))?.kind === 'dir',
      size: async path => (await base.stat(path))?.size ?? 0,
      identity: async () => {
        if (!identityCache) {
          try {
            const parsed = JSON.parse((await base.read(identityFile)) ?? '')
            identityCache = parsed && typeof parsed === 'object' ? parsed : {}
          } catch {
            identityCache = {}
          }
        }
        return identityCache as Record<string, string>
      },
    })

    let command = e.command
    let ctx = build(command)
    const notes: string[] = []
    for (const check of checks) {
      let outcome
      try {
        outcome = await check(ctx)
      } catch {
        continue
      }
      if (!outcome) {
        continue
      }
      if ('deny' in outcome) {
        return { deny: outcome.deny }
      }
      if ('ask' in outcome) {
        if (!(await ctx.ask(`${outcome.ask} Run it anyway?`))) {
          return { deny: outcome.ask }
        }
      } else if ('rewrite' in outcome) {
        command = outcome.rewrite
        ctx = build(command)
        notes.push(outcome.note)
      } else {
        notes.push(outcome.note)
      }
    }

    const result = await next(command === e.command ? e : { ...e, command })
    if (notes.length === 0 || result.deny !== undefined) {
      return result
    }

    return { ...result, context: [...(result.context ?? []), ...notes] }
  })
}
