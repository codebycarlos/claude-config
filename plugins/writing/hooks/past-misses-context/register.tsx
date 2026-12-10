import type { Register } from 'claude-code'
import { matched } from './phrases'

const LEDGER = '/hooks/lib/miss-ledger.py'

export const register: Register = (on, options) => {
  on('prompt.submit', async ($, e, next) => {
    const isTyped = !e.isMeta && !e.command && e.origin?.kind === 'composer' && !/^The .{1,40} plugin sent a message:/.test(e.text)
    const names = isTyped ? matched(e.text) : []
    if (names.length === 0) {
      return next(e)
    }
    let repeats = ''
    try {
      const run = await $.process.run(['python3', $.plugin.root + LEDGER, 'repeats'], { timeoutMs: 10000 })
      repeats = run.stdout.trim()
    } catch {}
    const note = [
      `The author may be correcting or rejecting your work (matched: ${names.join(', ')}). Load the learn-from-misses skill and follow it.`,
      repeats ? `Miss ledger repeats:\n${repeats}` : '',
    ]
      .filter(Boolean)
      .join('\n\n')
    return next({ ...e, context: [...(e.context ?? []), note] })
  })
}
