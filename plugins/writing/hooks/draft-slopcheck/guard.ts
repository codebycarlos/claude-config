// Refuses a reply whose copy-paste drafts carry a confirmed slopcheck hit.
// A draft is a fenced block opened by four or more backticks. Prose and
// triple-backtick blocks outside a draft are never checked.
const OPEN = /^[ \t]*(`{4,})[^`]*$/
const RUN_TIMEOUT_MS = 15000

export function drafts(text: string): string[] {
  const found: string[] = []
  let body: string[] | undefined
  let ticks = 0
  for (const line of text.split(/\r?\n/)) {
    if (body === undefined) {
      const m = OPEN.exec(line)
      if (m) {
        body = []
        ticks = m[1].length
      }
    } else if (new RegExp('^[ \\t]*`{' + ticks + ',}[ \\t]*$').test(line)) {
      found.push(body.join('\n'))
      body = undefined
    } else {
      body.push(line)
    }
  }
  if (body && body.length) found.push(body.join('\n'))
  return found
}

export async function draftSlopcheckVerdict($: any, answer: string): Promise<string | undefined> {
  const blocks = drafts(answer)
  const problems: string[] = []
  for (const block of blocks) {
    const script = $.plugin.root + '/hooks/lib/slopcheck-confirmed.py'
    const ran = await $.process
      .run(['python3', '-S', script], { stdin: JSON.stringify({ label: 'A draft', text: block, raw: block, dest: null }), timeoutMs: RUN_TIMEOUT_MS })
      .catch(() => undefined)
    if (!ran || ran.exitCode !== 0) return undefined
    try {
      const out = JSON.parse(ran.stdout)
      if (typeof out?.problem === 'string' && out.problem) problems.push(out.problem)
    } catch {
      return undefined
    }
  }
  if (problems.length === 0) return undefined
  return problems.join(' ') + ' Fix the draft and send the whole reply again.'
}
