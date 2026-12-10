import { expect, test } from 'claude-code/testing'

const OPEN = 'mcp__open-diffs-in-zed__open-zed-diff'

const ok = (stdout = '', exitCode = 0, stderr = '') => ({ value: { exitCode, stdout, stderr, isStdoutTruncated: false, isStderrTruncated: false } })


function diffHarness(on: any, numstat: string, missing: string[] = []) {
  const written: string[] = []
  const argvs: string[][] = []
  on('session.info', () => ({ value: { scratchpadDir: '/scratch' } }))
  on('fs.write', (_: unknown, e: { path: string }) => { written.push(e.path); return { value: undefined } })
  on('process.run', (_: unknown, e: { argv: string[] }) => {
    argvs.push([...e.argv])
    const [cmd, sub, flag, rev] = e.argv
    const isGit = cmd === 'git'
    if (isGit) {
      if (sub === 'diff') return ok(numstat)
      if (sub === 'cat-file') return ok('', missing.includes(String(rev ?? flag)) ? 1 : 0)
      if (sub === 'show') return ok('content')
    }
    return ok()
  })
  return { written, argvs }
}

test('open-zed-diff snapshots only text files and opens one Zed diff', async ($, on) => {
  const { written, argvs } = diffHarness(on, '3\t1\ta.ts\n-\t-\timg.png\n9\t9\tbun.lock\n')
  const out = await $.tool.call({ tool: OPEN, from: 'main', to: 'HEAD', name: 'pr-1' } as any)
  expect(written.sort()).toEqual(['/scratch/zed-diff/.zed/settings.json', '/scratch/zed-diff/pr-1/after/a.ts', '/scratch/zed-diff/pr-1/before/a.ts'])
  expect(argvs.at(-1)?.slice(3)).toEqual(['sh', '/scratch/zed-diff', '-n', 'pr-1'])
  await $.tool.call({ tool: OPEN, from: 'main', to: 'HEAD', name: 'pr-2' } as any)
  expect(argvs.at(-1)?.slice(3)).toEqual(['sh', '/scratch/zed-diff', '-e', 'pr-2'])
  const text = JSON.stringify(out)
  expect(text).toMatch(/img\.png/)
  expect(text).toMatch(/bun\.lock/)
})



test('open-zed-diff reports a failing git range', async ($, on) => {
  on('process.run', () => ok('', 128, 'bad revision'))
  const out = await $.tool.call({ tool: OPEN, from: 'nope' } as any)
  expect(JSON.stringify(out)).toMatch(/bad revision/)
})

for (const command of ['zed review.diff']) {

  test(`with watch off, ${command} is denied naming open-zed-diff`, { options: { watch: false } }, async ($, on) => {
    on('tool.call', () => ({ result: {} }))
    const out = await $.tool.call({ tool: 'Bash', command })
    expect(out.deny).toMatch(/open-zed-diff/)
  })
}

for (const command of ['zed --diff before after']) {
  test(`${command} is not touched`, { options: { watch: false } }, async ($, on) => {
    on('tool.call', () => ({ result: {} }))
    const out = await $.tool.call({ tool: 'Bash', command })
    expect(out.deny).toBeUndefined()
  })
}
