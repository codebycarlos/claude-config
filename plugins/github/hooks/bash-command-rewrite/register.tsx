import type { Register } from 'claude-code'
import { registerBash } from '../bash-command-common/context'
import { globQuoteRewrite, targetRewrite } from './lib/rules'

export const register: Register = on => registerBash(on, [globQuoteRewrite, targetRewrite])
