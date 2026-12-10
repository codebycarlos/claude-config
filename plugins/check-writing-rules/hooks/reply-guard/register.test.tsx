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

const slopRuns: string[][] = []
let slop: (stdin: string) => any = () => ({ value: { exitCode: 0, stdout: '{"problem":null,"digests":[]}', stderr: '' } })

function host(on: any, verdict: (stdin: string) => string) {
  on('process.run', (_: any, e: any) => {
    const argv: string[] = e.argv
    if (argv[2]?.endsWith('slopcheck-confirmed.py')) {
      slopRuns.push(argv)
      return slop(e.init.stdin)
    }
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


const DRAFT_BAD = 'Here it is.\n````\nIt is worth noting the fix.\n````'
const DRAFT_GOOD = 'Here it is.\n````\nThe fix is in.\n````'

test('a four-backtick draft with a slopcheck hit is retried and the bad text is never shown', async ($, on) => {
  const session = mock.session(on)
  const seen: string[] = []
  bottom(on, [DRAFT_BAD, DRAFT_GOOD], seen)
  host(on, () => '')
  slop = stdin => {
    const bad = JSON.parse(stdin).raw.includes('worth noting')
    return { value: { exitCode: 0, stdout: JSON.stringify({ problem: bad ? 'A draft has a slopcheck hit: filler.' : null, digests: [] }), stderr: '' } }
  }
  const { shown } = await run($)
  expect(seen).toEqual([DRAFT_BAD, DRAFT_GOOD])
  expect(shown).toEqual([DRAFT_GOOD])
  expect(JSON.stringify(session.appended()[0].message)).toContain('A draft has a slopcheck hit')
})

test('a reply with no draft block spawns no slopcheck run', async ($, on) => {
  const seen: string[] = []
  slopRuns.length = 0
  bottom(on, ['Plain answer.\n```\ncode\n```'], seen)
  host(on, () => '')
  await run($)
  expect(slopRuns.length).toBe(0)
})

test('a failing slopcheck runner lets the reply through', async ($, on) => {
  const seen: string[] = []
  bottom(on, [DRAFT_BAD], seen)
  host(on, () => '')
  slop = () => ({ value: { exitCode: 1, stdout: '', stderr: 'boom' } })
  const { shown } = await run($)
  expect(shown).toEqual([DRAFT_BAD])
  expect(seen.length).toBe(1)
})

const UNSTAMPED = 'Here it is.\n````\nThe fix is in.\n````'
const STAMPED = 'Here it is.\n````\nThe fix has landed.\n````'
const QUOTED = 'Here it is.\n> The fix is in.'

function digestOnly() {
  slop = stdin => {
    const stamped = JSON.parse(stdin).raw.includes('landed')
    return { value: { exitCode: 0, stdout: JSON.stringify({ problem: null, digests: [stamped ? 'd-stamped' : 'd-unstamped'] }), stderr: '' } }
  }
}

function skipValue(name: string, skip: boolean) {
  if (name !== 'CLAUDE_SKIP_WRITING_CHECKS') return undefined
  return skip ? '1' : undefined
}

function stampStore(on: any, digests: string[] | undefined, skip = false) {
  on('store.get', () => ({ value: digests?.map(digest => ({ digest })) }))
  on('env.get', (_: any, e: any) => ({ value: skipValue(e.name, skip) }))
}

test('a fenced draft with no critic stamp is retried and the unstamped text is never shown', async ($, on) => {
  const session = mock.session(on)
  const seen: string[] = []
  bottom(on, [UNSTAMPED, STAMPED], seen)
  host(on, () => '')
  digestOnly()
  stampStore(on, ['d-stamped'])
  const { shown } = await run($)
  expect(seen).toEqual([UNSTAMPED, STAMPED])
  expect(shown).toEqual([STAMPED])
  expect(JSON.stringify(session.appended()[0].message)).toContain('no critic stamp')
})

test('a blockquote draft needs no critic stamp', async ($, on) => {
  const seen: string[] = []
  bottom(on, [QUOTED], seen)
  host(on, () => '')
  digestOnly()
  stampStore(on, [])
  const { shown } = await run($)
  expect(shown).toEqual([QUOTED])
  expect(seen.length).toBe(1)
})

test('CLAUDE_SKIP_WRITING_CHECKS lets an unstamped fenced draft through', async ($, on) => {
  const seen: string[] = []
  bottom(on, [UNSTAMPED], seen)
  host(on, () => '')
  digestOnly()
  stampStore(on, [], true)
  const { shown } = await run($)
  expect(shown).toEqual([UNSTAMPED])
  expect(seen.length).toBe(1)
})

test('a missing stamp store lets the draft through', async ($, on) => {
  const seen: string[] = []
  bottom(on, [UNSTAMPED], seen)
  host(on, () => '')
  digestOnly()
  stampStore(on, undefined)
  const { shown } = await run($)
  expect(shown).toEqual([UNSTAMPED])
  expect(seen.length).toBe(1)
})
