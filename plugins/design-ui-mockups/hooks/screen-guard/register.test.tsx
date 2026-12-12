import { expect, test } from 'claude-code/testing'
import { realpath, shlexSplit, simpleCommands } from './logic'

const HOME = '/Users/x'

async function setup($: any, on: any, fail = false) {
  on('session.root', () => {
    if (fail) {
      throw new Error('boom')
    }
    return { value: '/Users/x/Code/app' }
  })
  on('tool.check', () => ({ decision: 'allow' }))
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  on('env.get', (_: any, e: any) => ({ value: e.name === 'HOME' ? HOME : undefined }))
  on('fs.stat', (_: any, e: any) => {
    // /tmp is a link to /private/tmp, /Users/x/Code and /private/tmp exist
    const links: Record<string, string> = { '/tmp': '/private/tmp', '/Users/x/Code': '/Users/x/Code', '/Users/x': '/Users/x', '/private/tmp': '/private/tmp', '/Users': '/Users', '/private': '/private' }
    const landed = links[e.path as string]
    return landed ? { value: { kind: 'dir', size: 0, mtimeMs: 0, isLink: false, realPath: landed } } : { deny: 'ENOENT' }
  })
  await $.session.start({ cwd: '/Users/x/Code/app', surface: 'terminal', isInteractive: true })
}

const check = ($: any, tool: string, input: Record<string, unknown>) => $.tool.check({ tool, input })

const FWD = 'let w = NSWindow(); w.makeKeyAndOrderFront(nil)'

const CASES: Array<[string, string, Record<string, unknown>, 'ask' | 'deny' | 'allow']> = [
  ['plain ls', 'Bash', { command: 'ls -la' }, 'allow'],
  ['zed', 'Bash', { command: 'zed .' }, 'ask'],
  ['editor after &&', 'Bash', { command: 'cd x && code .' }, 'ask'],
  ['open a url', 'Bash', { command: 'open https://example.com' }, 'ask'],
  ['open a path with a full binary path', 'Bash', { command: '/usr/bin/open f.png' }, 'ask'],
  ['open a background app', 'Bash', { command: 'open -g -a Foo.app' }, 'allow'],
  ['open an app in front', 'Bash', { command: 'open -a Foo' }, 'ask'],
  ['open named in a quoted string', 'Bash', { command: "echo 'open x'" }, 'allow'],
  ['open named after a comment mark', 'Bash', { command: 'echo hi # open x' }, 'allow'],
  ['an editor after a hash inside a word', 'Bash', { command: 'echo a#b; zed f' }, 'ask'],
  ['a headed browser', 'Bash', { command: 'npx playwright test --headed' }, 'ask'],
  ['a unterminated quote falls back to splitting', 'Bash', { command: 'echo "x; zed f' }, 'ask'],
  ['a SCREEN_OK variable does not skip the ask', 'Bash', { command: 'SCREEN_OK=1 open https://example.com' }, 'ask'],
  ['a SCREEN_OK variable does not skip the refusal', 'Bash', { command: `SCREEN_OK=1 cat > /tmp/a.swift <<'EOF'\n${FWD}\nEOF\nswiftc /tmp/a.swift` }, 'deny'],
  ['window code in a heredoc in /tmp', 'Bash', { command: `cat > /tmp/a.swift <<'EOF'\n${FWD}\nEOF\nswiftc /tmp/a.swift` }, 'deny'],
  ['window code written inside a Code checkout', 'Bash', { command: `cat > ~/Code/app/a.swift <<'EOF'\n${FWD}\nEOF` }, 'allow'],
  ['window code written by Write to /tmp', 'Write', { file_path: '/tmp/a.swift', content: FWD }, 'deny'],
  ['window code in a relative path outside Code', 'Write', { file_path: '../../../elsewhere/a.swift', content: FWD }, 'deny'],
  ['window code written to a ~ path in a checkout', 'Write', { file_path: '~/Code/app/a.swift', content: FWD }, 'allow'],
  ['window code in a dot-dot path that leaves Code', 'Write', { file_path: '/Users/x/Code/app/../../a.swift', content: FWD }, 'deny'],
  ['window code in a new file in a checkout', 'Write', { file_path: '/Users/x/Code/app/new/a.swift', content: FWD }, 'allow'],
  ['window code in an Edit', 'Edit', { file_path: '/private/tmp/a.m', new_string: 'NSApp.activate(ignoringOtherApps: true)' }, 'deny'],
  ['a markdown file naming the call', 'Write', { file_path: '/tmp/a.md', content: FWD }, 'allow'],
  ['a code file with no window call', 'Write', { file_path: '/tmp/a.ts', content: 'export {}' }, 'allow'],
  ['an artifact open', 'Artifact', { action: 'open', url: 'u' }, 'ask'],
  ['an artifact publish', 'Artifact', { action: 'publish', file_path: 'a.html' }, 'allow'],
  ['a browser navigate', 'mcp__claude-in-chrome__navigate', { url: 'https://x' }, 'ask'],
  ['a browser tab', 'mcp__claude-in-chrome__tabs_create_mcp', {}, 'ask'],
  ['the Zed diff tool', 'mcp__open-diffs-in-zed__open-zed-diff', { from: 'main' }, 'ask'],
]

