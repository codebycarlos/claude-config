import { expect, test } from 'claude-code/testing'
import { CASES } from './cases'
import { ADMISSIONS, INSTRUCTIONS, NEW_CASES, READ_ONLY } from './new-cases'
import { changes, decide, isInstruction, isReadOnlyRequest, stripQuoted, uncheckedAdmission } from './logic'
import { isAuthorPrompt } from './register'

for (const [fires, name, request, events] of CASES) {
  test(`decide: ${name}`, () => {
    expect(decide(request, events) !== undefined).toBe(fires)
  })
}

for (const [fires, name, request, events] of NEW_CASES) {
  test(`decide: ${name}`, () => {
    expect(decide(request, events) !== undefined).toBe(fires)
  })
}

for (const [expected, message] of INSTRUCTIONS) {
  test(`isInstruction ${expected}: ${message.slice(0, 60)}`, () => {
    expect(isInstruction(message)).toBe(expected)
  })
}

for (const [expected, sentence] of ADMISSIONS) {
  test(`unrun check ${expected}: ${sentence.slice(0, 60)}`, () => {
    expect(uncheckedAdmission(stripQuoted(sentence)) !== undefined).toBe(expected)
  })
}

for (const [expected, message] of READ_ONLY) {
  test(`isReadOnlyRequest ${expected}: ${message.slice(0, 60)}`, () => {
    expect(isReadOnlyRequest(message)).toBe(expected)
  })
}

test('changes: an MCP write or a Skill counts, an MCP read does not', () => {
  expect(changes({ kind: 'tool', name: 'mcp__claude_ai_Notion__notion-update-page', params: {} })).toBe(true)
  expect(changes({ kind: 'tool', name: 'mcp__claude_ai_Notion__notion-fetch', params: {} })).toBe(false)
  expect(changes({ kind: 'tool', name: 'Skill', params: {} })).toBe(true)
})

test('origin: only the author kinds count as an author prompt', () => {
  for (const kind of ['composer', 'bridge', 'sdk', 'slack-ping']) {
    expect(isAuthorPrompt({ origin: { kind } })).toBe(true)
  }
  expect(isAuthorPrompt({})).toBe(true)
  for (const kind of ['plugin', 'task-notification', 'scheduled-trigger', 'peer', 'channel', 'coordinator', 'auto-continuation']) {
    expect(isAuthorPrompt({ origin: { kind } })).toBe(false)
  }
  expect(isAuthorPrompt({ isMeta: true })).toBe(false)
  expect(isAuthorPrompt({ text: '<system-reminder>x</system-reminder>' })).toBe(false)
})

test('decide: a launched agent still running keeps a promise quiet', () => {
  const events = [{ kind: 'say' as const, text: 'Launched the review.\n\nI will read it when it lands.' }]
  expect(decide('review the branch', events, true)).toBe(undefined)
})

const env: Record<string, string> = {}
const logs: string[] = []

async function setup($: any, on: any, agents: unknown[] = []) {
  const submitted: string[] = []
  delete env.BLOCKING_QUESTION_GUARD
  logs.length = 0
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  on('agent.list', () => ({ value: agents }))
  on('prompt.submit', (_: any, e: any) => {
    if (e.origin?.kind === 'plugin' || e.text.startsWith('This ')) {
      submitted.push(e.text)
    }
    return { text: e.text }
  })
  on('tool.call', () => ({ result: {}, text: 'ok' }))
  on('env.get', (_: any, e: any) => ({ value: env[e.name ?? e.key] }))
  on('ui.toast', () => ({ value: undefined }))
  on('ui.log', (_: any, e: any) => {
    logs.push(String(e.message ?? e.text ?? e))
    return { value: undefined }
  })
  on('turn.complete', (_: any, e: any) => ({ text: e.answer }))
  await $.session.start({ cwd: '/w', surface: 'terminal', isInteractive: true })
  return submitted
}

const prompt = ($: any, text: string) => $.prompt.submit({ text })
const done = ($: any, answer: string, extra: Record<string, unknown> = {}) =>
  $.turn.complete({ answer, durationMs: 1, isAborted: false, turnId: 't', reason: 'answer', ...extra })

test('an offer on an instruction starts one follow-up turn carrying the reason', async ($, on) => {
  const submitted = await setup($, on)
  await prompt($, 'update the comments')
  await done($, 'Which set do you want changed?')
  expect(submitted.length).toBe(1)
  expect(submitted[0]).toContain('answered an instruction with an offer')
})

test('it fires at most once per author prompt', async ($, on) => {
  const submitted = await setup($, on)
  await prompt($, 'update the comments')
  await done($, 'Which set do you want changed?')
  await done($, 'Which set do you want changed?')
  expect(submitted.length).toBe(1)
  await prompt($, 'update the comments')
  await done($, 'Which set do you want changed?')
  expect(submitted.length).toBe(2)
})

test('a subagent turn is skipped', async ($, on) => {
  const submitted = await setup($, on)
  await prompt($, 'update the comments')
  await done($, 'Which set do you want changed?', { agentId: 'a1' })
  expect(submitted.length).toBe(0)
})

test('a tool call that changed something keeps the turn quiet', async ($, on) => {
  const submitted = await setup($, on)
  await prompt($, 'update the comments')
  await $.tool.call({ tool: 'Edit', file_path: 'a.md' })
  await done($, 'Done. Anything else?')
  expect(submitted.length).toBe(0)
})

test('a running agent keeps a promise quiet', async ($, on) => {
  const submitted = await setup($, on, [{ id: 'a', status: 'running' }])
  await prompt($, 'review the branch')
  await done($, 'Launched the review.\n\nI will read it when it lands.')
  expect(submitted.length).toBe(0)
})

test('BLOCKING_QUESTION_GUARD=off keeps it quiet', async ($, on) => {
  const submitted = await setup($, on)
  env.BLOCKING_QUESTION_GUARD = 'off'
  await prompt($, 'update the comments')
  await done($, 'Which set do you want changed?')
  expect(submitted.length).toBe(0)
})

test('a firing is logged with its rule and a one-line reason', async ($, on) => {
  const submitted = await setup($, on)
  await prompt($, 'update the comments')
  await done($, 'Which set do you want changed?')
  expect(submitted[0].includes('\n')).toBe(false)
  expect(logs.some(l => l.includes('offer-on-instruction'))).toBe(true)
})

test('three firings in ten turns mute it for the session', async ($, on) => {
  const submitted = await setup($, on)
  for (let i = 0; i < 5; i++) {
    await prompt($, 'update the comments')
    await done($, 'Which set do you want changed?')
  }
  expect(submitted.length).toBe(3)
  expect(logs.some(l => l.includes('muted'))).toBe(true)
})

test('an aborted turn is skipped', async ($, on) => {
  const submitted = await setup($, on)
  await prompt($, 'update the comments')
  await done($, 'Which set do you want changed?', { isAborted: true })
  expect(submitted.length).toBe(0)
})
