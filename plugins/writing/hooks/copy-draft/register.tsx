import type { Register } from 'claude-code'
import { pickDraft } from './draft'

export const register: Register = on => {
  on('session.start', { isInteractive: true }, async ($, e, next) => {
    await $.command.register({
      name: 'copy-draft',
      description: 'Copy the last blockquoted or fenced draft from this session to the clipboard',
      argumentHint: '[--back N] [--print]',
    })
    return next(e)
  })

  on('command.run', { command: 'copy-draft' }, async ($, e) => {
    const tokens = e.args.split(/\s+/).filter(token => token !== '')
    const isPrint = tokens.includes('--print') || tokens.includes('-p')
    const flag = tokens.findIndex(token => token === '--back' || token === '-b')
    const back = flag === -1 ? undefined : Number(tokens[flag + 1])
    if (back !== undefined && !(Number.isInteger(back) && back >= 1)) {
      return { text: '--back must be 1 or more' }
    }
    const messages = await $.session.messages()
    if ('deny' in messages) {
      return { text: String(messages.deny) }
    }
    const picked = pickDraft(messages, back)
    if ('error' in picked) {
      return { text: picked.error }
    }
    if (isPrint) {
      return { text: picked.draft }
    }
    const copied = await $.ui.copy({ text: picked.draft })
    const words = picked.draft.split(/\s+/).filter(word => word !== '').length
    if (copied.isCopied) {
      return { text: `copied draft (${words} words, ${picked.draft.length} chars)` }
    }
    const argv = ['python3', `${$.plugin.root}/scripts/copy-reply.py`, '--draft']
    if (back !== undefined) {
      argv.push('--back', String(back))
    }
    const ran = await $.process.run(argv, { timeoutMs: 15000 }).catch(() => undefined)
    if (ran?.exitCode === 0) {
      return { text: `copied draft (${words} words, ${picked.draft.length} chars)` }
    }
    return { text: `couldn't copy (${copied.reason}), use --print instead` }
  })
}
