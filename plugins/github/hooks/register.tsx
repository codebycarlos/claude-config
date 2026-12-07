import type { Register } from 'claude-code'
import { register as bashCommandGuard } from './bash-command-guard/register'
import { register as bashCommandRewrite } from './bash-command-rewrite/register'

export const register: Register = on => {
  bashCommandGuard(on)
  bashCommandRewrite(on)
}
