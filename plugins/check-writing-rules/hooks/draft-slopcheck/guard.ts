// Refuses a reply whose copy-paste drafts carry a confirmed slopcheck hit.
// A draft is a fenced block opened by four or more backticks, or a run of
// blockquote lines. Prose and triple-backtick code blocks are never checked.
const OPEN = /^[ \t]*(`{4,})[^`]*$/
const QUOTE = /^[ \t]{0,3}>[ \t]?(.*)$/
const RUN_TIMEOUT_MS = 15000

type Draft = { text: string; fenced: boolean }

function scan(text: string): Draft[] {
  const found: Draft[] = []
  let body: string[] | undefined
  let ticks = 0
  let quote: string[] | undefined
  for (const line of text.split(/\r?\n/)) {
    if (body === undefined) {
      const q = QUOTE.exec(line)
      if (q) {
        quote = [...(quote ?? []), q[1]]
        continue
      }
      if (quote) {
        found.push({ text: quote.join('\n'), fenced: false })
        quote = undefined
      }
      const m = OPEN.exec(line)
      if (m) {
        body = []
        ticks = m[1].length
      }
    } else if (new RegExp('^[ \\t]*`{' + ticks + ',}[ \\t]*$').test(line)) {
      found.push({ text: body.join('\n'), fenced: true })
      body = undefined
    } else {
      body.push(line)
    }
  }
  const hasOpenBody = body !== undefined && body.length > 0
  if (hasOpenBody) found.push({ text: body!.join('\n'), fenced: true })
  if (quote) found.push({ text: quote.join('\n'), fenced: false })
  return found
}

export function drafts(text: string): string[] {
  return scan(text).map(d => d.text)
}

function unstamped(count: number): string {
  const subject = count === 1 ? 'A draft in a four-backtick fence has' : count + ' drafts in four-backtick fences have'
  return (
    subject +
    ' no critic stamp. Write each to a file, send it to the writing-critic agent with the path, ' +
    'and put the text it hands back in the reply unchanged: it stamps what it passes, and any edit after that needs another pass.'
  )
}

async function stampedDigests($: any): Promise<Set<string> | undefined> {
  const skip = await $.env.get('CLAUDE_SKIP_WRITING_CHECKS').catch(() => undefined)
  if (skip === '1') return undefined
  const stamps = await $.store.get('stamps').catch(() => undefined)
  if (!Array.isArray(stamps)) return undefined
  const digests = stamps.map((entry: { digest?: string }) => entry?.digest)
  return new Set(digests.filter((d: unknown): d is string => typeof d === 'string'))
}

function digestsOf(out: any): string[] {
  return Array.isArray(out?.digests) ? out.digests : []
}

export async function draftSlopcheckVerdict($: any, answer: string): Promise<string | undefined> {
  const blocks = scan(answer)
  const problems: string[] = []
  let missing = 0
  let stamped: Set<string> | undefined
  let looked = false
  for (const block of blocks) {
    const script = $.plugin.root + '/hooks/lib/slopcheck-confirmed.py'
    const ran = await $.process
      .run(['python3', '-S', script], { stdin: JSON.stringify({ label: 'A draft', text: block.text, raw: block.text, dest: null }), timeoutMs: RUN_TIMEOUT_MS })
      .catch(() => undefined)
    if (!ran || ran.exitCode !== 0) return undefined
    try {
      const out = JSON.parse(ran.stdout)
      if (typeof out?.problem === 'string' && out.problem) problems.push(out.problem)
      const digests = block.fenced ? digestsOf(out) : []
      const needsLookup = digests.length > 0 && !looked
      if (needsLookup) {
        stamped = await stampedDigests($)
        looked = true
      }
      const isUnstamped = digests.length > 0 && stamped !== undefined && !digests.some(d => stamped!.has(d))
      if (isUnstamped) missing++
    } catch {
      return undefined
    }
  }
  if (problems.length === 0) return missing === 0 ? undefined : unstamped(missing)
  return problems.join(' ') + ' Fix the draft and send the whole reply again.'
}
