import type { Register } from 'claude-code'
import { ASK_TOOLS, decision } from './logic'

export const register: Register = on => {
  on('tool.check', { tool: ['Bash', 'Write', 'Edit', 'Artifact', ...ASK_TOOLS] }, async ($, e, next) => {
    const env = {
      home: (await $.env.get('HOME')) ?? '',
      cwd: await $.session.root(),
      real: async (path: string) => {
        const stat = await $.fs.stat(path, { resolve: true }).catch(() => undefined)
        return stat?.realPath
      },
    }
    const found = await decision(e.tool, (e.input ?? {}) as Record<string, unknown>, env)
    if (!found) {
      return next(e)
    }
    return { decision: found.kind, reason: found.reason }
  }).catch(($, e, next) => ({
    decision: 'deny' as const,
    reason: `${$.plugin.name}: the screen guard failed, so the call is refused.`,
  }))
}
