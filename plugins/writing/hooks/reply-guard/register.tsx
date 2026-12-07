import type { Register } from 'claude-code'
import { lengthVerdict } from '../reply-length/guard'

const PLUGIN_GUARDS = [{ plugin: 'github', file: 'attribution-evidence-guard.py' }]
const GUARD_LIST = 'hooks/reply-guards.json'
const MAX_RETRIES = 2
const GUARD_TIMEOUT_MS = 20000
const ANSI = /\u001b\[[0-9;]*m/g
const RESEND_NOTE = /Open the resent reply.*$/s

type Entry = { type: 'user' | 'assistant'; message: { role: string; content: unknown[] } }

function toEntries(messages: readonly any[], reply: string, toolUses: readonly any[] = []): Entry[] {
  const entries: Entry[] = []
  for (const m of messages) {
    const content: unknown[] = []
    if (m.text) content.push({ type: 'text', text: m.text })
    if (m.role === 'assistant') {
      for (const t of m.toolUses ?? []) content.push({ type: 'tool_use', id: t.tool_use_id, name: t.tool, input: t.input })
    } else {
      for (const r of m.toolResults ?? []) content.push({ type: 'tool_result', tool_use_id: r.tool_use_id, content: r.text ?? '', is_error: !!r.isError })
    }
    if (content.length) entries.push({ type: m.role, message: { role: m.role, content } })
  }
  const last: unknown[] = [{ type: 'text', text: reply }]
  for (const t of toolUses) last.push({ type: 'tool_use', id: 'candidate', name: t.name, input: t.input })
  entries.push({ type: 'assistant', message: { role: 'assistant', content: last } })
  return entries
}

function installPaths(installed: string): Record<string, string> {
  let registry: Record<string, { installPath?: string }[]> = {}
  try {
    registry = JSON.parse(installed)?.plugins ?? {}
  } catch {}
  const paths: Record<string, string> = {}
  for (const [key, entries] of Object.entries(registry)) {
    const installPath = entries?.find(entry => entry.installPath)?.installPath
    if (installPath) paths[key.split('@')[0]] = installPath
  }
  return paths
}

function installedGuards(paths: Record<string, string>, plugins: typeof PLUGIN_GUARDS): string[] {
  return plugins.filter(({ plugin }) => paths[plugin]).map(({ plugin, file }) => `${paths[plugin]}/hooks/${file}`)
}

function listedFiles(stdout: string): string[] {
  try {
    const files = JSON.parse(stdout)
    return Array.isArray(files) ? files.filter((f): f is string => typeof f === 'string' && /^[\w.-]+\.py$/.test(f)) : []
  } catch {
    return []
  }
}

function parseVerdict(stdout: string): string | undefined {
  try {
    const out = JSON.parse(stdout.trim().split('\n').filter(Boolean).pop() ?? '')
    const isBlock = out?.decision === 'block' && typeof out.reason === 'string'
    if (isBlock) return out.reason.replace(ANSI, '').replace(RESEND_NOTE, '').trim()
  } catch {}
  return undefined
}

export const register: Register = on => {
  on('turn.step', async function* ($, e, next) {
    if (e.agentId !== undefined) {
      return yield* next(e)
    }
    let guards: string[] | undefined
    let cwd: string | undefined
    for (let attempt = 0; ; attempt++) {
      const chunks: any[] = []
      const stream = next(e)
      for await (const chunk of stream) chunks.push(chunk)
      const result = await stream.result
      const isFinal = result.toolUses.length === 0 && result.answer.trim() !== ''
      let reasons: string[] = []
      if (isFinal && attempt < MAX_RETRIES) {
        try {
          if (guards === undefined) {
            const configDir = (await $.process.run(['sh', '-c', 'printf %s "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"'])).stdout
            const installed = await $.process.run(['cat', `${configDir}/plugins/installed_plugins.json`]).catch(() => undefined)
            const paths = installPaths(installed?.stdout ?? '')
            const listed: string[] = []
            for (const root of Object.values(paths)) {
              const list = await $.process.run(['cat', `${root}/${GUARD_LIST}`]).catch(() => undefined)
              for (const file of listedFiles(list?.stdout ?? '')) listed.push(`${root}/hooks/${file}`)
            }
            guards = [...installedGuards(paths, PLUGIN_GUARDS), ...listed]
          }
          cwd ??= (await $.process.run(['pwd'])).stdout.trim()
          const messages = await $.session.messages()
          const file = `/tmp/reply-guard/${e.turnId}-${attempt}.jsonl`
          await $.fs.write(file, toEntries(messages, result.answer).map(x => JSON.stringify(x)).join('\n') + '\n')
          const payload = JSON.stringify({ transcript_path: file, session_id: `reply-guard-${e.turnId}`, cwd, stop_hook_active: false })
          const runs = await Promise.all(
            guards.map(g => $.process.run(['python3', '-S', g], { stdin: payload, timeoutMs: GUARD_TIMEOUT_MS }).catch(() => undefined)),
          )
          reasons = runs.map(r => (r ? parseVerdict(r.stdout) : undefined)).filter((r): r is string => !!r)
          const length = lengthVerdict(result.answer, messages)
          if (length) reasons.push(length)
        } catch {
          reasons = []
        }
      }
      if (reasons.length === 0) {
        yield* chunks
        return result
      }
      await $.session.append({
        message: {
          type: 'user',
          content: [{ type: 'text', text: `The author has not seen your last reply: a check refused it. ${reasons.join(' ')} Write the whole reply again so it passes.` }],
        },
      })
    }
  })
}
