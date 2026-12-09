import type { Register } from 'claude-code'
import { register as bashCommandGuard } from './bash-command-guard/register'
import { register as bashCommandRewrite } from './bash-command-rewrite/register'
import { register as mergeWorktreeContext } from './merge-worktree-context/register'
import { register as prDescriptionContext } from './pr-description-context/register'
import { register as uncommittedWorkWarn } from './uncommitted-work-warn/register'

export const register: Register = on => {
  bashCommandGuard(on)
  bashCommandRewrite(on)
  prDescriptionContext(on)
  mergeWorktreeContext(on)
  uncommittedWorkWarn(on)
}
