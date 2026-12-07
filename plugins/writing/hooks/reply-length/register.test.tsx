import { expect, test, mock } from 'claude-code/testing'

const words = (n: number) => Array(n).fill('word').join(' ')
const input = { turnId: 't1', index: 0, model: 'm', messageCount: 1 }

function bottom(on: any, replies: string[], seen: string[]) {
  let call = 0
  on('turn.step', async function* (_: any, e: any) {
    const text = replies[Math.min(call++, replies.length - 1)]
    seen.push(text)
    yield { kind: 'text', index: 0, text }
    return { turnId: e.turnId, index: e.index, answer: text, toolUses: [], stopReason: 'end_turn', usage: null }
  })
}

function asking(on: any, ask: string) {
  on('process.run', (_: any, e: any) => ({ value: { exitCode: 0, stdout: e.argv[0] === 'pwd' ? '/work\n' : '', stderr: '' } }))
  on('fs.write', () => ({ value: undefined }))
  on('session.messages', () => ({ value: [{ role: 'user', text: ask, toolUses: [] }] }))
}

async function run($: any) {
  const shown: string[] = []
  const stream = $.turn.step(input)
  let step = await stream.next()
  while (!step.done) {
    if (step.value.kind === 'text') shown.push(step.value.text)
    step = await stream.next()
  }
  return { shown, result: step.value }
}

test('a chat reply far over budget passes', async ($, on) => {
  const session = mock.session(on)
  const seen: string[] = []
  bottom(on, [words(900)], seen)
  asking(on, 'how does the build work?')
  const { shown } = await run($)
  expect(shown).toEqual([words(900)])
  expect(session.appended().length).toBe(0)
})

test('a Slack draft past 2.5x is sent back', async ($, on) => {
  const session = mock.session(on)
  const seen: string[] = []
  bottom(on, [words(300), words(50)], seen)
  asking(on, 'draft a message to post in slack about the release')
  const { shown } = await run($)
  expect(shown).toEqual([words(50)])
  expect(session.appended().length).toBe(1)
  const sent = JSON.stringify(session.appended()[0].message)
  expect(sent).toContain('Send it again, shorter')
})

