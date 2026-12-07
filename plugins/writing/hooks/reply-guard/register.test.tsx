import { expect, test, mock } from 'claude-code/testing'

const BAD = 'ABC-123 is fixed.'
const GOOD = 'ABC-123: the login times out is fixed.'
const BLOCK = JSON.stringify({ decision: 'block', reason: 'Ticket key with no title: ABC-123.' })

function bottom(on: any, replies: string[], seen: string[]) {
  let call = 0
  on('turn.step', async function* (_: any, e: any) {
    const text = replies[Math.min(call++, replies.length - 1)]
    seen.push(text)
    yield { kind: 'text', index: 0, text }
    return { turnId: e.turnId, index: e.index, answer: text, toolUses: [], stopReason: 'end_turn', usage: null }
  })
}

function host(on: any, verdict: (stdin: string) => string) {
  on('process.run', (_: any, e: any) => {
    const argv: string[] = e.argv
    if (argv[0] === 'sh') return { value: { exitCode: 0, stdout: '/home/x/.claude', stderr: '' } }
    if (argv[0] === 'cat') return catResult(argv[1])
    if (argv[0] === 'pwd') return { value: { exitCode: 0, stdout: '/work\n', stderr: '' } }
    const stdout = argv[2] === '/cache/tickets-plugin/1.0.0/hooks/ticket-title-guard.py' ? verdict(e.stdin) : ''
    return { value: { exitCode: 0, stdout, stderr: '' } }
  })
  on('session.messages', () => ({ value: [{ role: 'user', text: 'fix it', toolUses: [] }] }))
  on('fs.write', () => ({ value: undefined }))
}

const INSTALLED = JSON.stringify({
  version: 2,
  plugins: { 'tickets-plugin@example-market': [{ scope: 'user', installPath: '/cache/tickets-plugin/1.0.0' }] },
})

function catResult(path: string) {
  const stdout = path.endsWith('reply-guards.json') ? JSON.stringify(['ticket-title-guard.py']) : INSTALLED
  return { value: { exitCode: 0, stdout, stderr: '' } }
}

const input = { turnId: 't1', index: 0, model: 'm', messageCount: 1 }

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

test('a reply with a bare ticket key is retried and the bad text is never yielded', async ($, on) => {
  const session = mock.session(on)
  const seen: string[] = []
  bottom(on, [BAD, GOOD], seen)
  host(on, () => (seen.length === 1 ? BLOCK : ''))
  const { shown, result } = await run($)
  expect(seen).toEqual([BAD, GOOD])
  expect(shown).toEqual([GOOD])
  expect(result.answer).toBe(GOOD)
  expect(session.appended().length).toBe(1)
  expect(JSON.stringify(session.appended()[0].message)).toContain('Ticket key with no title')
})

test('retries stop at two, then the reply goes through for the Stop hooks', async ($, on) => {
  const session = mock.session(on)
  const seen: string[] = []
  bottom(on, [BAD], seen)
  host(on, () => BLOCK)
  const { shown } = await run($)
  expect(seen.length).toBe(3)
  expect(session.appended().length).toBe(2)
  expect(shown).toEqual([BAD])
})


test('a guard that fails to run lets the reply through', async ($, on) => {
  const seen: string[] = []
  bottom(on, [BAD], seen)
  host(on, () => 'not json')
  const { shown } = await run($)
  expect(shown).toEqual([BAD])
  expect(seen.length).toBe(1)
})

