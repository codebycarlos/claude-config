import type { Register } from 'claude-code'
import { register as subagentModelRewrite } from './subagent-model-rewrite/register'

export const register: Register = (on, options) => {
  subagentModelRewrite(on, options)
}
