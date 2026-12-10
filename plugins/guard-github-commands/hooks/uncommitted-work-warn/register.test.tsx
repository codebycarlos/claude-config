import { expect, test } from 'claude-code/testing'
import { arrange, HOME, type Host } from '../bash-command-common/testing'

const CONFIG = `${HOME}/Code/claude-config`
const APP = `${HOME}/Code/app`

const world = (status: Record<string, string>): Host => ({
  dirs: [CONFIG, APP],
  cwd: APP,
  proc: (argv, cwd) => {
    const args = argv.slice(argv.indexOf('-C') + 2)
    const root = argv[argv.indexOf('-C') + 1]
    if (args[0] === 'rev-parse' && args[1] === '--show-toplevel') return { stdout: APP }
    if (args[0] === 'worktree') return { stdout: `worktree ${root}\n` }
    if (args[0] === 'status') return { stdout: status[root ?? ''] ?? '' }
    if (args[0] === 'rev-parse') return { stdout: 'main\n' }
    return undefined
  },
})

const done = { answer: '', durationMs: 1, isAborted: false, turnId: 't', reason: 'answer' } as const

function listen($: any, on: any) {
  const prompts: string[] = []
  on('turn.complete', (_: unknown, e: { answer: string }) => ({ text: e.answer }))
  on('prompt.submit', (_: unknown, e: { text: string }) => {
    prompts.push(e.text)
    return { text: e.text }
  })
  return prompts
}

test('a config-repo file this session wrote and left dirty starts one follow-up turn', async ($, on) => {
  arrange($, on, world({ [CONFIG]: ' M plugins/x.ts\n' }))
  const prompts = listen($, on)
  await $.tool.call({ tool: 'Edit', file_path: `${CONFIG}/plugins/x.ts`, old_string: 'a', new_string: 'b' })
  await $.turn.complete(done)
  await new Promise(r => setTimeout(r, 50))
  expect(prompts.length).toBe(1)
  expect(prompts[0]).toContain('1 file this session changed is not committed:')
  expect(prompts[0]).toContain('claude-config (main): plugins/x.ts')
})

test('it fires once per author prompt, and again after the next one', async ($, on) => {
  arrange($, on, world({ [CONFIG]: ' M plugins/x.ts\n' }))
  const prompts = listen($, on)
  await $.tool.call({ tool: 'Write', file_path: `${CONFIG}/plugins/x.ts`, content: 'b' })
  await $.turn.complete(done)
  await $.turn.complete(done)
  await new Promise(r => setTimeout(r, 50))
  expect(prompts.length).toBe(1)
  await $.prompt.submit({ text: 'carry on', origin: { kind: 'composer' } })
  await $.turn.complete(done)
  await new Promise(r => setTimeout(r, 50))
  expect(prompts.filter(text => text.includes('not committed'))).toHaveLength(2)
})

test('a dirty file this session did not write is not reported', async ($, on) => {
  arrange($, on, world({ [CONFIG]: ' M plugins/other.ts\n' }))
  const prompts = listen($, on)
  await $.tool.call({ tool: 'Edit', file_path: `${CONFIG}/plugins/x.ts`, old_string: 'a', new_string: 'b' })
  await $.turn.complete(done)
  await new Promise(r => setTimeout(r, 50))
  expect(prompts).toEqual([])
})

test('a session with no writes reports nothing', async ($, on) => {
  arrange($, on, world({ [CONFIG]: ' M plugins/x.ts\n' }))
  const prompts = listen($, on)
  await $.turn.complete(done)
  expect(prompts).toEqual([])
})

test('an ordinary repo file is reported only once it survives a turn boundary; AGENTS.md never', async ($, on) => {
  arrange($, on, world({ [APP]: ' M src/a.ts\n M AGENTS.md\n' }))
  const prompts = listen($, on)
  await $.tool.call({ tool: 'Edit', file_path: `${APP}/src/a.ts`, old_string: 'a', new_string: 'b' })
  await $.tool.call({ tool: 'Edit', file_path: `${APP}/AGENTS.md`, old_string: 'a', new_string: 'b' })
  await $.turn.complete(done)
  await new Promise(r => setTimeout(r, 50))
  expect(prompts).toEqual([])
  await $.turn.complete(done)
  await new Promise(r => setTimeout(r, 50))
  expect(prompts.length).toBe(1)
  expect(prompts[0]).toContain('app (main): src/a.ts')
  expect(prompts[0]).not.toContain('AGENTS')
})
