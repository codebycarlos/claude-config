import { shlexSplit } from './shlex'

export type Found = { text: string; surface: string; raw: string }

export type Io = {
  home: string
  isFile: (path: string) => Promise<boolean>
  read: (path: string) => Promise<string | undefined>
  size: (path: string) => Promise<number | undefined>
}

export const MESSAGE_SURFACE: Record<string, string> = {
  mcp__claude_ai_Linear__save_comment: 'ticket',
  mcp__claude_ai_Linear__save_diff_comment: 'review',
  mcp__claude_ai_Linear__submit_diff_review: 'review',
  mcp__claude_ai_Linear__save_status_update: 'ticket',
  'mcp__linear-carescribe__save_comment': 'ticket',
  'mcp__linear-carescribe__save_diff_comment': 'review',
  'mcp__linear-carescribe__submit_diff_review': 'review',
  'mcp__linear-carescribe__save_status_update': 'ticket',
  mcp__claude_ai_Slack__slack_send_message_draft: 'slack',
  mcp__claude_ai_Slack__slack_send_message: 'slack',
  mcp__claude_ai_Slack__slack_schedule_message: 'slack',
  mcp__claude_ai_Gmail__send_message: 'customer',
  mcp__claude_ai_Gmail__reply: 'customer',
  mcp__claude_ai_Gmail__forward: 'customer',
  'mcp__claude_ai_Notion__notion-create-comment': 'review',
  mcp__claude_ai_Asana_2__asana_create_task_story: 'ticket',
  mcp__claude_ai_Asana_2__asana_create_project_status: 'ticket',
}

export const CEILINGS: Record<string, number> = {
  commit: 105,
  review: 156,
  slack: 260,
  ticket: 260,
  pr: 1625,
  customer: 325,
  doc: 2340,
}

export const LABEL: Record<string, string> = {
  commit: 'This commit message',
  pr: 'This PR description',
  review: 'This comment',
  slack: 'This message',
  ticket: 'This comment',
  customer: 'This email',
  doc: 'This page',
}

const MAX_BYTES = 2_000_000
const BODY_FIELDS = ['body', 'text', 'message', 'comment']
const PUBLISH_ACTIONS = ['', 'publish']
const DROP_BLOCKS = ['style', 'script', 'pre', 'code', 'svg', 'template']
const BLOCK_ENDS = ['p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'dd', 'dt', 'figcaption', 'div', 'td', 'th', 'tr', 'summary', 'blockquote', 'section', 'article', 'header', 'footer', 'caption']
const ITEM_TAGS = ['li', 'summary', 'dt']
const MESSAGE_OPTS = ['-m', '--message']
const FILE_OPTS = ['-F', '--file']
const TEXT_PAGES = ['.htm', '.html', '.md', '.markdown', '.txt']

const NAMED: Record<string, string> = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: '\u00a0' }

function unescapeHtml(text: string) {
  return text.replace(/&(#x[0-9a-f]+|#[0-9]+|[a-z]+);/gi, (whole, name: string) => {
    if (name[0] === '#') {
      const code = (name[1] ?? '').toLowerCase() === 'x' ? parseInt(name.slice(2), 16) : parseInt(name.slice(1), 10)
      return Number.isFinite(code) ? String.fromCodePoint(code) : whole
    }

    return NAMED[name.toLowerCase()] ?? whole
  })
}

export function markupToText(source: string) {
  let text = source
  for (const tag of DROP_BLOCKS) {
    text = text.replace(new RegExp('<' + tag + '\\b[^>]*>.*?</' + tag + '\\s*>', 'gsi'), ' ')
    text = text.replace(new RegExp('<' + tag + '\\b[^>]*/>', 'gi'), ' ')
  }
  text = text.replace(/<!--.*?-->/gs, ' ')
  for (let level = 1; level <= 6; level += 1) {
    text = text.replace(new RegExp('<h' + level + '\\b[^>]*>', 'gi'), '\n' + '#'.repeat(level) + ' ')
  }
  for (const tag of ITEM_TAGS) {
    text = text.replace(new RegExp('<' + tag + '\\b[^>]*>', 'gi'), '\n- ')
  }
  text = text.replace(/<br\s*\/?>/gi, '\n')
  text = text.replace(new RegExp('</(?:' + BLOCK_ENDS.join('|') + ')\\s*>', 'gi'), '\n\n')
  text = text.replace(/<[^>]+>/g, ' ')
  text = unescapeHtml(text)
  const lines = text.split(/\r?\n/).map(line => line.replace(/[ \t]+/g, ' ').trim())

  return lines.join('\n').replace(/\n{3,}/g, '\n\n').trim()
}

