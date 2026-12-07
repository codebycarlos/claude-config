import type { Register } from 'claude-code'
import { guard, newMemo, runScripts } from './guard'

const SPEC = {
  name: 'slopcheck',
  description:
    "Checks a draft against the author's writing rules before it is sent: runs slopcheck (--for the destination) and the readability score, and returns every hit with its fix. Give the draft as text, or the path of a file holding it. A passing check is not the critic stamp.",
  inputSchema: {
    type: 'object',
    properties: {
      text: { type: 'string', description: 'The draft to check. Give this or file.' },
      file: { type: 'string', description: 'Absolute path of a file holding the draft. Give this or text.' },
      for: { type: 'string', description: 'Where the draft is headed: chat (default), slack, commit, pr, ticket, doc or notion.' },
    },
  },
  isDeferred: false,
}

export const register: Register = on => {
  let cwd: string | undefined
  const memo = newMemo()

  on('session.start', async ($, e, next) => {
    cwd = e.cwd
    await $.tool.register(SPEC)
    const stamps = await $.store.get('stamps')
    if (stamps === undefined) {
      await $.store.set('stamps', [])
    }

    return next(e)
  })

  on('tool.call', async ($, e, next) => {
    const reason = await guard($, e, cwd, memo)

    return reason ? { deny: reason } : next(e)
  }).catch(($, e, next) => next(e))

  on('tool.run', { tool: 'mcp__writing__slopcheck' }, async ($, e) => {
    const out = await runScripts($, e)

    return { result: { content: [{ type: 'text', text: out.text }], isError: out.isError } }
  }).catch(() => ({ deny: 'slopcheck: the check did not run.' }))
}
