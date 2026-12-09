import type { Register } from 'claude-code'
import { registerBash } from '../bash-command-common/context'
import { branchGuard, identityGuard, targetGuard } from './lib/gitrules'
import { commitGuard } from './lib/git'
import { checkStatusGuard, globQuoteGuard, keystrokeGuard, killScopeGuard, prThreadGuard, slopcheckTruncationGuard, testRunGuard } from './lib/misc'
import { eslintPushGuard, knipDeltaGuard, whyThisChangeGuard } from './lib/push'
import type { Check } from '../bash-command-common/types'

const CHECKS: Check[] = [
  globQuoteGuard,
  targetGuard,
  commitGuard,
  branchGuard,
  identityGuard,
  checkStatusGuard,
  testRunGuard,
  keystrokeGuard,
  killScopeGuard,
  prThreadGuard,
  slopcheckTruncationGuard,
  eslintPushGuard,
  whyThisChangeGuard,
  knipDeltaGuard,
]

export const register: Register = on => registerBash(on, CHECKS)
