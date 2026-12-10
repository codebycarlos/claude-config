import type { Register } from 'claude-code'
import { guideText } from './guides'

const WATCH_ONLY = true
const REPORT_CAP = 'Report back in 100 words at most: done, blocked or a question.'
const OPUS_TYPE = /(^|:)opus-low-worker$/
const HAIKU_TYPE = /(^|:)haiku-worker$/
const HAS_CAP = /\b\d+\s*words?\b|word (limit|cap)/i

export const register: Register = on => {
  on('agent.spawn', async ($, e, next) => {
    if (e.subagentType === 'fork') {
      return next(e)
    }
    const isOpusType = OPUS_TYPE.test(e.subagentType ?? '')
    const isUnnamedOpus = e.model !== undefined && /opus/i.test(e.model) && !isOpusType
    if (isUnnamedOpus) {
      const message = `Opus is named only by the author or after a Sonnet run failed its check. Use the opus-low-worker agent type, or drop the model so the spawn runs on Sonnet.`
      if (!WATCH_ONLY) {
        return { deny: message }
      }
      $.ui.log(`subagent-model-rewrite (watch-only): would refuse: ${message}`)
    }
    const isHaikuType = HAIKU_TYPE.test(e.subagentType ?? '')
    const model = e.model ?? (isOpusType || isHaikuType ? undefined : 'sonnet')
    const prompt = HAS_CAP.test(e.prompt) ? e.prompt : `${e.prompt.trimEnd()}\n\n${REPORT_CAP}`
    const guides = await guideText($)
    return next({ ...e, model, prompt: guides === '' ? prompt : `${prompt}\n\n${guides}` })
  })
}
