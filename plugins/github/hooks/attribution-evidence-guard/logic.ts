// Detection for a reply that says what a colleague said on a pull request
// without showing it, ported from attribution-evidence-guard.py.
//
// "He argued for exactly that bound on #101" reads as a fact, and the author
// acts on it. When the thread says the opposite, nothing in the reply lets him
// see that before he does. So a sentence putting a position on a named person
// (or CodeRabbit) on a pull request has to carry, in the same paragraph or the
// two after it, a link to the comment itself and the comment's exact words as a
// quote. A summary of the thread is not enough, since the summary is what goes
// wrong.
//
// Names come from the reviewer profiles' headings and the GitHub login map in
// memory, so no name is written here.

const VERB = new RegExp(
  '\\b(?:argued|said|asked(?: for)?|pushed (?:back|for)|wanted|suggested|objected|raised|rejected|' +
    'agreed|insisted|turned (?:it |that )?down|wrote|commented|requested|proposed|preferred|disagreed|' +
    'flagged|called (?:it|for))\\b',
  'i',
)
const PR_REF = /(?<![\w/])#\d{3,}\b|\/pull\/\d+/
const PRONOUN = /\b(?:he|she|they)\b/i
const COMMENT_LINK = /#(?:discussion_r|issuecomment-|pullrequestreview-)\d+/
const QUOTE = /^\s*>\s*\S|["“][^"”\n]{20,}["”]/m
const QUOTE_AT_START = /^(?:\s*>\s*\S|["“][^"”\n]{20,}["”])/
const SENTENCE = /(?<=[.!?])\s+(?=[A-Z*`\[])/

export const DEFAULT_PEOPLE = ['CodeRabbit']

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

const stripCode = (text: string) => text.replace(/(`{3,}|~{3,})[\s\S]*?\1/g, '')

export function unbacked(reply: string, people: Iterable<string>): string[] {
  const names = [...people].sort()
  const person = names.length ? new RegExp('\\b(?:' + names.map(escape).join('|') + ')\\b') : undefined
  const blocks = stripCode(reply)
    .split(/\n\s*\n/)
    .filter(b => b.trim())
  const misses: string[] = []
  blocks.forEach((block, i) => {
    const nearby = blocks.slice(i, i + 3).join('\n')
    if (COMMENT_LINK.test(nearby) && QUOTE.test(nearby)) {
      return
    }
    for (const sentence of block.split(SENTENCE)) {
      if (QUOTE_AT_START.test(sentence)) {
        continue
      }
      if (!(VERB.test(sentence) && PR_REF.test(sentence))) {
        continue
      }
      if ((person && person.test(sentence)) || PRONOUN.test(sentence)) {
        misses.push(sentence.trim().slice(0, 160))
      }
    }
  })
  return misses
}

export function followUp(miss: string): string {
  return (
    'Your last reply says what someone said on a pull request without the comment itself: ' +
    `"${miss}". Fetch the whole thread, then write the reply again with the comment's link and its ` +
    'exact words as a quote, or drop the claim.'
  )
}

// First line of a reviewer profile: "# Name ...".
export function headingName(text: string): string | undefined {
  return /^#\s+(\S+)/.exec(text.split('\n')[0] ?? '')?.[1]
}

// Names from the GitHub login map: "login = Full Name (...)".
export function mapNames(text: string): string[] {
  const found: string[] = []
  for (const m of text.matchAll(/=\s+([A-Z][^,(\n]+?)(?=\s*(?:\(|,|$))/gm)) {
    for (const part of m[1].split(/\s+/)) {
      if (/^[A-Z]/.test(part)) {
        found.push(part.replace(/"/g, ''))
      }
    }
  }
  return found
}
