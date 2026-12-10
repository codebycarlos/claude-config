import type { Register } from 'claude-code'
import {
  CLAUDE_ARGV, PROMPT, STATE_PATH, TIMEOUT_MS, eligible, groundedLines, note, plan, sha16, trim,
  type State,
} from './logic'

export const register: Register = on => {
  on('tool.call', { tool: ['Write', 'Edit'] }, async ($, e, next) => {
    const ran = await next(e)
    if (ran.deny !== undefined || ran.isError) {
      return ran
    }
    try {
      const path = String((e as { file_path?: string }).file_path ?? '')
      if (!eligible(path)) {
        return ran
      }
      const body = await $.fs.read(path)
      const home = (await $.env.get('HOME')) ?? ''
      const statePath = `${home}/${STATE_PATH}`
      let state: State = {}
      try {
        state = JSON.parse(await $.fs.read(statePath))
      } catch {}
      const digest = await sha16(body)
      const now = await $.clock.now()
      const decided = plan(body, state[path] ?? {}, digest, now)
      if (!decided.run) {
        return ran
      }
      const result = await $.process.run([...CLAUDE_ARGV], { stdin: PROMPT + body + '\n</text>', timeoutMs: TIMEOUT_MS })
      const lines = groundedLines(result.stdout, body)
      state[path] = { digest, count: decided.count + 1, last: now / 1000, lines }
      await $.fs.write(statePath, JSON.stringify(trim(state)))
      return lines.length ? { ...ran, context: [...(ran.context ?? []), note(path, lines)] } : ran
    } catch {
      return ran
    }
  })
}
