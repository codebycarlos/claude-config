import type { Register } from 'claude-code'

// Port of agent-brief-guard.py: no Agent spawn until the brief-a-subagent skill
// has loaded, by a Skill call that did not fail or a typed /brief-a-subagent.
// The writing-critic agent is exempt: other guards require it mid-task.

const SKILL_NAME = /(^|:)brief-a-subagent$/
const EXEMPT = /(^|:)writing-critic$/
const REASON = 'The brief-a-subagent skill is not loaded. Invoke it with the Skill tool, then spawn again.'

export const register: Register = on => {
  let loaded = false

  on('prompt.submit', { command: { name: SKILL_NAME } }, ($, e, next) => {
    loaded = true
    return next(e)
  })

  on('tool.call', { tool: 'Skill' }, async ($, e, next) => {
    const out = await next(e)
    const failed = out.deny !== undefined || out.isError === true || (out.result as { success?: boolean } | undefined)?.success === false
    if (!failed && SKILL_NAME.test(String(e.skill ?? ''))) {
      loaded = true
    }
    return out
  })

  on('tool.call', { tool: 'Agent' }, ($, e, next) => {
    if (loaded || EXEMPT.test(String(e.subagent_type ?? ''))) {
      return next(e)
    }
    return { deny: REASON }
  }).catch(($, e, next) => ({
    deny: `agent-brief-guard failed (${e instanceof Error ? e.message : String(e)}), so this spawn is held back. Load the brief-a-subagent skill and spawn again.`,
  }))
}
