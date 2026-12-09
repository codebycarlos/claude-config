import type { Register } from 'claude-code'
import { register as memoryGuard } from './memory-guard/register'
import { register as deployedConfigGuard } from './deployed-config-guard/register'

export const register: Register = (on, options) => {
  memoryGuard(on, options)
  deployedConfigGuard(on, options)
}
