import type { Register } from 'claude-code'
import { register as attributionEvidenceGuard } from './attribution-evidence-guard/register'
import { register as bashCommandGuard } from './bash-command-guard/register'
import { register as branchSwitchWarn } from './branch-switch-warn/register'
import { register as bashCommandRewrite } from './bash-command-rewrite/register'
import { register as gitPushGuard } from './git-push-guard/register'
import { register as githubWorkflowGuard } from './github-workflow-guard/register'
import { register as mergeWorktreeContext } from './merge-worktree-context/register'
import { register as prDescriptionContext } from './pr-description-context/register'
import { register as uncommittedWorkWarn } from './uncommitted-work-warn/register'

export const register: Register = on => {
  attributionEvidenceGuard(on)
  bashCommandGuard(on)
  bashCommandRewrite(on)
  branchSwitchWarn(on)
  githubWorkflowGuard(on)
  gitPushGuard(on)
  prDescriptionContext(on)
  mergeWorktreeContext(on)
  uncommittedWorkWarn(on)
}
