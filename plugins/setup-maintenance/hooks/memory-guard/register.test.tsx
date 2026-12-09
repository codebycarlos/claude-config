import { expect, test } from 'claude-code/testing'

const MEM = '/x/projects/p/memory/note.md'
const GUIDE = 'GUIDE TEXT'

function host(on: any, ran: any[] = []) {
  on('fs.read', () => ({ value: GUIDE }))
  on('tool.call', (_: any, e: any) => {
    ran.push(e)
    return { result: {} }
  })
}

test('a feedback memory write gets the warning and the guide as context', async ($, on) => {
  host(on)
  const r = await $.tool.call({ tool: 'Write', file_path: MEM, content: 'type: feedback\nalways run git status' })
  const ctx = (r.context ?? []).join('\n')
  expect(ctx).toContain('looks like a way of working')
  expect(ctx).toContain(GUIDE)
})

test('a plain personal memory still gets the guide, with the check line', async ($, on) => {
  host(on)
  const r = await $.tool.call({ tool: 'Write', file_path: MEM, content: 'The author likes tea.' })
  const ctx = (r.context ?? []).join('\n')
  expect(ctx).toContain('Check this one is personal or temporary')
  expect(ctx).toContain(GUIDE)
})

test('MEMORY.md and non-memory writes add nothing and the call goes through', async ($, on) => {
  const ran: any[] = []
  host(on, ran)
  const a = await $.tool.call({ tool: 'Write', file_path: '/x/projects/p/memory/MEMORY.md', content: 'always' })
  const b = await $.tool.call({ tool: 'Write', file_path: '/x/src/a.ts', content: 'always' })
  expect(a.context ?? []).toEqual([])
  expect(b.context ?? []).toEqual([])
  expect(ran.length).toBe(2)
})

test('a Bash write into a memory folder is caught', async ($, on) => {
  host(on)
  const r = await $.tool.call({ tool: 'Bash', command: `echo "never do x" > ${MEM}` })
  expect((r.context ?? []).join('\n')).toContain('memory-guard')
})

test('an unreadable guide never blocks the call', async ($, on) => {
  on('fs.read', () => {
    throw new Error('gone')
  })
  on('tool.call', () => ({ result: {} }))
  const r = await $.tool.call({ tool: 'Write', file_path: MEM, content: 'x' })
  expect(r.deny).toBeUndefined()
})
