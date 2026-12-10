import { expect, test } from 'claude-code/testing'

const HOME = '/home/h'
const PROSE = Array(130).fill('word').join(' ') + ' The cat sat on the mat.'
const SHORT = 'a few words only'

type World = { files?: Record<string, string>; answer?: string; state?: string; fail?: boolean }

async function setup($: any, on: any, world: World = {}) {
  const seen = { ran: [] as string[][], stdin: [] as string[], written: {} as Record<string, string> }
  const files: Record<string, string> = { '/w/a.md': PROSE, '/w/short.md': SHORT, '/w/a.ts': PROSE, '/w/README.md': PROSE, ...(world.files ?? {}) }
  if (world.state) {
    files[HOME + '/.claude/run/concision-state.json'] = world.state
  }
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  on('tool.register', () => ({ value: { tool: 'mcp__check-writing-rules__slopcheck' } }))
  on('env.get', (_: any, e: any) => ({ value: e.name === 'HOME' ? HOME : undefined }))
  on('clock.now', () => ({ value: 1_000_000_000_000 }))
  on('fs.read', (_: any, e: any) => (e.path in files ? { value: files[e.path]! } : { deny: 'ENOENT' }))
  on('fs.write', (_: any, e: any) => {
    seen.written[e.path] = e.text
    return { value: undefined }
  })
  on('process.run', (_: any, e: any) => {
    seen.ran.push([...e.argv])
    seen.stdin.push(e.init?.stdin ?? '')
    if (world.fail) {
      throw new Error('spawn failed')
    }
    return { value: { exitCode: 0, stdout: world.answer ?? 'OK', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('tool.call', () => ({ result: {}, text: 'ok' }))
  await $.session.start({ cwd: '/w', surface: 'terminal', isInteractive: true })
  return seen
}

const write = ($: any, path: string): Promise<any> => $.tool.call({ tool: 'Write', file_path: path, content: 'x' })

test('prose over the size floor is graded on Haiku and a grounded line comes back as context', async ($, on) => {
  const seen = await setup($, on, { answer: 'Cut "The cat sat on the mat" as filler.\nCut "nothing in the text here" for padding.' })
  const out = await write($, '/w/a.md')
  expect(seen.ran.length).toBe(1)
  expect(seen.ran[0]).toContain('claude-haiku-4-5')
  expect(seen.stdin[0]).toContain('<text>\n' + PROSE)
  expect(out.context?.[0]).toContain('Concision check on a.md')
  expect(out.context?.[0]).toContain('The cat sat on the mat')
  expect(out.context?.[0]).not.toContain('nothing in the text here')
})

test('an OK verdict adds no context and saves the state', async ($, on) => {
  const seen = await setup($, on)
  const out = await write($, '/w/a.md')
  expect(out.context).toBeUndefined()
  const saved = JSON.parse(seen.written[HOME + '/.claude/run/concision-state.json']!)
  expect(saved['/w/a.md'].count).toBe(1)
  expect(saved['/w/a.md'].digest).toHaveLength(16)
})

for (const [name, path] of [['short prose', '/w/short.md'], ['code', '/w/a.ts'], ['a reference file', '/w/README.md']] as const) {
  test(`${name} is not graded`, async ($, on) => {
    const seen = await setup($, on)
    await write($, path)
    expect(seen.ran.length).toBe(0)
  })
}

test('unchanged text is not graded twice', async ($, on) => {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(PROSE))
  const digest = [...new Uint8Array(bytes)].map(x => x.toString(16).padStart(2, '0')).join('').slice(0, 16)
  const seen = await setup($, on, { state: JSON.stringify({ '/w/a.md': { digest, count: 1, last: 1_000_000_000, lines: [] } }) })
  await write($, '/w/a.md')
  expect(seen.ran.length).toBe(0)
})

test('a file graded twice inside the cooldown is not graded a third time', async ($, on) => {
  const seen = await setup($, on, { state: JSON.stringify({ '/w/a.md': { digest: 'old', count: 2, last: 1_000_000_000 - 10, lines: [] } }) })
  await write($, '/w/a.md')
  expect(seen.ran.length).toBe(0)
})

test('the count resets after the cooldown', async ($, on) => {
  const seen = await setup($, on, { state: JSON.stringify({ '/w/a.md': { digest: 'old', count: 2, last: 1_000_000_000 - 2000, lines: [] } }) })
  await write($, '/w/a.md')
  expect(seen.ran.length).toBe(1)
})

test('a failing grader never interrupts the write', async ($, on) => {
  await setup($, on, { fail: true })
  const out = await write($, '/w/a.md')
  expect(out.deny).toBeUndefined()
  expect(out.context).toBeUndefined()
})