export function messageText(input: Record<string, unknown>) {
  for (const field of BODY_FIELDS) {
    const value = input[field]
    if (typeof value === 'string' && value.trim()) {
      return value
    }
  }

  return undefined
}

export async function artifactText(input: Record<string, unknown>, io: Io): Promise<Found[] | undefined> {
  const action = String(input.action ?? '').toLowerCase()
  if (action === 'reply') {
    const body = messageText(input)

    return body ? [{ text: body, surface: 'review', raw: body }] : undefined
  }
  if (!PUBLISH_ACTIONS.includes(action)) {
    return undefined
  }
  const path = input.file_path
  if (typeof path !== 'string' || !path || input.asset || !TEXT_PAGES.some(suffix => path.toLowerCase().endsWith(suffix))) {
    return undefined
  }
  const size = await io.size(path)
  if (size === undefined || size > MAX_BYTES) {
    return undefined
  }
  const source = await io.read(path)
  if (source === undefined) {
    return undefined
  }
  const isHtml = path.toLowerCase().endsWith('.htm') || path.toLowerCase().endsWith('.html')

  return [{ text: isHtml ? markupToText(source) : source, surface: 'doc', raw: source }]
}

const HEREDOC = /<<-?\s*(['"]?)([A-Za-z_][A-Za-z0-9_]*)\1[^\n]*\n(.*?)\n\s*\2\s*(?=\n|\)|$)/gs
const GIT_COMMIT = /(?:^|[;&|(]\s*|\n\s*)(?:\w+=\S*\s+)*git\s+(?:-[Cc]\s+\S+\s+)*commit\b/
const SUBSTITUTED = /(?:-m|--message|--body|-b|-[fF]\s+body)[\s=]+"?\$\(\s*cat\s+(?:<<-?\s*(['"]?)([A-Za-z_][A-Za-z0-9_]*)\1[^\n]*\n(.*?)\n\s*\2\s*\)|([^\s)<]+)\s*\))/s

export function withoutHeredocs(command: string) {
  return command.replace(HEREDOC, whole => whole.split('\n')[0] + '\n')
}

export function firstGroup(match: RegExpMatchArray) {
  return match.slice(1).find(group => group !== undefined) ?? ''
}

const CD_PREFIX = /^\s*cd\s+(?:'([^']*)'|"([^"]*)"|(\S+))\s*&&/

function expandUser(path: string, home: string) {
  if (path === '~') {
    return home
  }

  return path.startsWith('~/') ? home + path.slice(1) : path
}

export async function resolvePath(pathText: string, command: string, io: Io) {
  const plain = expandUser(pathText, io.home)
  if (await io.isFile(plain)) {
    return plain
  }
  const prefix = command.match(CD_PREFIX)
  if (prefix) {
    const candidate = expandUser(firstGroup(prefix), io.home).replace(/\/$/, '') + '/' + plain
    if (await io.isFile(candidate)) {
      return candidate
    }
  }

  return plain
}

export async function readFileText(path: string, io: Io) {
  return (await io.read(expandUser(path, io.home))) ?? ''
}

async function substitutedBody(command: string, io: Io) {
  const match = command.match(SUBSTITUTED)
  if (!match) {
    return undefined
  }
  if (match[3] !== undefined) {
    return match[3]
  }
  const path = await resolvePath(match[4] ?? '', command, io)

  return io.read(path)
}

