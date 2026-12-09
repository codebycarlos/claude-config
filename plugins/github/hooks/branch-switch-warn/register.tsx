import type { Register } from 'claude-code'
import { registerBash } from '../bash-command-common/context'
import { expandUser, gitRuns, joinPath } from '../bash-command-common/shell'
import type { Check, Ctx } from '../bash-command-common/types'

export const WARNING = "Switching branches in a checkout needs the user's explicit permission. Use a git worktree instead."

const OPT_OUT = 'CLAUDE_ALLOW_BRANCH_SWITCH=1'

async function switches(ctx: Ctx, sub: string, args: string[], directory: string): Promise<boolean> {
  if (sub === 'switch') {
    return true
  }
  if (sub !== 'checkout' || args.includes('--') || args.includes('-p') || args.includes('--patch')) {
    return false
  }
  if (args.some(a => a === '-b' || a === '-B' || a === '--orphan')) {
    return true
  }
  const target = args.find(a => !a.startsWith('-'))
  if (target === undefined) {
    return false
  }
  return !(await ctx.exists(joinPath(directory, expandUser(target, ctx.home))))
}

async function inLinkedWorktree(ctx: Ctx, directory: string): Promise<boolean> {
  const gitDir = await ctx.git(directory, 'rev-parse', '--git-dir')
  const common = await ctx.git(directory, 'rev-parse', '--git-common-dir')
  if (gitDir === null || common === null) {
    return true
  }
  return gitDir.includes('/worktrees/') || gitDir.replace(/\/+$/, '') !== common.replace(/\/+$/, '')
}

export const branchSwitchWarn: Check = async ctx => {
  const words = ctx.words
  if (!words || !ctx.command.includes('git') || ctx.env.CLAUDE_ALLOW_BRANCH_SWITCH === '1' || words.includes(OPT_OUT)) {
    return undefined
  }
  for (const run of gitRuns(words)) {
    let directory = ctx.cwd
    for (let i = 0; i < run.gitIndex; i++) {
      if (words[i] === 'cd' && words[i + 1] !== undefined) {
        const target = expandUser(words[i + 1], ctx.home)
        directory = joinPath(directory, target)
      }
    }
    for (let i = run.gitIndex + 1; i < run.subIndex; i++) {
      if (words[i] === '-C' && words[i + 1] !== undefined) {
        directory = joinPath(directory, expandUser(words[i + 1], ctx.home))
      }
    }
    if ((await switches(ctx, run.sub, run.args, directory)) && !(await inLinkedWorktree(ctx, directory))) {
      return { note: WARNING }
    }
  }
  return undefined
}

export const register: Register = on => registerBash(on, [branchSwitchWarn])
