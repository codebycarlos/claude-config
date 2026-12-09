import type { Register } from 'claude-code'
import { register as screenGuard } from './screen-guard/register'

export const register: Register = (on, options) => {
  screenGuard(on, options)
}
