import type { Register } from 'claude-code'
import { splitWords } from '../bash-command-common/shell'

type Verdict = { deny: string } | { note: string } | undefined
type Kind = 'read' | 'write'

const SKILL_NAME = /(^|:)manage-pull-requests$/
const PLUGIN_KEY = /^manage-(?:[a-z]+-)?pull-requests@/
const OPERATORS = new Set(['|', '||', '&&', ';', '&', '(', ')', '{', '}', '|&'])
const READ_VERBS = new Set(['view', 'list', 'diff', 'status', 'checks', 'watch', 'search', 'browse'])
const NON_WRITE_GROUPS = new Set(['auth', 'search', 'help'])
const WRITE_FLAGS = new Set(['-f', '-F', '--field', '--raw-field', '--input'])
const METHOD = /^(?:-X|--method)=?(\w*)$/

const WRITE_REASON = 'This command writes to GitHub, and the manage-pull-requests skill is not loaded. Invoke it with the Skill tool, then run this command again.'
const NUDGE = 'The manage-pull-requests skill is not loaded. Invoke it before any push, pull request change, review or reply.'

const nudged = new Set<string>()
const loadedSessions = new Set<string>()

function segments(command: string) {
  const tokens = splitWords(command)
  if (!tokens) {
    return []
  }
  const found: string[][] = []
  let current: string[] = []
  for (const token of tokens) {
    if (OPERATORS.has(token)) {
      if (current.length) {
        found.push(current)
      }
      current = []
    } else {
      current.push(token)
    }
  }
  if (current.length) {
    found.push(current)
  }
  return found
}

export function isWrite(args: string[]) {
  if (args.length === 0) {
    return false
  }
  if (args[0] !== 'api') {
    if (NON_WRITE_GROUPS.has(args[0])) {
      return false
    }
    return args.length > 1 ? !READ_VERBS.has(args[1]) : false
  }
  if (args[1] === 'graphql') {
    return args.join(' ').includes('mutation')
  }
  for (let index = 0; index < args.length; index += 1) {
    const method = METHOD.exec(args[index])
    if (method) {
      return (method[1] || args[index + 1] || '').toUpperCase() !== 'GET'
    }
  }
  return args.some(arg => WRITE_FLAGS.has(arg))
}

export function githubCalls(command: string): Kind[] {
  const kinds: Kind[] = []
  for (const segment of segments(command)) {
    let words = segment
    while (words.length > 0) {
      const isAssignment = words[0].includes('=') ? !words[0].startsWith('-') : false
      if (!isAssignment) {
        break
      }
      words = words.slice(1)
    }
    if (words.length === 0) {
      continue
    }
    if (words[0] === 'git') {
      if (words.slice(1).includes('push')) {
        kinds.push('write')
      }
    } else if (words[0] === 'gh') {
      kinds.push(isWrite(words.slice(1)) ? 'write' : 'read')
    }
  }
  return kinds
}

async function skillEnabled($: any, cwd: string) {
  let here = cwd
  for (;;) {
    for (const name of ['settings.local.json', 'settings.json']) {
      const text = await $.fs.read(`${here}/.claude/${name}`, { as: 'text' }).catch(() => undefined)
      if (typeof text !== 'string') {
        continue
      }
      let plugins: Record<string, unknown> = {}
      try {
        plugins = JSON.parse(text).enabledPlugins ?? {}
      } catch {
        continue
      }
      if (Object.entries(plugins).some(([key, value]) => PLUGIN_KEY.test(key) ? value === true : false)) {
        return true
      }
    }
    const parent = here.replace(/\/[^/]*$/, '')
    if (parent === here) {
      return false
    }
    here = parent
  }
}

async function skillLoaded($: any, session: string) {
  if (loadedSessions.has(session)) {
    return true
  }
  const messages = await $.session.messages()
  if (!Array.isArray(messages)) {
    return true
  }
  for (const message of messages) {
    for (const use of message.toolUses ?? []) {
      if (use.tool === 'Skill') {
        if (SKILL_NAME.test(String(use.input?.skill ?? ''))) {
          loadedSessions.add(session)
          return true
        }
      }
    }
  }
  return false
}

export async function decide($: any, command: string): Promise<Verdict> {
  const kinds = new Set(githubCalls(command))
  if (kinds.size === 0) {
    return undefined
  }
  const cwd = (await $.session.cwd()) as string
  if (!(await skillEnabled($, cwd))) {
    return undefined
  }
  const session = String(await $.session.id())
  if (await skillLoaded($, session)) {
    return undefined
  }
  if (kinds.has('write')) {
    return { deny: WRITE_REASON }
  }
  if (nudged.has(session)) {
    return undefined
  }
  nudged.add(session)
  return { note: NUDGE }
}

export const register: Register = on => {
  on('tool.call', { tool: 'Bash' }, async ($, e, next) => {
    const verdict = await decide($, e.command).catch(error => ({
      deny: `github-workflow-guard failed (${error instanceof Error ? error.message : String(error)}), so this command is held back. Run it again; if it keeps failing, hand the author the command.`,
    }))
    if (!verdict) {
      return next(e)
    }
    if ('deny' in verdict) {
      return { deny: verdict.deny }
    }
    const result = await next(e)
    if (result.deny !== undefined) {
      return result
    }
    return { ...result, context: [...(result.context ?? []), verdict.note] }
  })
}
