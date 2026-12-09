import type { Register } from 'claude-code'
import { memoryNote } from './logic'

const TOOLS = ['Write', 'Edit', 'MultiEdit', 'REPL', 'Bash']

/** Warns, never blocks: adds the memory guide to the result of a memory write. */
export const register: Register = on => {
  on('tool.call', async ($, e, next) => {
    const tool = e.tool as string
    if (!TOOLS.includes(tool)) return next(e)
    let note: string | undefined
    try {
      const input = e as unknown as Record<string, any>
      const quick = JSON.stringify(input)
      if (quick.includes('memory')) {
        const guide = await $.fs.read(`${$.plugin.root}/REMEMBERING.md`)
        note = memoryNote(tool, input, guide)
      }
    } catch {}
    const ran: any = await next(e)
    if (!note || ran.deny !== undefined) return ran
    return { ...ran, context: [...(ran.context ?? []), note] }
  })
}
