import type { Register } from 'claude-code'
import { bareKeys, followUp } from './logic'

export const register: Register = on => {
  let answeringFollowUp = false

  on('turn.complete', { reason: 'answer' }, async ($, e, next) => {
    const out = await next(e)
    const isMainAnswer = e.agentId === undefined && e.reason === 'answer'
    if (!isMainAnswer) {
      return out
    }
    if (answeringFollowUp) {
      answeringFollowUp = false
      return out
    }
    const keys = bareKeys(e.answer)
    if (keys.length) {
      answeringFollowUp = true
      $.prompt.submit({ text: followUp(keys) }).catch(() => undefined)
    }
    return out
  }).catch(($, e, next) => next(e))
}
