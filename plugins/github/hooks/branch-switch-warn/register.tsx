import type { Register } from 'claude-code'
import { registerBash } from '../bash-command-common/context'
import { expandUser, gitRuns, joinPath } from '../bash-command-common/shell'
import type { Check, Ctx } from '../bash-command-common/types'

export const WARNING = "The main checkout stays on main unless the user says otherwise. Use a git worktree for another branch."

const OPT_OUT = 'CLAUDE_ALLOW_BRANCH_SWITCH=1'

const MAIN_BRANCHES = ['main', 'master']

async function leavesMain(ctx: Ctx, sub: string, args: string[], directory: string): Promise<boolean> {
  if (sub !== 'switch' && sub !== 'checkout') {
    return false
  }
  if (sub === 'checkout' && (args.includes('--') || args.includes('-p') || args.includes('--patch'))) {
    return false
  }
  if (args.some(a => ['-b', '-B', '-c', '-C', '--create', '--force-create', '--detach', '-d', '--orphan'].includes(a))) {
    return true
  }
  const target = args.find(a => a === '-' || !a.startsWith('-'))
  if (target === undefined) {
    return false
  }
  if (MAIN_BRANCHES.includes(target)) {
    return false
  }
  if (sub === 'checkout' && (await ctx.exists(joinPath(directory, expandUser(target, ctx.home))))) {
    return false
  }
  return true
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
    if ((await leavesMain(ctx, run.sub, run.args, directory)) && !(await inLinkedWorktree(ctx, directory))) {
      return { note: WARNING }
    }
  }
  return undefined
}

export const register: Register = on => registerBash(on, [branchSwitchWarn])
