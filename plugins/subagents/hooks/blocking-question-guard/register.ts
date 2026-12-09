import type { Register } from 'claude-code'
import { decide, type Event } from './logic'

// The kinds of prompt that are the author's own. A plugin's follow-up, a task
// notification or a scheduled firing does not start a new ask.
const AUTHOR = new Set(['composer', 'bridge', 'sdk', 'unclassified'])

export const register: Register = on => {
  let request = ''
  let events: Event[] = []
  let fired = false

  on('prompt.submit', ($, e, next) => {
    if (AUTHOR.has(e.origin?.kind ?? 'unclassified') && !e.isMeta) {
      request = e.text
      events = []
      fired = false
    }
    return next(e)
  })

  on('tool.call', ($, e, next) => {
    if (e.agentId === undefined) {
      events.push({ kind: 'tool', name: e.tool, params: e as unknown as Record<string, unknown> })
    }
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    const out = await next(e)
    if (e.agentId !== undefined || e.reason !== 'answer' || fired || !e.answer.trim()) {
      return out
    }
    const pending = await $.agent
      .list()
      .then(list => list.some(a => a.status === 'pending' || a.status === 'running'))
      .catch(() => false)
    const reason = decide(request, [...events, { kind: 'say', text: e.answer.trim() }], pending)
    if (reason) {
      fired = true
      $.prompt.submit({ text: reason }).catch(() => undefined)
    }
    return out
  }).catch(($, e, next) => next(e))
}
