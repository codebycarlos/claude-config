import { expect, test } from 'claude-code/testing'

async function setup($: any, on: any, skillResult: Record<string, unknown> = { result: { success: true }, text: 'ok' }) {
  on('tool.call', { tool: 'Skill' }, () => skillResult)
  on('tool.call', { tool: 'Agent' }, () => ({ result: {}, text: 'spawned' }))
  on('prompt.submit', (_: any, e: any) => ({ text: e.text }))
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  await $.session.start({ cwd: '/w', surface: 'terminal', isInteractive: true })
}

const spawn = ($: any, extra: Record<string, unknown> = {}) =>
  $.tool.call({ tool: 'Agent', description: 'd', prompt: 'p', subagent_type: 'sonnet-worker', ...extra })
const skill = ($: any, name = 'brief-a-subagent') => $.tool.call({ tool: 'Skill', skill: name })

test('refused before the skill loads', async ($, on) => {
  await setup($, on)
  expect((await spawn($)).deny).toContain('brief-a-subagent')
})

test('allowed after a successful Skill call', async ($, on) => {
  await setup($, on)
  await skill($, 'delegate-to-subagents:brief-a-subagent')
  expect((await spawn($)).deny).toBe(undefined)
})

test('allowed after a typed /brief-a-subagent', async ($, on) => {
  await setup($, on)
  await $.prompt.submit({ text: '/brief-a-subagent', command: { name: 'brief-a-subagent', args: '' } })
  expect((await spawn($)).deny).toBe(undefined)
})

test('still refused after a failed Skill call', async ($, on) => {
  await setup($, on, { result: { success: false }, isError: true, text: 'no' })
  await skill($)
  expect((await spawn($)).deny).toContain('brief-a-subagent')
})

test('writing-critic is exempt', async ($, on) => {
  await setup($, on)
  expect((await spawn($, { subagent_type: 'check-writing-rules:writing-critic' })).deny).toBe(undefined)
})
