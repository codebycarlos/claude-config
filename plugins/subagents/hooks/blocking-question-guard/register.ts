import type { Register } from 'claude-code'
import { decide, requestFor, type Event } from './logic'

const AUTHOR = new Set(['composer', 'bridge', 'sdk', 'slack-ping', 'unclassified'])
const META_MARKERS = ['<system-reminder', '<command-name', '<local-command', 'hook success', '[Request interrupted', 'Stop hook feedback', 'SLOPCHECK', '<task-notification>', '<cross-session-message', 'Base directory for this skill']

export const isAuthorPrompt = (e: { origin?: { kind: string }; isMeta?: true; text?: string }): boolean =>
  AUTHOR.has(e.origin?.kind ?? 'unclassified') && !e.isMeta && !META_MARKERS.some(m => (e.text ?? '').includes(m))

const MAX_FIRINGS = 3
const WINDOW = 10

export const register: Register = on => {
  let turn = 0
  let firedAt: number[] = []
  let muted = false
  let request = ''
  let events: Event[] = []
  let fired = false
  let authorTurn = false

  on('prompt.submit', ($, e, next) => {
    if (isAuthorPrompt(e)) {
      request = requestFor(e.text)
      events = []
      fired = false
      authorTurn = true
    } else if (e.turnId === undefined) {
      authorTurn = false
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
    const isAuthorAnswer = authorTurn && e.agentId === undefined && e.reason === 'answer' && !e.isAborted
    const skip = !isAuthorAnswer || fired || muted || !e.answer.trim()
    if (skip) {
      return out
    }
    const switchedOff = (await $.env.get('BLOCKING_QUESTION_GUARD')) === 'off'
    if (switchedOff) {
      return out
    }
    turn++
    const pending = await $.agent
      .list()
      .then(list => list.some(a => a.status === 'pending' || a.status === 'running' || a.status === 'waiting'))
      .catch(() => false)
    const verdict = decide(request, [...events, { kind: 'say', text: e.answer.trim() }], pending)
    if (verdict) {
      fired = true
      firedAt = [...firedAt.filter(t => turn - t < WINDOW), turn]
      $.ui.log(`blocking-question-guard: ${verdict.rule}: ${verdict.reason}`)
      if (firedAt.length >= MAX_FIRINGS) {
        muted = true
        $.ui.log(`blocking-question-guard: muted for the session after ${MAX_FIRINGS} firings in ${WINDOW} turns`)
      }
      $.ui.toast(verdict.reason)
      $.prompt.submit({ text: verdict.reason }).catch(() => undefined)
    }
    return out
  }).catch(($, e, next) => next(e))
}
