// Detection for a turn that ends with the work still owed, ported from
// blocking-question-guard.py. Two shapes: an offer ("say the word", a question
// when the author gave an instruction) and a promise ("On to the 5/12 fixes").
// An unrun check and a hands-on ask with no "Tried:" line count too.

export type Event =
  | { kind: 'say'; text: string }
  | { kind: 'tool'; name: string; params: Record<string, unknown> }

const IMPERATIVE = /\b(?:add|update|change|fix|remove|delete|rename|move|make|write|draft|post|push|commit|run|create|edit|apply|replace|rewrite|reword|send|open|close|check|deploy|set|split|pull|put|use|get|address|rebase|restack|review|sort|finish|give|take|look|find|start|bring|include|ban)\b/i
const ASKS_FOR_ACTION = /\b(?:please|can you|could you|go ahead|go for it|do it|make sure|i want you to|yes please|ok cool so|get on with)\b/i
const ROLE_PROMPT = /^\s*You are (?:checking|reviewing|a|an|the)\b/
const CALLED_OFF = /\b(?:stop|leave it|leave that|forget (?:it|that)|later|hold (?:off|on)|don'?t (?:do|bother|touch)|never ?mind|park (?:it|that)|let (?:them|it|him|her) finish)\b/i
const OFFER = /(?:\bsay the word\b|\bwant me to\b|\bshall I\b|\bshould I\b|\bdo you want me\b|\bif you want(?:,| me| I)\b|\blet me know (?:if|whether|which|and)\b|\btell me (?:if|whether|which)\b|\bwhen you(?:'re| are) ready\b|\byour call\b|\bup to you\b|\bready when you are\b|(?:^|\s)go\?|\bsay (?:go|yes|which|so|if|when|what|the word)\b|\btell me and\b)/i
const UNFINISHED = /(?:\bstopped\b|\bpaused\b|\bhalted\b|\bblocked\b|\bstalled\b|\bleft (?:it|them|the)\b|\bhave not\b|\bhaven't\b|\bdid not\b|\bdidn't\b|\bresolved nothing\b|\bunresolved\b|\bnot resolved\b|\bthe rest\b|\bremaining\b|\bstill (?:to|owed|open|left)\b|\brather than (?:resolv|finish|do)|\bbefore I (?:can|could)\b|\bfinish the\b|\bwaiting on you\b)/i
const EXPLICIT_OFFER = /\bsay (?:the word|go|yes|so|when)\b[^.\n]{0,80}?\bI(?:'ll| will| can)\b|\blet me know\b[^.\n]{0,40}?\bI(?:'ll| will| can)\b|\bhappy to\b[^.\n]{0,40}?\bif you\b|\bI(?:'ll| will| can)\b[^.\n]{0,80}?\bif you (?:want|say|prefer|would like|give)\b/i
const SAY_THE_WORD = /\b(?:say|give me|send) the word\b|\bsay go\b|\bif you say (?:yes|so)\b|\bsay (?:yes|so)\b(?=[^.\n]{0,60}\bI(?:'ll| will| can)\b)|\bjust say(?: so| yes| when)?(?=\s*(?:[.!\n]|$))|\bgive me (?:the|a) (?:go-ahead|nod|green light)\b|\bon your (?:word|go|nod)\b/i
const INLINE_QUOTED = /`[^`\n]*`|"[^"\n]*"|“[^”\n]*”/g
const PROMISE = /(?:\bI(?:'ll| will| am going to|'m going to)\b|\bdoing (?:it|that|this|so) now\b|\bon to (?:the|that|those)\b|\bnext(?:,| I| up)\b|\bstarting (?:on|with) (?:the|that)\b|\bnow (?:the|for) the\b|\bback to the\b|\bpicking (?:that|it|this) up\b|\bcoming up\b|\bin a moment\b|\bmoving on to\b)/i
const CONDITIONAL = /\b(?:when|once|if|after|as soon as|unless|until|from now on|next time|in future|per request|going forward)\b/i
const RISKY = /(?:\bforce[- ]push|--force|\brewrit(?:e|es|ing) (?:the )?history|\bdelet(?:e|es|ing)\b|\bdrop(?:s|ping)?\b|\breset --hard|\bmerg(?:e|es|ing)\b|\bclos(?:e|es|ing) (?:the )?(?:pr|pull request|issue|ticket)|\bpost(?:s|ing)?\b|\bsend(?:s|ing)?\b|\bslack\b|\bemail\b|\bcomment on\b|\breply to\b|\bspend|\bcost|\bbill|£|\$|\btokens\b|\bpermission\b|\b(?:other|another) session\b|\bhalf-written\b|\bstill (?:running|working|live|open)\b|\bmid-flight\b|\bin progress\b|\buncommitted\b|\bleftover\b|\bstash)/i
const HANDS_ON_VERBS = 'click|open|relaunch|restart|sign in|log in|run'
const ASKS_HANDS_ON = new RegExp(`\\bneeds you\\b|\\bcan you (?:${HANDS_ON_VERBS})\\b|\\bplease (?:${HANDS_ON_VERBS})\\b`, 'i')
const BARE_IMPERATIVE_OPEN = new RegExp(`(?:^|[.!?]\\s+)(?:${HANDS_ON_VERBS})\\b\\s+(?:it|the)\\b`, 'gi')
const WAITING_ON_IT = /\bI(?:'ll| will| can)\b/i
const TRIED_LINE = /^Tried:/m
const FENCED = /```[\s\S]*?```/g
const UNCHECKED = /\b(?:I|we)(?:'ve| have)? ?(?:haven't|have not|didn't|did not|not)\s+(?:yet\s+)?(?:check|checked|verify|verified|test|tested|confirm|confirmed|measure|measured|tried|try|looked (?:at|into)|look (?:at|into))\b|\bnot (?:yet )?(?:been )?(?:checked|verified|tested|confirmed|measured)\b|\b(?:unverified|unchecked|untested)\b|\bstill (?:to|needs to) (?:check|verify|test|confirm)\b/gi
const CHECK_BLOCKED = /\b(?:can't|cannot|couldn't|could not|no access|without access|blocked|needs? (?:your|you to)|permission|would (?:cost|bill|spend)|budget)\b/i

const CHANGING_TOOLS = new Set(['Edit', 'Write', 'MultiEdit', 'NotebookEdit', 'Artifact', 'SendMessage', 'Agent'])
const CHANGING_BASH = /\b(?:git\s+(?:commit|push|merge|rebase|tag|checkout|switch|mv|rm|worktree)|gh\s+(?:pr|api|issue|release)|npm\s+publish|cp\b|mv\b|rm\b|tee\b|sed\s+-i|>\s*\S|>>\s*\S)/
const SCRATCH = />{1,2}\s*\S*(?:scratchpad|\/tmp\/)\S*/g

const sentenceAt = (text: string, index: number): string => {
  const start = Math.max(text.lastIndexOf('. ', index), text.lastIndexOf('\n', index))
  const ends = [text.indexOf('. ', index), text.indexOf('\n', index)].filter(e => e !== -1)
  return text.slice(start + 1, ends.length ? Math.min(...ends) : text.length).trim()
}

const stripQuoted = (text: string): string =>
  text.replace(FENCED, '').split('\n').filter(l => !l.trimStart().startsWith('>')).join('\n')

const uncheckedAdmission = (reply: string): string | undefined => {
  const stripped = stripQuoted(reply).replace(INLINE_QUOTED, '')
  for (const m of stripped.matchAll(UNCHECKED)) {
    const sentence = sentenceAt(stripped, m.index ?? 0)
    if (!CHECK_BLOCKED.test(sentence)) {
      return sentence
    }
  }
  return undefined
}

const handsOnAsk = (reply: string): boolean => {
  const stripped = stripQuoted(reply)
  if (ASKS_HANDS_ON.test(stripped)) {
    return true
  }
  for (const m of stripped.matchAll(BARE_IMPERATIVE_OPEN)) {
    const end = (m.index ?? 0) + m[0].length
    if (WAITING_ON_IT.test(stripped.slice(end, end + 100))) {
      return true
    }
  }
  return false
}

export const changes = (e: Event): boolean => {
  if (e.kind !== 'tool') {
    return false
  }
  if (CHANGING_TOOLS.has(e.name)) {
    return true
  }
  if (e.name !== 'Bash') {
    return false
  }
  return CHANGING_BASH.test(String(e.params.command ?? '').replace(SCRATCH, ''))
}

const isInstruction = (request: string): boolean => {
  if (ASKS_FOR_ACTION.test(request)) {
    return true
  }
  return request.split(/[.!?\n]+/).some(s => {
    const opening = s.trim().split(/\s+/).slice(0, 3).join(' ')
    return opening !== '' && IMPERATIVE.test(opening)
  })
}

const paragraphs = (text: string): string[] => text.trim().split(/\n\s*\n/).filter(p => p.trim())
const lastParagraph = (text: string): string => (paragraphs(text).at(-1) ?? '').trim()
const lastSentence = (text: string): string => {
  const paragraph = lastParagraph(text)
  const sentences = paragraph.split(/(?<=[.!?])\s+/).filter(s => s.trim())
  return (sentences.at(-1) ?? paragraph).trim()
}

const offerSentence = (reply: string, index: number, length: number): string => {
  let start = reply.lastIndexOf('\n\n', index)
  start = start === -1 ? 0 : start + 2
  const end = reply.indexOf('\n\n', index + length)
  return reply.slice(start, end !== -1 ? end : reply.length).trim()
}

const isOffer = (reply: string): boolean => reply.trimEnd().endsWith('?') || OFFER.test(lastParagraph(reply))
const isPromise = (reply: string): boolean => {
  const sentence = lastSentence(reply)
  return PROMISE.test(sentence) && !CONDITIONAL.test(sentence)
}
const asksRisky = (reply: string): boolean =>
  paragraphs(reply).some(p => p.trimEnd().endsWith('?') && RISKY.test(p))

/** The final reply when it ends on a promise with nothing changed after it. */
const unkeptPromise = (events: Event[]): string | undefined => {
  let owed: string | undefined
  for (const e of events) {
    if (e.kind === 'say') {
      if (isOffer(e.text)) {
        owed = undefined
      } else if (isPromise(e.text)) {
        owed = e.text
      } else {
        owed = undefined
      }
    } else if (changes(e)) {
      owed = undefined
    }
  }
  return owed
}

/** The reason to send the turn back, or undefined when the turn is fine. */
export const decide = (request: string, events: Event[], pending = false): string | undefined => {
  const replies = events.flatMap(e => (e.kind === 'say' ? [e.text] : []))
  if (!request || !replies.length) {
    return undefined
  }
  const last = replies.at(-1)!
  if (ROLE_PROMPT.test(request) || asksRisky(last) || CALLED_OFF.test(request)) {
    return undefined
  }
  if (handsOnAsk(last) && !TRIED_LINE.test(last)) {
    return 'This reply asks the author to do a hands-on step with no "Tried:" line saying what the session attempted first.'
  }
  const admitted = pending ? undefined : uncheckedAdmission(last)
  if (admitted) {
    return `This reply names a check it has not run: "${admitted.slice(0, 160)}" Run it now with the access you have, or say exactly what blocks it.`
  }
  const unquoted = stripQuoted(last).replace(INLINE_QUOTED, '')
  const handoff = SAY_THE_WORD.exec(unquoted)
  if (handoff) {
    const around = offerSentence(unquoted, handoff.index, handoff[0].length)
    if (!RISKY.test(around)) {
      return `This reply waits for a go-ahead on work it has already named: "${around.slice(0, 160)}" Take ownership and do it now, then say what you did. Ask first only where going ahead would be unsafe, or useless if the assumption is wrong.`
    }
  }
  const explicit = EXPLICIT_OFFER.exec(last)
  if (explicit && UNFINISHED.test(last)) {
    const around = offerSentence(last, explicit.index, explicit[0].length)
    if (!RISKY.test(around)) {
      return `This turn named work and handed the go-ahead back instead of doing it: "${around.slice(0, 160)}" Do it now and say what you did. Ask first only where going ahead would be unsafe, or useless if the assumption is wrong.`
    }
  }
  if (isOffer(last)) {
    if (isInstruction(request) && !events.some(changes) && !RISKY.test(lastParagraph(last))) {
      return 'This turn answered an instruction with an offer and changed nothing. Do the work now and say what you found. Ask first only where going ahead would be unsafe, or useless if the assumption is wrong.'
    }
    return undefined
  }
  if (pending) {
    return undefined
  }
  const owed = unkeptPromise(events)
  if (owed) {
    return `The turn ended on a promise: "${lastSentence(owed).slice(0, 160)}" Only a tool call keeps a turn going, so do that work now, in this turn.`
  }
  return undefined
}
