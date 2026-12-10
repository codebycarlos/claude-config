import { expect, test } from 'claude-code/testing'
import { CASES, PEOPLE } from './cases'
import { unbacked } from './logic'

for (const [flagged, name, reply] of CASES) {
  test(`unbacked: ${name}`, () => {
    expect(unbacked(reply, PEOPLE).length > 0).toBe(flagged)
  })
}

async function setup($: any, on: any) {
  const submitted: string[] = []
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  on('prompt.submit', (_: any, e: any) => {
    if (e.origin?.kind === 'plugin' || e.text.startsWith('Your last reply')) {
      submitted.push(e.text)
    }
    return { text: e.text }
  })
  on('turn.complete', (_: any, e: any) => ({ text: e.answer }))
  await $.session.start({ cwd: '/w', surface: 'terminal', isInteractive: true })
  return submitted
}

const prompt = ($: any, text: string) => $.prompt.submit({ text })
const done = ($: any, answer: string, extra: Record<string, unknown> = {}) =>
  $.turn.complete({ answer, durationMs: 1, isAborted: false, turnId: 't', reason: 'answer', ...extra })

const CLAIM = 'CodeRabbit flagged the null case on #101.'

test('an unbacked claim starts one follow-up turn naming it', async ($, on) => {
  const submitted = await setup($, on)
  await prompt($, 'what did they say')
  await done($, CLAIM)
  expect(submitted.length).toBe(1)
  expect(submitted[0]).toContain('CodeRabbit flagged the null case')
})

test('a claim with a link and a quote stays quiet', async ($, on) => {
  const submitted = await setup($, on)
  await prompt($, 'what did they say')
  await done($, 'CodeRabbit flagged it on #101:\n\n> the null case is not handled here at all\n\nhttps://x/pull/101#discussion_r9')
  expect(submitted.length).toBe(0)
})

test('it fires at most once per author prompt', async ($, on) => {
  const submitted = await setup($, on)
  await prompt($, 'what did they say')
  await done($, CLAIM)
  await done($, CLAIM)
  expect(submitted.length).toBe(1)
  await prompt($, 'again')
  await done($, CLAIM)
  expect(submitted.length).toBe(2)
})

test('a subagent turn is skipped', async ($, on) => {
  const submitted = await setup($, on)
  await prompt($, 'what did they say')
  await done($, CLAIM, { agentId: 'a1' })
  expect(submitted.length).toBe(0)
})

test('a turn that did not end in an answer is skipped', async ($, on) => {
  const submitted = await setup($, on)
  await prompt($, 'what did they say')
  await done($, CLAIM, { reason: 'error' })
  expect(submitted.length).toBe(0)
})
