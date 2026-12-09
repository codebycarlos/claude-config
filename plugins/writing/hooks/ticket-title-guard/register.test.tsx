import { expect, test } from 'claude-code/testing'
import { bareKeys } from './logic'

const CASES: [string, string, string[]][] = [
  ['key with a title', 'ABC-2168: the login times out', []],
  ['bare key', 'Fixed ABC-2168.', ['ABC-2168']],
  ['stack marker before the title', 'ABC-12 (1/7): add the flag', []],
  ['title inside link text', 'See [ABC-12: add the flag](https://x/y).', []],
  ['inside backticks', 'Branch `abc-12 ABC-12` is pushed.', []],
  ['inside a URL', 'https://x/issue/ABC-12/add-the-flag', []],
  ['inside a code fence', '```\nABC-12\n```', []],
  ['quoted line', '> ABC-12 was split', []],
  ['not a ticket', 'Saved as UTF-8 and SHA-256.', []],
  ['one word is not a title', 'ABC-12: flag', ['ABC-12']],
]

for (const [name, text, keys] of CASES) {
  test(`bareKeys: ${name}`, () => {
    expect(bareKeys(text)).toEqual(keys)
  })
}

async function setup($: any, on: any) {
  const submitted: string[] = []
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  on('prompt.submit', (_: any, e: any) => {
    if (e.text.startsWith('Your last reply')) {
      submitted.push(e.text)
    }
    return { text: e.text }
  })
  on('turn.complete', (_: any, e: any) => ({ text: e.answer }))
  await $.session.start({ cwd: '/w', surface: 'terminal', isInteractive: true })
  return submitted
}

const done = ($: any, answer: string, extra: Record<string, unknown> = {}) =>
  $.turn.complete({ answer, durationMs: 1, isAborted: false, turnId: 't', reason: 'answer', ...extra })

test('a bare key starts one follow-up naming it', async ($, on) => {
  const submitted = await setup($, on)
  await done($, 'Moved ABC-7 to review.')
  expect(submitted.length).toBe(1)
  expect(submitted[0]).toContain('ABC-7')
})

test('the answer to the follow-up is not checked again', async ($, on) => {
  const submitted = await setup($, on)
  await done($, 'Moved ABC-7 to review.')
  await done($, 'Moved ABC-7 to review.')
  expect(submitted.length).toBe(1)
  await done($, 'Moved ABC-7 to review.')
  expect(submitted.length).toBe(2)
})

test('a subagent answer is skipped', async ($, on) => {
  const submitted = await setup($, on)
  await done($, 'Moved ABC-7 to review.', { agentId: 'a1' })
  expect(submitted.length).toBe(0)
})
