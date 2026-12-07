export type Message = { role: 'user' | 'assistant'; text: string }
export type Reply = { text: string }

const SHELL_TAGS = [
  '<bash-input>',
  '<bash-stdout>',
  '<bash-stderr>',
  '<local-command',
  '<command-name>',
  '<command-message>',
  '<task-notification>',
  '[SYSTEM NOTIFICATION',
]

const FENCE = /^(`{4,})\s*\w*\s*$|^(```)(?:markdown|md)\s*$/

function isRealUserTurn(message: Message) {
  const body = message.text.trim()
  return message.role === 'user' && body !== '' && !SHELL_TAGS.some(tag => body.startsWith(tag))
}

export function replies(messages: readonly Message[]): Reply[] {
  const out: Reply[] = []
  let parts: string[] | undefined
  const flush = () => {
    if (parts !== undefined && parts.length > 0) {
      out.push({ text: parts.join('\n\n') })
    }
  }
  for (const message of messages) {
    if (isRealUserTurn(message)) {
      flush()
      parts = []
    } else if (message.role === 'assistant' && parts && message.text.trim() !== '') {
      parts.push(message.text.trim())
    }
  }
  flush()
  return out
}

export function fencedDraft(body: string): string | undefined {
  let found: string | undefined
  const lines = body.split('\n')
  let index = 0
  while (index < lines.length) {
    const opening = FENCE.exec((lines[index] ?? '').trim())
    if (!opening) {
      index += 1
      continue
    }
    const ticks = opening[1] ?? opening[2] ?? ''
    let close = index + 1
    while (close < lines.length && !new RegExp(`^${ticks}\`*\\s*$`).test((lines[close] ?? '').trim())) {
      close += 1
    }
    if (close < lines.length) {
      const inner = lines.slice(index + 1, close).join('\n').replace(/^\n+|\n+$/g, '')
      if (ticks.length > 3 || !inner.includes('```')) {
        found = inner
      }
    }
    index = close + 1
  }
  return found
}

export function hasQuote(body: string) {
  return body.split('\n').some(line => line.trimStart().startsWith('>')) || fencedDraft(body) !== undefined
}

export function quotedOnly(body: string): string | undefined {
  const lines = body.split('\n').filter(line => line.trimStart().startsWith('>'))
  if (lines.length === 0) {
    return fencedDraft(body)
  }
  const stripped = lines.map(line => {
    const rest = line.trimStart().slice(1)
    return rest.startsWith(' ') ? rest.slice(1) : rest
  })
  while (stripped.length > 0 && (stripped[0] ?? '').trim() === '') {
    stripped.shift()
  }
  while (stripped.length > 0 && (stripped[stripped.length - 1] ?? '').trim() === '') {
    stripped.pop()
  }
  return stripped.join('\n')
}

export type Pick = { draft: string } | { error: string }

export function pickDraft(messages: readonly Message[], back?: number): Pick {
  const found = replies(messages)
  if (found.length === 0) {
    return { error: 'no replies in this session yet' }
  }
  let reply: Reply
  if (back === undefined) {
    const wanted = found.filter(r => hasQuote(r.text))
    if (wanted.length === 0) {
      return { error: 'no draft found in this session (no blockquote, no ```` fence)' }
    }
    reply = wanted[wanted.length - 1] as Reply
  } else {
    if (back > found.length) {
      return { error: `only ${found.length} replies in this session` }
    }
    reply = found[found.length - back] as Reply
  }
  const draft = quotedOnly(reply.text)
  if (draft === undefined) {
    return { error: 'no draft in that reply: no blockquote and no ```` fence' }
  }
  return { draft }
}
