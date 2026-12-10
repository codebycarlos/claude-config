import type { Register } from 'claude-code'
import { register as subagentModelRewrite } from './subagent-model-rewrite/register'
import { register as blockingQuestionGuard } from './blocking-question-guard/register'
import { register as agentBriefGuard } from './agent-brief-guard/register'

export const register: Register = (on, options) => {
  subagentModelRewrite(on, options)
  blockingQuestionGuard(on, options)
  agentBriefGuard(on, options)
}