function heredocBody(command: string) {
  const match = command.match(/<<-?\s*(['"]?)([A-Za-z_][A-Za-z0-9_]*)\1\s*\n(.*?)\n\s*\2\s*$/ms)

  return match ? match[3] : undefined
}

async function commitText(command: string, io: Io) {
  if (!GIT_COMMIT.test(withoutHeredocs(command))) {
    return undefined
  }
  if (command.includes('--dry-run')) {
    return undefined
  }
  let tokens: string[]
  try {
    tokens = shlexSplit(command)
  } catch {
    return undefined
  }
  const parts: Array<string | undefined> = []
  for (let i = 0; i < tokens.length; i += 1) {
    const token = tokens[i] ?? ''
    const hasNext = i + 1 < tokens.length
    if (MESSAGE_OPTS.includes(token) && hasNext) {
      parts.push(tokens[i + 1])
    } else if (token.startsWith('--message=')) {
      parts.push(token.split('=').slice(1).join('='))
    } else if (FILE_OPTS.includes(token) && hasNext) {
      const following = tokens[i + 1] ?? ''
      parts.push(following === '-' ? heredocBody(command) : await readFileText(following, io))
    } else if (token.startsWith('--file=')) {
      parts.push(await readFileText(token.split('=').slice(1).join('='), io))
    }
  }
  const joined = parts.filter(part => part).join('\n\n')

  return joined || undefined
}

const GH_MESSAGE = /(?:^|[;&|(]\s*|\n\s*)(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*gh\s+(?:(pr\s+comment|issue\s+comment|pr\s+review)\b|(api)\b(?=[^\n]*(?:(?:--method|-X)\s+(?:POST|PATCH|PUT)\b|\s(?:-[fF]|--field|--raw-field|--input)\s))(?=[^\n]*\/(comments|replies|reviews)\b))/
const GH_BODY_FLAG = /(?:--body|-b)\s+(?:'([^']*)'|"([^"]*)"|(\S+))|-[fF]\s+body=(?:'([^']*)'|"([^"]*)"|(\S+))/g
const GH_BODY_FILE = /(?:--body-file|-F)\s+(?:body=)?@?(?:'([^']*)'|"([^"]*)"|(\S+))|--input\s+(?:'([^']*)'|"([^"]*)"|(\S+))/g
const GH_PR_BODY = /(?:^|[;&|(]\s*|\n\s*)gh\s+pr\s+(?:create|edit)\b/

function bodiesInJson(data: unknown) {
  const found: string[] = []
  if (data && typeof data === 'object' && !Array.isArray(data)) {
    const record = data as Record<string, unknown>
    if (typeof record.body === 'string') {
      found.push(record.body)
    }
    const comments = Array.isArray(record.comments) ? record.comments : []
    for (const comment of comments) {
      const body = (comment as Record<string, unknown> | null)?.body
      if (typeof body === 'string') {
        found.push(body)
      }
    }
  }

  return found
}

async function ghBodies(command: string, io: Io) {
  const bodies: string[] = []
  for (const match of command.matchAll(GH_BODY_FLAG)) {
    const value = firstGroup(match)
    if (!value.startsWith('@')) {
      bodies.push(value)
    }
  }
  for (const match of command.matchAll(GH_BODY_FILE)) {
    const path = await resolvePath(firstGroup(match), command, io)
    const text = await io.read(path)
    if (text === undefined) {
      continue
    }
    if (path.endsWith('.json') || match[0].startsWith('--input')) {
      try {
        bodies.push(...bodiesInJson(JSON.parse(text)))
      } catch {
        bodies.push(text)
      }
    } else {
      bodies.push(text)
    }
  }

  return bodies
}

async function prText(command: string, io: Io) {
  if (!GH_PR_BODY.test(withoutHeredocs(command))) {
    return undefined
  }
  const joined = (await ghBodies(command, io)).join('\n\n')

  return joined || undefined
}

async function ghTexts(command: string, io: Io) {
  if (!GH_MESSAGE.test(withoutHeredocs(command))) {
    return []
  }

  return (await ghBodies(command, io)).filter(body => body.trim())
}

export async function hiddenBodyFiles(command: string, io: Io) {
  const visible = withoutHeredocs(command)
  if (!GH_PR_BODY.test(visible) && !GH_MESSAGE.test(visible)) {
    return []
  }
  const hidden: string[] = []
  for (const match of command.matchAll(GH_BODY_FILE)) {
    const path = await resolvePath(firstGroup(match), command, io)
    if (!(await io.isFile(path))) {
      hidden.push(firstGroup(match))
    }
  }

  return hidden
}

async function bashText(command: string, io: Io): Promise<Found[] | undefined> {
  const substituted = await substitutedBody(command, io)
  const commit = await commitText(command, io)
  if (commit) {
    const body = substituted || commit

    return [{ text: body, surface: 'commit', raw: body }]
  }
  const pr = await prText(command, io)
  if (pr) {
    const body = substituted || pr

    return [{ text: body, surface: 'pr', raw: body }]
  }
  let bodies = await ghTexts(command, io)
  if (substituted && bodies.length) {
    bodies = [substituted]
  }

  return bodies.length ? bodies.map(body => ({ text: body, surface: 'review', raw: body })) : undefined
}

export async function extract(tool: string, input: Record<string, unknown>, io: Io): Promise<Found[] | undefined> {
  if (tool === 'Artifact') {
    return artifactText(input, io)
  }
  if (tool === 'Bash') {
    return bashText(String(input.command ?? ''), io)
  }
  const surface = MESSAGE_SURFACE[tool]
  if (!surface) {
    return undefined
  }
  const body = messageText(input)

  return body ? [{ text: body, surface, raw: body }] : undefined
}

export function isExtracted(tool: string) {
  return tool === 'Artifact' || tool === 'Bash' || tool in MESSAGE_SURFACE
}

export const GH_NO_REPO = /(?:^|[;&|(]\s*|\n\s*)gh\s+(?:pr|issue)\s+\w+(?![^\n]*\s(?:-R|--repo)[\s=])/
export const GH_PR_EDIT = /\bgh\s+pr\s+edit\s+(\d+)/
export const GH_REPO_FLAG = /(?:-R|--repo)[\s=](\S+)/
export const LONG_OVERRIDE = /(?:^|[\s;&|(])CLAUDE_ALLOW_LONG_EMISSION=1(?=\s)/
export const SKIP_OVERRIDE = /(?:^|[\s;&|(])CLAUDE_SKIP_WRITING_CHECKS=1(?=\s)/
export const SETUP_REPO = /(?:^|[\s/])claude-config(?:-private)?(?=\/|\s|$)/
export const HTML_TABLE = /<table\b.*?<\/table>/gis

export function cdDirectory(command: string, io: Io) {
  const prefix = command.match(CD_PREFIX)

  return prefix ? expandUser(firstGroup(prefix), io.home) : undefined
}

export function wordCount(text: string) {
  return (text.match(/\b[\w'-]+\b/g) ?? []).length
}

export function newLines(text: string, live: Set<string>) {
  if (live.size === 0) {
    return text
  }

  return text.split(/\r?\n/).filter(line => !live.has(line.trim())).join('\n')
}

const PENDING_REVIEW_ENDPOINT = /\/pulls\/\d+\/reviews(?=[\s'"]|$)/
const EVENT_FIELD = /(?:^|\s)(?:-[fF]|--field|--raw-field)\s+['"]?event=/
const GRAPHQL_PENDING = /\baddPullRequestReview(?:Thread|Comment)\b/
const GRAPHQL_SUBMIT = /\bsubmitPullRequestReview\b|\bevent\s*:/

async function referencedText(command: string, io: Io) {
  const texts = [command]
  for (const match of command.matchAll(GH_BODY_FILE)) {
    texts.push(await readFileText(await resolvePath(firstGroup(match), command, io), io))
  }
  for (const match of command.matchAll(/\s-[fF]\s+\w+=@(\S+)/g)) {
    texts.push(await readFileText(await resolvePath(match[1] ?? '', command, io), io))
  }

  return texts
}

export async function pendingReview(command: string, io: Io) {
  const visible = withoutHeredocs(command)
  if (!/(?:^|[;&|(]\s*|\n\s*)gh\s+api\b/.test(visible)) {
    return false
  }
  if (/(?:--method|-X)\s+(?!POST\b)\w+/.test(visible)) {
    return false
  }
  if (/\bgh\s+api\s+graphql\b/.test(visible)) {
    const joined = (await referencedText(command, io)).join('\n')

    return GRAPHQL_PENDING.test(joined) && !GRAPHQL_SUBMIT.test(joined)
  }
  if (!PENDING_REVIEW_ENDPOINT.test(visible) || EVENT_FIELD.test(visible)) {
    return false
  }
  for (const match of command.matchAll(GH_BODY_FILE)) {
    if (!(match[0].startsWith('--input') || match[0].startsWith('-F'))) {
      continue
    }
    const text = await io.read(await resolvePath(firstGroup(match), command, io))
    try {
      const data = JSON.parse(text ?? '')
      if (data && typeof data === 'object' && !Array.isArray(data) && (data as Record<string, unknown>).event) {
        return false
      }
    } catch {
      return false
    }
  }

  return true
}
