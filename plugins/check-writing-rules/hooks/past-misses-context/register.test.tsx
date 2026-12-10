import { expect, test } from 'claude-code/testing'
import { PHRASES } from './phrases'

const REPEATS = 'tag  seen  layers so far\nnarrow-check-claimed-broad  10  judgement'

function host(on: any, runs: any[][]) {
  on('env.get', () => ({ value: '/home/x' }))
  on('process.run', (_: any, e: any) => {
    runs.push(e.argv)
    const stdout = e.argv.includes('repeats') ? REPEATS : ''
    return { value: { exitCode: 0, stdout, stderr: '' } }
  })
}

function bottom(on: any, seen: any[]) {
  on('prompt.submit', (_: any, e: any) => {
    seen.push(e)
    return { text: e.text, context: e.context }
  })
}

const submitted = (text: string) => ({ text, wait: false, origin: { kind: 'composer' } as const })

const live = { options: { mode: 'live' } }

for (const p of PHRASES.slice(0, 2)) {
  test(`live: "${p.name}" hit adds the skill and the repeats as context`, live, async ($, on) => {
    const runs: any[][] = []
    const seen: any[] = []
    host(on, runs)
    bottom(on, seen)
    const result = await $.prompt.submit(submitted(p.hit))
    const context = (result.context ?? []).join('\n')
    expect(context).toContain('learn-from-misses')
    expect(context).toContain(REPEATS)
    expect(seen[0].text).toBe(p.hit)
    expect(result.drop).toBeUndefined()
    expect(runs.some(a => a.some(part => part.endsWith('/hooks/lib/miss-ledger.py')))).toBe(true)
  })

  test(`live: "${p.name}" miss adds nothing and runs nothing`, live, async ($, on) => {
    const runs: any[][] = []
    const seen: any[] = []
    host(on, runs)
    bottom(on, seen)
    const result = await $.prompt.submit(submitted(p.miss))
    expect(result.context ?? []).toEqual([])
    expect(runs).toEqual([])
    expect(seen[0].text).toBe(p.miss)
  })
}


test('live: a failing ledger still adds the skill pointer and never blocks', live, async ($, on) => {
  on('process.run', () => {
    throw new Error('no python')
  })
  bottom(on, [])
  const result = await $.prompt.submit(submitted('not what I asked'))
  expect((result.context ?? []).join('\n')).toContain('learn-from-misses')
  expect(result.drop).toBeUndefined()
})


test('live: a hit from a plugin-submitted prompt adds nothing', live, async ($, on) => {
  const runs: any[][] = []
  host(on, runs)
  bottom(on, [])
  const result = await $.prompt.submit({ text: 'You did it again', wait: false, origin: { kind: 'plugin' } } as any)
  expect(result.context ?? []).toEqual([])
  expect(runs).toEqual([])
})

test('live: a composer prompt that quotes a plugin message adds nothing', live, async ($, on) => {
  const runs: any[][] = []
  host(on, runs)
  bottom(on, [])
  const result = await $.prompt.submit(submitted('The writing plugin sent a message: write it again, you did it again'))
  expect(result.context ?? []).toEqual([])
  expect(runs).toEqual([])
})
