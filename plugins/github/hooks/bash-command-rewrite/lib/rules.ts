import { globPlan } from '../../bash-command-common/glob'
import { targetPlan } from '../../bash-command-common/target'
import type { Check } from '../../bash-command-common/types'

export const globQuoteRewrite: Check = ctx => {
  const plan = globPlan(ctx.command)
  return plan && 'rewrite' in plan ? plan : undefined
}

export const targetRewrite: Check = ctx => {
  const plan = targetPlan(ctx)
  return plan && 'rewrite' in plan ? plan : undefined
}
