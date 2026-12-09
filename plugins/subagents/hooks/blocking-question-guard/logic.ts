// Detection for a turn that ends with the work still owed, ported from
// blocking-question-guard.py. Two shapes: an offer ("say the word", a question
// when the author gave an instruction) and a promise ("On to the 5/12 fixes").
// An unrun check and a hands-on ask with no "Tried:" line count too.

export type Event =
  | { kind: 'say'; text: string }
  | { kind: 'tool'; name: string; params: Record<string, unknown> }

// Read-only verbs (check, look, find, review, open) are left out: "check the logs" asks for an answer.
const CHANGE_VERB = 'add|update|change|fix|remove|delete|rename|move|make|write|draft|post|push|commit|run|create|edit|apply|replace|rewrite|reword|send|close|deploy|set|split|pull|put|use|address|rebase|restack|finish|include|ban|revert|merge|install|implement|refactor|reply|amend|tidy|clean|trim|cut|drop'
const IMPERATIVE = new RegExp(`^(?:(?:ok(?:ay)?|cool|yes|yeah|and|then|now|also|so|please|just|right|next|no|nope|actually|wait|but|sorry)[,\\s]+)*(?:${CHANGE_VERB})\\b`, 'i')
const QUESTION_OPEN = /^(?:what|why|how|when|where|which|who|is|are|was|were|do|does|did|should|would|could|can|will|any|anything)\b/i
const ASKS_FOR_ACTION = new RegExp(`\\b(?:(?:can|could) you (?:please )?(?:${CHANGE_VERB})\\b|please (?!explain|analy[sz]e|tell|summari[sz]e|check|look|review|say|let me)|go ahead|go for it|do it|make sure|i want you to (?!understand|know)|yes please|ok cool so|get on with)`, 'i')
const READ_OPENING = /^(?:(?:ok|okay|so|right|now|and|please|can you|could you|can we|could we)\s+)*(?:analy[sz]e|review|explain|summari[sz]e|compare|diagnose|investigate|audit|assess|evaluate|list|show me|tell me|describe|walk me through|what|why|which|how|where|who|is there|are there|is it|is this|do you|does|did|should|would|could|any thoughts|thoughts)\b/i
const QUESTION_FORM = /\?\s*$|^(?:what|why|which|how|where|who|is|are|do|does|did|should|would|could|can)\b/i
const CHANGE_COMMAND = new RegExp(`^(?:(?:ok|okay|so|now|then|also|and|please|can you|could you)\\s+)*(?:${CHANGE_VERB}|go ahead|do it|go for it)\\b|(?:\\b(?:and|then|also)\\s+(?:then\\s+)?|,\\s*)(?:${CHANGE_VERB})\\b|\\b(?:go ahead|do it|go for it|make sure|(?:should|must) be|needs? to)\\b`, 'i')
const ROLE_PROMPT = /^\s*You are (?:checking|reviewing|a|an|the)\b/
const CALLED_OFF = /\b(?:stop|leave it|leave that|forget (?:it|that)|later|hold (?:off|on)|don'?t (?:do|bother|touch)|never ?mind|park (?:it|that)|let (?:them|it|him|her) finish|change nothing|reply with only|only (?:ask|reply|answer|respond))\b/i
const OFFER = /(?:\bsay the word\b|(?:^|[.!?]\s+)(?:shall|should) I\b|\bwant me to\b|\bdo you want me\b|\bif you want(?:,| me| I\b)|\blet me know (?:and I|if you(?:'d| would) (?:like|want) me)\b|\btell me and\b|\bready when you are\b|\bwhen you(?:'re| are) ready,? (?:say|I(?:'ll| will| can))\b|\b(?:your call|up to you)\b[^.\n]{0,40}\bI\b|(?:^|[.!?]\s+)go\?|\b(?:say|just say) (?:go|yes)\b|\bsay so\s*[.!]?\s*$)/i
const OFFER_NOISE = /^\s*(?:[-*+]\s|\d+[.)]\s|\/\/|#|\*\s)/
// A closing courtesy about finished work: cosmetic variants, feedback on the result, "anything else".
const COURTESY = /\b(?:different|another|alternative|other) (?:wording|phrasing|tone|version|format|layout|name|title)s?\b|\b(?:reword|rephrase|shorten|tighten|soften|tweak|adjust|trim|polish)\b|\bwording\b|\b(?:shorter|longer|softer|plainer|more detail)\b|\banything else\b|\bfurther (?:questions|changes)\b|\bhappy to (?:explain|clarify|expand|elaborate)\b|\bme to (?:explain|clarify|expand|elaborate)\b|\bif (?:it|that|this|anything) (?:works|looks|helps|breaks|fails|reads|is wrong|isn'?t right|doesn'?t)\b|\bif you (?:spot|see|notice|hit|find|disagree|have (?:any )?(?:questions|thoughts|feedback))\b|\bhow it (?:goes|looks|reads)\b/i
// A question that hands work back: wants, shalls, go-aheads and choices between ways to do it.
const OFFER_QUESTION = /\b(?:want me to|do you want|would you like|shall I|should I|can I go|may I|ok(?:ay)? (?:to|if I)|go(?: ahead)?|proceed|which (?:one |way |option |of )?[^?.\n]{0,40}(?:want|prefer|like)|how (?:do|would) you (?:want|like|prefer))\b[^?]*\?$/i
const CHOOSE_PROMPT = /\b(?:reply by number|answer by number|by number|which of these|which one|which (?:option|do you|of)|say which|pick (?:one|a number)|choose)\b|\d\s*(?:->|→)\s*(?:yes|no)/i
const NUMBERED_ITEM = /^\s*(?:\d+[.)]|\(\d+\))\s+\S/gm
const UNFINISHED = /(?:(?<!\bhad )\bstopped\b|\bpaused\b|\bhalted\b|\bstalled\b|(?:^|\n|[.!?]\s+|\bI(?:'m| am| was) |\bgot )blocked\b|\bleft [^.\n]{0,30}\bhalf\b|\bleft (?:it|them|the \w+) (?:undone|unfinished|incomplete|unpushed)\b|\b(?:did not|didn't|have not|haven't) (?:finish|complete|push)|\bresolved nothing\b|\bunresolved\b|\bnot resolved\b|\bthe rest (?:are|is|were) (?:still|not)\b|\bstill (?:to (?:do|be)|owed|open|left)\b|\brather than (?:resolv|finish|do)|\bbefore I (?:can|could)\b|\bwaiting on you\b)/i
const EXPLICIT_OFFER = /\bsay (?:the word|go|yes|so|when)\b[^.\n]{0,80}?\bI(?:'ll| will| can)\b|\blet me know\b[^.\n]{0,40}?\bI(?:'ll| will| can)\b|\bhappy to\b[^.\n]{0,40}?\bif you\b|\bI(?:'ll| will| can)\b[^.\n]{0,80}?\bif you (?:want|say|prefer|would like|give)\b/i
const SAY_THE_WORD = /\b(?:say|give me|send) the word\b|\bsay go\b|\bif you say (?:yes|so)\b|\bsay (?:yes|so)\b(?=[^.\n]{0,60}\bI(?:'ll| will| can)\b)|\bjust say(?: so| yes| when)?(?=\s*(?:[.!\n]|$))|\bgive me (?:the|a) (?:go-ahead|nod|green light)\b|(?<!\bwaiting )(?<!\bwaits )\bon your (?:word|go|nod)\b/i
const INLINE_QUOTED = /`[^`\n]*`|"[^"\n]*"|“[^”\n]*”/g
const PROMISE = /(?:\bI(?:'ll| will| am going to|'m going to)\b|\bdoing (?:it|that|this|so) now\b|\bon to (?:the|that|those)\b|\bnext(?:,| I| up)\b|\bstarting (?:on|with) (?:the|that)\b|\bnow (?:the|for) the\b|\bback to the\b|\bpicking (?:that|it|this) up\b|\bcoming up\b|\bin a moment\b|\bmoving on to\b|\bnext[.!]?$)/i
// A sentence that gives a reason or states how things are is a statement, not an owed action.
const REASONED = /\b(?:because|since|so that|which is why|that is why|as it|as they|given that)\b/i
const STATIVE_PROMISE = /\bI(?:'ll| will)\s+(?:then|keep|leave|stay|remain|be|not|never|note|mention|say|assume|treat|trust|defer to|go with|recommend)\b/i
// The promise follows a request the author has to answer first.
const AWAITS_AUTHOR = /\b(?:can you|grant|send me|give me|tell me|reply with|approve|paste|to continue)\b/i
const STATE_OF_THINGS = /\b(?:is|are|was|were|stays?|remains?|unchanged|works?|looks?|holds?|fits?|covers?|means?|shows?)\b/i
const STRONG_PROMISE = /\bI(?:'ll| will| am going to|'m going to)\b|\bdoing (?:it|that|this|so) now\b|\bpicking (?:that|it|this) up\b|\bin a moment\b/i
const WEAK_PROMISE = /(?:\bnext(?:,| I| up)\b|\bnext[.!]?$|\bnow (?:the|for) the\b|\bback to the\b|\bcoming up\b|\bon to (?:the|that|those)\b|\bmoving on to\b|\bstarting (?:on|with) (?:the|that)\b)/i
const CONDITIONAL = /\b(?:when|once|if|after|as soon as|unless|until|from now on|next time|in future|per request|going forward)\b/i
// Offers that guard something the author must confirm: history rewrites, deletes of real
// data, publishing, messages to other people, spend, permissions. Each term names the
// risky object so a code word ("merge sort", "design tokens", "cost function") stays quiet.
const RISKY = new RegExp([
  String.raw`\bforce[- ]push|--force|\brewrit(?:e|es|ing) (?:the )?history|\breset --hard`,
  String.raw`\bdelet(?:e|es|ing) (?:(?:the|all|every|these|those|old|stale|remote|local|that|this|a) )*(?:branch(?:es)?|files?|rows?|records?|data|tables?|columns?|db|database|bucket|accounts?|users?|backups?|worktrees?|tags?|volumes?|clusters?|namespaces?|secrets?|keys?|prod\w*)\b`,
  String.raw`\bdrop(?:s|ping)? (?:(?:the|a|that|this|old) )*(?:\w+ )?(?:columns?|tables?|databases?|indexes|index|collections?|schema|stash)\b`,
  String.raw`\b(?:remov|destroy|wip|purg|truncat)(?:e|es|ing) (?:(?:the|all|every|remote|prod\w*|old) )*(?:branch(?:es)?|worktrees?|databases?|rows?|data|accounts?|users?|tables?|bucket|backups?|production)\b|\btruncat(?:e|es|ing)\b|\brm -rf?\b|\bdestroy(?:s|ing)?\b`,
  String.raw`\boverwrit(?:e|es|ing)\b|\bclobber`,
  String.raw`\bmerg(?:e|es|ing) (?:(?:the|this|that|it|them) )?(?:prs?|pull|branch|stack|#\d+)|\bmerg(?:e|es|ing)(?: (?:it|them|this|that))?\s*(?:[.!?]|$)|\bmerg(?:e|es|ing)\b[^.\n]{0,24}\b(?:into|to) (?:main|master|develop|prod\w*)`,
  String.raw`\bclos(?:e|es|ing) (?:the )?(?:pr|pull request|issue|ticket)|\bready for review\b`,
  String.raw`\bdeploy(?:s|es|ing)? [^.\n]*\b(?:to|on|onto)\b|\b(?:publish|unpublish|promote)(?:s|es|ing)?\b|\brelease(?:s|ing)? (?:it|this|to)\b|\b(?:cut|tag|ship) (?:a |the )?release|\bship(?:s|ping)? (?:it|this|to)\b`,
  String.raw`\bpush(?:es|ing)? (?:it |this |them |that )?(?:to|onto) (?:main|master|prod\w*|origin/main|release)\b`,
  String.raw`\bprod(?:uction)?\b|\brevert(?:s|ing)? (?:the )?(?:merge|release|deploy)`,
  String.raw`\bpost(?:s|ing)?\b(?!-)(?= (?:it|this|that|them|these|those|the|a|my|to|on|in|as)\b)`,
  String.raw`\bsend(?:s|ing)?\b(?!-)(?! (?:me )?(?:the word|a go|back))|\bnotify|\bannounce|\bbroadcast|\bping (?:the )?(?:team|channel|everyone)`,
  String.raw`\bslack (?:message|channel|dm|thread|it|post|reply|update)|\b(?:in|to|on|via) slack\b|\bto #[\w-]+|#[\w-]+ channel`,
  String.raw`\be-?mail(?:s|ing)? (?:it|this|them|him|her|the|a|everyone|all)\b|\bsend\w* (?:an? |the )?e-?mail`,
  String.raw`\bcomment(?:ing)? on (?:the |this |that )?(?:\w+ )?(?:pr|pull|issue|ticket|thread|review|#\d+|[A-Z]+-\d+)\b`,
  String.raw`\breply(?:ing)? to (?:the |this |that )?(?:thread|comment|review|reviewer|coderabbit|pr|ticket|customer|email|#\d+)`,
  String.raw`\bspend(?:s|ing)?\b|\b(?:would|will|could|may|might) cost\b|\bcosts? (?:you|us|about|roughly|money|£|\d)|\bbill(?:ed|s)? (?:you|us|the|\d)|\bpaid\b|\bmetered\b|\b\d+ (?:api |model |paid )?calls\b|£|\$\d`,
  String.raw`\b(?:api|auth|access|secret|bearer) (?:keys?|tokens?)\b|\brotat(?:e|es|ing) (?:the )?(?:key|token|secret)`,
  String.raw`\b(?:change|grant|add|widen|allow|loosen|edit|update)\w* (?:the |a |your |any )?(?:\w+ )?permissions?\b|\bsettings\.json\b|\ballow ?list\b|\bpermission prompt`,
  String.raw`\b(?:other|another) session\b|\bhalf-written\b|\bstill (?:running|working|live|open)\b|\bmid-flight\b|\bin progress\b|\buncommitted\b|\bleftover\b|\bstash`,
].join('|'), 'i')
// Destructive commands stay in the text when stripQuoted drops code spans.
const RISKY_CODE = /--force(?:-with-lease)?\b|\breset --hard\b|\brm -rf?\b|\bDROP\s+(?:TABLE|COLUMN|DATABASE|INDEX)\b|\bDELETE FROM\b|\bTRUNCATE\b|\bgit clean\b|\bbranch -D\b|\bpush\b[^`\n]*\s-f\b/i
const risky = (text: string): boolean => RISKY.test(text) || RISKY_CODE.test(text)
const HANDS_ON_VERBS = 'click|open|relaunch|restart|sign in|log in|run'
const ASKS_HANDS_ON = new RegExp(`\\bneeds you to (?:${HANDS_ON_VERBS})\\b|\\bcan you (?:${HANDS_ON_VERBS})\\b|\\bplease (?:${HANDS_ON_VERBS})\\b`, 'i')
const BARE_IMPERATIVE_OPEN = new RegExp(`^(?:${HANDS_ON_VERBS})\\b\\s+(?:it|the)\\b`, 'i')
// The session says it will wait for, or resume after, the step. "I'll summarise" is not that.
const WAITING_ON_IT = /\bI(?:'ll| will| can)\s+(?:wait|continue|carry on|pick (?:it|this) up|resume|re-?check|re-?run|verify|proceed|go on|take it from there)\b/i
const NOT_AN_ASK = /^(?:to|if|when|once|before|after|for|whenever|in order to|so that)\b|\b(?:asked|told|said|says|wrote|reads|quotes|runbook|readme)\b/i
const LIST_ITEM = /^\s*(?:\d+[.)]|[-*•])\s+/
const TRIED_LINE = /^(?:Tried:|I (?:tried|took|ran|read|searched)\b)/m
const FENCED = /```[\s\S]*?```/g
const UNCHECKED_OWN = /\b(?:I|we)(?:'ve| have)? ?(?:haven't|have not|didn't|did not|never|not)\s+(?:yet\s+|actually\s+)?(?:check|checked|verify|verified|test|tested|confirm|confirmed|measure|measured|run|ran|read|looked (?:at|into)|look (?:at|into))\b|\b(?:I|we) still (?:need|have) to (?:check|verify|test|confirm)\b/gi
const UNCHECKED_FINDING = /\b(?:is|are|remains?|stays?|was|were)\s+(?:still\s+)?(?:unverified|unchecked|untested|not (?:yet )?(?:been )?(?:checked|verified|tested|confirmed|measured))\b/gi
// Sentences that mention a check without admitting one left unrun: a rule or phrase being
// discussed, someone else's code, a check judged unnecessary, a condition.
const NOT_AN_ADMISSION = /\*\*[^*\n]*\b(?:unchecked|unverified|untested)\b[^*\n]*\*\*|\b(?:again|never (?:say|write|use|claim)|must not|avoid|rule|ban(?:ned)?|phrase|wording|regex|pattern)\b|\b(?:out of scope|not needed|unnecessary|irrelevant|unrelated|no need|does(?:n't| not) matter)\b|^(?:if|unless|when)\b/i
const OTHERS_CODE = /\b(?:noted|reported|flagged|existing|legacy|upstream|third-party|vendor|old|original|their|his|her|already|before (?:my|this))\b/i
const CHECK_BLOCKED = /\b(?:can't|cannot|couldn't|could not|no access|without access|blocked|needs? (?:your|you to)|permission|would (?:cost|bill|spend)|budget|not set up|aren't set up|needs? (?:the|a|an) (?:running|real|live|app|build|merge))\b/i

const CHANGING_TOOLS = new Set(['Edit', 'Write', 'MultiEdit', 'NotebookEdit', 'Artifact', 'SendMessage', 'Agent'])
const CHANGING_BASH = /\b(?:git\s+(?:commit|push|merge|rebase|tag|checkout|switch|mv|rm|worktree)|gh\s+(?:pr|api|issue|release)|npm\s+publish|cp\b|mv\b|rm\b|tee\b|sed\s+-i|>\s*\S|>>\s*\S)/
const SCRATCH = />{1,2}\s*\S*(?:scratchpad|\/tmp\/)\S*/g

const sentenceAt = (text: string, index: number): string => {
  const start = Math.max(text.lastIndexOf('. ', index), text.lastIndexOf('\n', index))
  const ends = [text.indexOf('. ', index), text.indexOf('\n', index)].filter(e => e !== -1)
  return text.slice(start + 1, ends.length ? Math.min(...ends) : text.length).trim()
}

const TABLE_ROW = /^\s*\|.*\|\s*$/
const keepDestructive = (m: string): string => (RISKY_CODE.test(m) ? m : '')
// Strips fences, blockquotes, table rows, inline code and quoted spans once per reply; a destructive command stays.
export const stripQuoted = (text: string): string =>
  text
    .replace(FENCED, keepDestructive)
    .split('\n')
    .filter(l => !l.trimStart().startsWith('>') && !TABLE_ROW.test(l))
    .join('\n')
    .replace(INLINE_QUOTED, keepDestructive)
    .replace(/\n{3,}/g, '\n\n')
    .trim()

/** Takes a reply already run through stripQuoted. */
export const uncheckedAdmission = (stripped: string): string | undefined => {
  for (const [re, othersCode] of [[UNCHECKED_OWN, false], [UNCHECKED_FINDING, true]] as const) {
    for (const m of stripped.matchAll(re)) {
      const sentence = sentenceAt(stripped, m.index ?? 0)
      const nextSentence = stripped.slice(stripped.indexOf(sentence) + sentence.length).match(/^\.?\s*[^.\n]*\.?/)?.[0] ?? ''
      if (CHECK_BLOCKED.test(sentence + nextSentence) || NOT_AN_ADMISSION.test(sentence) || (othersCode && OTHERS_CODE.test(sentence))) {
        continue
      }
      return sentence
    }
  }
  return undefined
}

const handsOnAsk = (stripped: string): boolean => {
  const lines = stripped.split('\n').filter(l => !LIST_ITEM.test(l))
  const sentences = lines.flatMap(l => l.split(/(?<=[.!?])\s+/)).map(s => s.trim()).filter(Boolean)
  return sentences.some((sentence, i) => {
    if (NOT_AN_ASK.test(sentence)) {
      return false
    }
    if (ASKS_HANDS_ON.test(sentence)) {
      return true
    }
    const m = BARE_IMPERATIVE_OPEN.exec(sentence)
    if (!m) {
      return false
    }
    const after = [sentence.slice(m[0].length), ...sentences.slice(i + 1)].join(' ')
    return WAITING_ON_IT.test(after.slice(0, 100))
  })
}

// An MCP tool is mcp__<server>__<verb>[-or_more]. The first token that is a known read or
// write verb decides, so "get_suggested_edit" reads and "calendar-create-events" writes.
const MCP_WRITE_VERBS = new Set(['create', 'update', 'save', 'send', 'post', 'delete', 'write', 'upload', 'merge', 'publish', 'set', 'edit', 'add', 'apply', 'remove', 'move', 'restore', 'duplicate', 'forward', 'reply', 'label', 'unlabel', 'trash', 'untrash', 'mark', 'resolve', 'share', 'unshare', 'retire', 'stop', 'spawn', 'convert', 'generate', 'bulk', 'dismiss', 'rename', 'pause', 'activate', 'fill', 'certify', 'uncertify', 'submit', 'schedule', 'cancel', 'link', 'use', 'batch'])
const MCP_READ_VERBS = new Set(['get', 'list', 'search', 'fetch', 'read', 'query', 'view', 'download', 'whoami', 'find', 'display', 'describe', 'explain', 'recall', 'export', 'suggest', 'extract', 'authenticate', 'wait', 'run'])

const mcpWrites = (name: string): boolean => {
  const tool = name.split('__').slice(2).join('__')
  for (const token of tool.toLowerCase().split(/[_-]+/)) {
    if (MCP_WRITE_VERBS.has(token)) {
      return true
    }
    if (MCP_READ_VERBS.has(token)) {
      return false
    }
  }
  return false
}

export const changes = (e: Event): boolean => {
  if (e.kind !== 'tool') {
    return false
  }
  if (CHANGING_TOOLS.has(e.name) || e.name === 'Skill') {
    return true
  }
  if (e.name.startsWith('mcp__')) {
    return mcpWrites(e.name)
  }
  if (e.name !== 'Bash') {
    return false
  }
  return CHANGING_BASH.test(String(e.params.command ?? '').replace(SCRATCH, ''))
}

export const isInstruction = (request: string): boolean => {
  const text = stripQuoted(request)
  if (ASKS_FOR_ACTION.test(text)) {
    return true
  }
  return text
    .split(/(?<=[.!?])\s+|\n+/)
    .filter(l => !LOG_LINE.test(l))
    .some(sentence => {
      const t = sentence.trim()
      return t !== '' && !t.endsWith('?') && !QUESTION_OPEN.test(t) && t.split(/[,;:]\s+|\s+(?:and|then)\s+/).some(c => IMPERATIVE.test(c))
    })
}

/** A request for analysis, an opinion, an explanation or a list, with no change asked for. */
export const isReadOnlyRequest = (request: string): boolean => {
  const sentences = request.split(/(?<=[.!?])\s+|\n+/).map(s => s.trim()).filter(Boolean)
  const reads = sentences.some(s => READ_OPENING.test(s))
  const asksChange = sentences.some(s => !QUESTION_FORM.test(s) && CHANGE_COMMAND.test(s))
  return reads && !asksChange
}

const LEAD_APPROVAL = /^(?:\d+\s*(?:->|→|=>|:|-)\s*)?(?:yes|yep|yeah|yup|y|ok|okay|sure|go|go on|go ahead|do it|carry on|proceed|continue|sounds good|please do|fine|agreed|all of them|everything|all)\b[^?]{0,40}$|^\d+(?:\s*(?:,|and|&|\+)\s*(?:skip\s+)?\d+)*(?:\s+(?:and\s+)?skip\s+\d+)?\s*$|^\d+\s*(?:->|→|=>)\s*(?:yes|no|skip)\b/i
const URL_ONLY = /^\s*<?https?:\/\/\S+>?\s*$/
const PASTE_NOISE = [/<system-reminder>[\s\S]*?<\/system-reminder>/g, /<task-notification>[\s\S]*?<\/task-notification>/g, FENCED]
const LOG_LINE = /^\s*(?:at\s|\[?\d{4}-\d\d-\d\d|\d\d:\d\d:\d\d|at\s+\S+\s*\(|\s*(?:Error|TypeError|Warning|FAIL|PASS|ERROR|WARN|INFO|DEBUG)\b|\$ |>>?\s|\s*\d+\s*\|)/

/** The request the guard stores for an author message: an approval counts as an instruction, a lone
 *  URL as a look, and pasted reminders, fences and log lines are removed. */
export const requestFor = (text: string): string => {
  if (URL_ONLY.test(text)) {
    return `go ahead and look at ${text.trim()}`
  }
  let own = text
  for (const noise of PASTE_NOISE) {
    own = own.replace(noise, '')
  }
  own = own.split('\n').filter(l => !LOG_LINE.test(l)).join('\n').trim()
  return own && LEAD_APPROVAL.test(own) ? `go ahead: ${own}` : own
}

const paragraphs = (text: string): string[] => text.trim().split(/\n\s*\n/).filter(p => p.trim())
const lastParagraph = (text: string): string => (paragraphs(text).at(-1) ?? '').trim()
const lastSentence = (text: string): string => {
  const line = lastParagraph(text).split('\n').map(l => l.trim()).filter(Boolean).at(-1) ?? ''
  const plain = line
    .replace(/^(?:[-*+]|\d+[.)])\s+/, '')
    .replace(/\*\*([^*]*)\*\*/g, '$1')
    .replace(/\b(?:e\.g|i\.e|etc|vs)\./gi, m => m.replace('.', ''))
  const sentences = plain.split(/(?<=[.!?])\s+/).filter(s => s.trim())
  return (sentences.at(-1) ?? plain).trim()
}

const offerSentence = (reply: string, index: number, length: number): string => {
  let start = reply.lastIndexOf('\n\n', index)
  start = start === -1 ? 0 : start + 2
  const end = reply.indexOf('\n\n', index + length)
  return reply.slice(start, end !== -1 ? end : reply.length).trim()
}

/** A reply that closes on numbered options for the author to pick from: a request for a decision, not unstarted work. */
const isDecisionList = (stripped: string): boolean => {
  const ps = paragraphs(stripped)
  const items = ps.slice(-2).join('\n').match(NUMBERED_ITEM)?.length ?? 0
  const last = ps.at(-1) ?? ''
  return items >= 2 && (last.match(NUMBERED_ITEM) !== null || CHOOSE_PROMPT.test(last))
}

/** Takes a reply already run through stripQuoted. */
export const isOffer = (stripped: string): boolean => {
  const prose = lastParagraph(stripped.split('\n').filter(l => !OFFER_NOISE.test(l)).join('\n'))
  const sentences = prose.split(/(?<=[.!?])\s+|\n/).filter(s => s.trim())
  const last = sentences.at(-1) ?? ''
  if (last.endsWith('?') && OFFER_QUESTION.test(last) && !COURTESY.test(last)) {
    return true
  }
  return sentences.some(s => OFFER.test(s) && !COURTESY.test(s))
}
const isPromise = (stripped: string): boolean => {
  const sentence = lastSentence(stripped)
  if (!PROMISE.test(sentence) || AWAITS_AUTHOR.test(lastParagraph(stripped)) || CONDITIONAL.test(sentence) || REASONED.test(sentence) || STATIVE_PROMISE.test(sentence)) {
    return false
  }
  // "next", "coming up" and friends promise only when no statement of fact follows them.
  return STRONG_PROMISE.test(sentence) || (WEAK_PROMISE.test(sentence) && !STATE_OF_THINGS.test(sentence))
}
const asksRisky = (reply: string): boolean =>
  paragraphs(reply).some(p => p.trimEnd().endsWith('?') && risky(p))

/** The final reply when it ends on a promise with nothing changed after it. */
const unkeptPromise = (events: Event[]): string | undefined => {
  let owed: string | undefined
  for (const e of events) {
    if (e.kind === 'say') {
      const text = stripQuoted(e.text)
      owed = !isOffer(text) && isPromise(text) ? text : undefined
    } else if (changes(e)) {
      owed = undefined
    }
  }
  return owed
}

export type Verdict = { rule: string; reason: string }

/** The rule and one-line reason to send the turn back, or undefined when the turn is fine. */
export const decide = (request: string, events: Event[], pending = false): Verdict | undefined => {
  const replies = events.flatMap(e => (e.kind === 'say' ? [e.text] : []))
  if (!request || !replies.length) {
    return undefined
  }
  const last = stripQuoted(replies.at(-1)!)
  if (!last) {
    return undefined
  }
  if (ROLE_PROMPT.test(request) || asksRisky(last) || CALLED_OFF.test(request)) {
    return undefined
  }
  if (handsOnAsk(last) && !TRIED_LINE.test(last)) {
    return { rule: 'hands-on-no-tried', reason: 'This reply asks the author for a hands-on step with no "Tried:" line.' }
  }
  const admitted = pending ? undefined : uncheckedAdmission(last)
  const readOnly = isReadOnlyRequest(request)
  if (admitted) {
    return { rule: 'unrun-check', reason: `This reply names a check it has not run: "${admitted.slice(0, 120)}"` }
  }
  const handoff = readOnly ? null : SAY_THE_WORD.exec(last)
  if (handoff) {
    const around = offerSentence(last, handoff.index, handoff[0].length)
    if (!risky(around)) {
      return { rule: 'say-the-word', reason: `This reply waits for a go-ahead on work it named: "${around.slice(0, 120)}"` }
    }
  }
  const explicit = readOnly ? null : EXPLICIT_OFFER.exec(last)
  if (explicit && isInstruction(request)) {
    const around = offerSentence(last, explicit.index, explicit[0].length)
    // The unfinished work must sit in the offer's paragraph or the one just before it.
    const before = last.slice(0, last.indexOf(around)).trimEnd().split(/\n\s*\n/).at(-1) ?? ''
    if (UNFINISHED.test(`${before}\n\n${around}`) && !risky(around)) {
      return { rule: 'explicit-offer', reason: `This turn named work and handed the go-ahead back: "${around.slice(0, 120)}"` }
    }
  }
  if (isDecisionList(last)) {
    return undefined
  }
  if (isOffer(last)) {
    if (isInstruction(request) && !events.some(changes) && !risky(lastParagraph(last))) {
      return { rule: 'offer-on-instruction', reason: 'This turn answered an instruction with an offer and changed nothing.' }
    }
    return undefined
  }
  if (pending) {
    return undefined
  }
  const owed = unkeptPromise(events)
  if (owed) {
    return { rule: 'unkept-promise', reason: `The turn ended on a promise: "${lastSentence(owed).slice(0, 120)}"` }
  }
  return undefined
}
