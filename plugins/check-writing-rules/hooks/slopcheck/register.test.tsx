import { expect, test } from 'claude-code/testing'

type World = {
  files?: Record<string, string>
  stamped?: string[]
  hit?: RegExp
  skip?: boolean
  toplevel?: string
  liveBody?: string
  helperExit?: number
  noStore?: boolean
}

const HOME = '/home/h'
const SHORT = 'fix: keep the compact widget at one size across restarts'
const LONG = Array(120).fill('word').join(' ')
const LONG_UNSTAMPED = LONG + ' Unstamped.'
const REVIEW_ONE = 'Could this helper move into the shared module with the others?\n'
const REVIEW_TWO = 'Nitpick\n\nThis class looks unused now the margin has moved to the wrapper.\n'
const UNSTAMPED = 'Is this still needed here?\n'

const fake = (text: string) => 'd:' + text.split(/\s+/).filter(Boolean).join(' ')

const payload = (bodies: string[], event?: string) =>
  JSON.stringify({ commit_id: 'abc', ...(event ? { event } : {}), comments: bodies.map(body => ({ path: 'a.rb', line: 1, side: 'RIGHT', body })) })

const FILES: Record<string, string> = {
  '/w/short.txt': SHORT + '\n',
  '/w/long.txt': LONG + '\n',
  '/w/long-unstamped.txt': LONG_UNSTAMPED + '\n',
  '/w/two-stamped.json': payload([REVIEW_ONE, REVIEW_TWO]),
  '/w/one-unstamped.json': payload([REVIEW_ONE, UNSTAMPED]),
  '/w/submitted.json': payload([REVIEW_ONE, UNSTAMPED], 'COMMENT'),
}

const STAMPED = [SHORT, LONG, REVIEW_ONE, REVIEW_TWO]

async function setup($: any, on: any, world: World = {}) {
  const seen = { helper: [] as any[], run: [] as string[][], stdin: [] as Array<string | undefined>, stored: [] as Array<[string, unknown]>, registered: [] as any[] }
  const files = { ...FILES, ...(world.files ?? {}) }
  const stamps = (world.stamped ?? STAMPED).map(text => ({ digest: fake(text) }))
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  on('tool.register', (_: any, e: any) => {
    seen.registered.push(e.name)

    return { value: { tool: 'mcp__check-writing-rules__slopcheck' } }
  })
  on('env.get', (_: any, e: any) => ({ value: e.name === 'HOME' ? HOME : e.name === 'CLAUDE_SKIP_WRITING_CHECKS' && world.skip ? '1' : undefined }))
  on('store.get', () => ({ value: world.noStore ? undefined : stamps }))
  on('store.set', (_: any, e: any) => {
    seen.stored.push([e.key, e.value])

    return { value: undefined }
  })
  on('fs.stat', (_: any, e: any) => (e.path in files ? { value: { kind: 'file', size: files[e.path]!.length, mtimeMs: 0, isLink: false } } : { deny: 'ENOENT' }))
  on('fs.read', (_: any, e: any) => (e.path in files ? { value: files[e.path]! } : { deny: 'ENOENT' }))
  on('process.run', (_: any, e: any) => {
    const argv = [...e.argv] as string[]
    seen.run.push(argv)
    seen.stdin.push(e.init?.stdin)
    if (argv.some(part => part.endsWith('slopcheck-confirmed.py'))) {
      const input = JSON.parse(e.init.stdin)
      seen.helper.push(input)
      const phrase = world.hit && world.hit.test(input.text)

      return {
        value: {
          exitCode: world.helperExit ?? 0,
          stdout: JSON.stringify({ problem: phrase ? input.label + ' has a slopcheck hit: filler, "delve". Instead: say the thing.' : null, digests: [fake(input.raw), fake(input.stampText)] }),
          stderr: '',
        },
      }
    }
    if (argv[0] === 'git') {
      return { value: { exitCode: 0, stdout: (world.toplevel ?? '/Users/x/Code/example') + '\n', stderr: '' } }
    }
    if (argv[0] === 'gh') {
      return { value: { exitCode: 0, stdout: world.liveBody ?? '', stderr: '' } }
    }
    if (argv.some(part => part.endsWith('slopcheck.py'))) {
      return { value: { exitCode: 1, stdout: 'line 1: a hit', stderr: '' } }
    }

    return { value: { exitCode: 0, stdout: 'Flesch 61', stderr: '' } }
  })
  on('tool.call', () => ({ result: {} }))
  await $.session.start({ cwd: '/Users/x/Code/example', surface: 'terminal', isInteractive: true })

  return seen
}

const call = ($: any, input: Record<string, unknown>): Promise<any> => $.tool.call(input)

const reasonOf = (answer: any): string => answer.deny ?? ''

const REVIEWS = 'gh api --method POST /repos/o/r/pulls/1/reviews --input '
const GRAPHQL = (name: string) => 'gh api graphql -f query=\'mutation { ' + name + '(input: {body: "Is this still needed here?"}) { clientMutationId } }\''
const SLACK = 'mcp__claude_ai_Slack__slack_send_message'

