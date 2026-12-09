const NOT_TICKETS = new Set([
  'UTF', 'SHA', 'ISO', 'GPT', 'COVID', 'MP', 'WCAG', 'AES', 'RSA', 'HTTP',
  'IPV', 'TLS', 'SSL', 'PEP', 'ES', 'ECMA', 'IEC', 'IEEE', 'BS', 'EN', 'PDF',
])
const KEY = /(?<![\w/#.-])([A-Z][A-Z0-9]{1,9})-(\d+)(?![\w-])/g
const TITLE_AFTER = /^(?:[ \t]*\([^)]{1,12}\))?[ \t]*:[ \t]+\S+[ \t]+\S/
const PROTECTED = /`[^`]*`|https?:\/\/\S+/g
const FENCE = /^\s*(```|~~~)/

const within = (span: number[], start: number, end: number) => {
  const isInside = span[0] <= start && end <= span[1]
  return isInside
}

export function bareKeys(text: string): string[] {
  const found = new Set<string>()
  let inFence = false
  for (const line of text.split('\n')) {
    if (FENCE.test(line)) {
      inFence = !inFence
      continue
    }
    const isSkipped = inFence || line.trimStart().startsWith('>')
    if (isSkipped) {
      continue
    }
    const spans = [...line.matchAll(PROTECTED)].map(m => [m.index!, m.index! + m[0].length])
    for (const m of line.matchAll(KEY)) {
      if (NOT_TICKETS.has(m[1])) {
        continue
      }
      const start = m.index!
      const end = start + m[0].length
      if (spans.some(span => within(span, start, end))) {
        continue
      }
      let rest = line.slice(end)
      if (rest.startsWith(']')) {
        rest = rest.slice(1)
      }
      if (TITLE_AFTER.test(rest)) {
        continue
      }
      found.add(m[0])
    }
  }
  return [...found].sort()
}

export function followUp(keys: string[]): string {
  return (
    `Your last reply names a ticket key with no title: ${keys.join(', ')}. Write it again with each one ` +
    "as 'KEY: title', for example 'ABC-123: the login times out'. Look up any title you do not have."
  )
}
