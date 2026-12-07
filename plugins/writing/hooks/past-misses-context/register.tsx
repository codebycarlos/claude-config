import type { Register } from 'claude-code'
import { matched } from './phrases'

const LEDGER = '/.claude/lib/miss-ledger.py'

export const register: Register = (on, options) => {
  on('prompt.submit', async ($, e, next) => {
    const isTyped = !e.isMeta && !e.command
    const names = isTyped ? matched(e.text) : []
    if (names.length === 0) {
      return next(e)
    }
    let repeats = ''
    try {
      const home = (await $.env.get('HOME')) ?? ''
      const run = await $.process.run(['python3', home + LEDGER, 'repeats'], { timeoutMs: 10000 })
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