const CASES: Array<[string, 'allow' | 'deny', string, string, Record<string, unknown>]> = [
  ['a plain command', 'allow', '', 'Bash', { command: 'ls -la' }],
  ['an unstamped commit', 'deny', 'no critic stamp', 'Bash', { command: 'git commit -m "chore: tidy the helper"' }],
  ['a stamped inline commit', 'allow', '', 'Bash', { command: 'git commit -m "' + SHORT + '"' }],
  ['a commit file past the ceiling', 'deny', 'ceiling of 105 for a commit', 'Bash', { command: 'git commit -F /w/long.txt' }],
  ['an unstamped Slack message', 'deny', 'no critic stamp', SLACK, { channel: 'C1', text: 'on it, pushing in a bit' }],
  ['a pending review of unstamped comments', 'allow', '', 'Bash', { command: REVIEWS + '/w/one-unstamped.json' }],
  ['a submitted review', 'deny', 'no critic stamp', 'Bash', { command: REVIEWS + '/w/submitted.json' }],
  ['a PATCH of a comment', 'deny', 'no critic stamp', 'Bash', { command: "gh api --method PATCH /repos/o/r/pulls/comments/9 -f body='Is this still needed here?'" }],
  ['an unreadable body file', 'deny', 'names a body file the guard cannot read: /w/missing.md', 'Bash', { command: 'gh pr create --title t --body-file /w/missing.md' }],
]

for (const [name, want, fragment, tool, input] of CASES) {
  test('the guard: ' + name + ' is ' + (want === 'allow' ? 'allowed' : 'refused'), async ($, on) => {
    await setup($, on)
    const answer: any = await call($, { tool, ...input })
    if (want === 'allow') {
      expect(answer.deny).toBeUndefined()
    } else {
      expect(reasonOf(answer)).toContain(fragment)
    }
  })
}

test('a confirmed phrasing is refused before the stamp is looked at', async ($, on) => {
  await setup($, on, { hit: /delve/ })
  const answer: any = await call($, { tool: 'Bash', command: 'git commit -m "fix: delve into the widget\n\nIt moves."' })
  expect(reasonOf(answer)).toContain('This commit message has a slopcheck hit')
  expect(reasonOf(answer)).not.toContain('no critic stamp')
})

test('a stamped message with a phrasing hit is still refused', async ($, on) => {
  await setup($, on, { hit: /compact/ })
  const answer: any = await call($, { tool: 'Bash', command: 'git commit -m "' + SHORT + '"' })
  expect(reasonOf(answer)).toContain('slopcheck hit')
})


test('a commit in the setup repo skips the stamp and checks the phrasing for chat', async ($, on) => {
  const seen = await setup($, on, { toplevel: '/Users/x/Code/claude-config' })
  const answer: any = await call($, { tool: 'Bash', command: 'git commit -m "chore: tidy the helper"' })
  expect(answer.deny).toBeUndefined()
  expect(seen.helper.at(-1).dest).toBe('chat')
})



test('the skip switch skips every check', async ($, on) => {
  const seen = await setup($, on, { skip: true })
  const answer: any = await call($, { tool: 'Bash', command: 'git commit -m "chore: tidy the helper"' })
  expect(answer.deny).toBeUndefined()
  expect(seen.helper.length).toBe(0)
})

test('the skip switch in the command skips every check', async ($, on) => {
  const seen = await setup($, on, {})
  const answer: any = await call($, { tool: 'Bash', command: 'CLAUDE_SKIP_WRITING_CHECKS=1 git commit -m "chore: tidy the helper"' })
  expect(answer.deny).toBeUndefined()
  expect(seen.helper.length).toBe(0)
})







test('a helper that fails lets the call through', async ($, on) => {
  await setup($, on, { helperExit: 1 })
  const answer: any = await call($, { tool: SLACK, channel: 'C1', text: 'on it, pushing in a bit' })
  expect(answer.deny).toBeUndefined()
})

const PAGE = '<h2>Files</h2><table>' + Array.from({ length: 12 }, (_, i) => '<tr><td>File ' + i + '</td><td>Does thing ' + i + '.</td></tr>').join('') + '</table><ul>' + Array.from({ length: 8 }, (_, i) => '<li>Item ' + i + ' reads fine.</li>').join('') + '</ul>'
const BIG_TABLE = '<table>' + Array.from({ length: 400 }, (_, i) => '<tr><td>cell ' + i + '</td></tr>').join('') + '</table><p>Short note.</p>'
const BIG_PAGE = '<p>' + Array(2400).fill('word').join(' ') + '</p>'


test('a published page with no stamp is refused', async ($, on) => {
  await setup($, on, { files: { '/w/page.html': PAGE } })
  const answer: any = await call($, { tool: 'Artifact', file_path: '/w/page.html' })
  expect(reasonOf(answer)).toContain('This page has no critic stamp')
})







test('the slopcheck tool checks text for a destination and scores it', async ($, on) => {
  const seen = await setup($, on)
  await call($, { tool: 'mcp__check-writing-rules__slopcheck', text: 'Draft text.', for: 'slack' })
  const argvs = seen.run.map(argv => argv.join(' '))
  expect(argvs.some(argv => argv.startsWith('python3 ') && argv.endsWith('/hooks/lib/slopcheck.py --for slack -'))).toBe(true)
  expect(argvs.some(argv => argv.startsWith('python3 ') && argv.endsWith('/hooks/lib/readability.py -'))).toBe(true)
  expect(seen.stdin.filter(stdin => stdin === 'Draft text.').length).toBe(2)
})