for (const [name, tool, input, want] of CASES) {
  test(`screen guard: ${name} is ${want}`, async ($, on) => {
    await setup($, on)
    const answer: any = await check($, tool, input)
    expect(answer.decision).toBe(want)
  })
}

test('screen guard: a failure refuses the call', async ($, on) => {
  await setup($, on, true)
  const answer: any = await check($, 'Write', { file_path: '/tmp/a.swift', content: FWD })
  expect(answer.decision).toBe('deny')
  expect(answer.reason).toContain('screen guard failed')
})

const SPLITS: Array<[string, string[][]]> = [
  ['ls -la', [['ls', '-la']]],
  ['cd x && code .', [['cd', 'x'], ['code', '.']]],
  ['echo "a;b" | cat', [['echo', 'a;b'], ['cat']]],
  ["echo 'open x'", [['echo', 'open x']]],
  ['x\\ y open', [['x y', 'open']]],
  ['a;;b', [['a'], ['b']]],
  ['a && b || c', [['a'], ['b'], ['c']]],
  ['ls\nopen f', [['ls'], ['open', 'f']]],
  ['echo "q\\"x" ; open', [['echo', 'q"x'], ['open']]],
  ['echo "a\\nb"', [['echo', 'a\\nb']]],
  ['', []],
  ["echo ''", [['echo']]],
  ['sleep 1&open x', [['sleep', '1'], ['open', 'x']]],
  ['echo "unterminated', [['echo', '"unterminated']]],
  ['echo foo\\', [['echo', 'foo\\']]],
  ['# c\nopen x', [['open', 'x']]],
  ['FOO=1 open -g f.app', [['FOO=1', 'open', '-g', 'f.app']]],
  ['echo a#b; zed f', [['echo', 'a#b'], ['zed', 'f']]],
]

for (const [command, want] of SPLITS) {
  test(`shlex: ${JSON.stringify(command)}`, async () => {
    expect(simpleCommands(command)).toEqual(want)
  })
}

test('shlex: quotes group a word and the quote marks go', async () => {
  expect(shlexSplit(`a "b c" 'd e' f\\ g`)).toEqual(['a', 'b c', 'd e', 'f g'])
})

test('realpath: ~, dot-dot and a relative path', async () => {
  const env = { home: HOME, cwd: '/Users/x/Code/app', real: async (p: string) => (p === '/tmp' ? '/private/tmp' : ['/', '/Users', '/Users/x', '/Users/x/Code'].includes(p) ? p : undefined) }
  expect(await realpath('~/Code/a.swift', env)).toBe('/Users/x/Code/a.swift')
  expect(await realpath('../b/c.ts', env)).toBe('/Users/x/Code/b/c.ts')
  expect(await realpath('/tmp/q/r.m', env)).toBe('/private/tmp/q/r.m')
  expect(await realpath('/Users/x/Code/app/../../z', env)).toBe('/Users/x/z')
})
