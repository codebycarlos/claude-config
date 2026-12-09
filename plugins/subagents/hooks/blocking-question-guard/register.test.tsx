import { expect, test } from 'claude-code/testing'
import { CASES } from './cases'
import { decide } from './logic'

for (const [fires, name, request, events] of CASES) {
  test(`decide: ${name}`, () => {
    expect(decide(request, events) !== undefined).toBe(fires)
  })
}

test('decide: a launched agent still running keeps a promise quiet', () => {
  const events = [{ kind: 'say' as const, text: 'Launched the review.\n\nI will read it when it lands.' }]
  expect(decide('review the branch', events, true)).toBe(undefined)
})

async function setup($: any, on: any, agents: unknown[] = []) {
  const submitted: string[] = []
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  on('agent.list', () => ({ value: agents }))
  on('prompt.submit', (_: any, e: any) => {
    if (e.origin?.kind === 'plugin' || e.text.startsWith('This ')) {
      submitted.push(e.text)
    }
    return { text: e.text }
  })
  on('tool.call', () => ({ result: {}, text: 'ok' }))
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
