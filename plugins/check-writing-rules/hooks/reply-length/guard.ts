// Word budgets per surface, and the multiple past which a reply goes back for a rewrite.
export const BUDGETS: Record<string, number> = { slack: 105, review: 120, chat: 195, pr: 650, ticket: 195, doc: 1560 }
export const DEFAULT_SURFACE = 'chat'
export const BLOCK_OVER_BUDGET = 2.5
export const BLOCK_OVER_TURN_BUDGET = 3
// A chat reply to the author is never sent back.
export const UNBLOCKED_SURFACES = new Set(['chat'])

const ASK_FOR_COPY = String.raw`\b(draft|write|post|send|reply|respond|message|compose|prepare|rewrite|tidy|word)\w*\b[^.?!\n]{0,60}`
const SURFACE_HINTS: [string, RegExp][] = [
  ['slack', new RegExp(ASK_FOR_COPY + String.raw`(\bslack\b|\bdm\b|#[a-z][a-z0-9-]{2,})`)],
  ['doc', /\bnotion\b|\bdoc(ument|s)?\b|write.?up|runbook|readme|research/],
  ['ticket', new RegExp(ASK_FOR_COPY + String.raw`(\bticket\b|\blinear\b|\bissue\b|acceptance criteria|test plan)`)],
  ['pr', new RegExp(ASK_FOR_COPY + String.raw`(\bpr\b|pull request|\bcommit\b|release note)`)],
  ['review', /review comment|reply to (the )?(reviewer|comment)|inline comment/],
]

// A user-role message carrying one of these is the harness or a guard talking, not the author.
export const META_MARKERS = ['<system-reminder', '<command-name', '<local-command', 'hook success', '[Request interrupted']
export const GUARD_PREFIX = 'The author has not seen your last reply'

export function surfaceFor(prompt: string | undefined): string {
  const text = (prompt ?? '').toLowerCase().slice(0, 400)
  for (const [name, pattern] of SURFACE_HINTS) {
    if (pattern.test(text)) return name
  }
  return DEFAULT_SURFACE
}

// Drop fenced blocks and quoted drafts so only prose is counted.
export function stripCodeBlocks(text: string): string {
  return text.replace(/^[ \t]*(`{3,}|~{3,}).*?^[ \t]*\1[ \t]*$/gms, '').replace(/^[ \t]*>.*$/gm, '')
}

export const wordCount = (text: string): number => stripCodeBlocks(text).split(/\s+/).filter(Boolean).length

export type Message = { role: string; text?: string }

const isGenuine = (text: string) => !META_MARKERS.some(m => text.includes(m)) && !text.includes(GUARD_PREFIX)

// The author's latest real request, and the words of every reply since it.
export function turnContext(messages: readonly Message[]): { ask: string; priorWords: number } {
  let ask = ''
  let priorWords = 0
  for (const m of messages) {
    const text = (m.text ?? '').trim()
    if (m.role === 'assistant') {
      priorWords += wordCount(text)
    } else if (text && isGenuine(text)) {
      ask = text
      priorWords = 0
    }
  }
  return { ask, priorWords }
}

// What the next attempt is told, or undefined when the reply passes.
export function lengthVerdict(answer: string, messages: readonly Message[]): string | undefined {
  const { ask, priorWords } = turnContext(messages)
  const surface = surfaceFor(ask)
  if (UNBLOCKED_SURFACES.has(surface)) return undefined
  const budget = BUDGETS[surface]!
  const words = wordCount(answer)
  if (words === 0) return undefined
  if (words > budget * BLOCK_OVER_BUDGET) {
    return `LENGTH ${words} words against the ${budget}-word ${surface} budget. Send it again, shorter. CUT about ${words - budget} words.`
  }
  const turnBudget = budget * BLOCK_OVER_TURN_BUDGET
  const whole = priorWords + words
  if (whole > turnBudget) {
    return `LENGTH ${whole} words across this whole turn, against the ${turnBudget}-word ${surface} turn budget. Send the whole answer again as one shorter reply.`
  }
  return undefined
}
