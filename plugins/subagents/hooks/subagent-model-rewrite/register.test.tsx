import { expect, test } from 'claude-code/testing'

const base = { prompt: 'Do the thing.', description: 'Do it', subagentType: 'sonnet-worker' }

async function spawn($: any, on: any, args: Record<string, unknown>) {
  let seen: any
  on('agent.spawn', (_: unknown, e: any) => {
    seen = e
    return { model: e.model ?? 'inherit' }
  })
  const result = await $.agent.spawn({ ...base, ...args })
  return { seen, result }
}

test('a spawn naming no model gets sonnet', async ($, on) => {
  const { seen } = await spawn($, on, {})
  expect(seen.model).toBe('sonnet')
})

test('a spawn naming a model keeps it', async ($, on) => {
  const { seen } = await spawn($, on, { model: 'haiku' })
  expect(seen.model).toBe('haiku')
})






test('a brief with no cap gets the report cap line', async ($, on) => {
  const { seen } = await spawn($, on, {})
  expect(seen.prompt).toBe('Do the thing.\n\nReport back in 100 words at most: done, blocked or a question.')
})



