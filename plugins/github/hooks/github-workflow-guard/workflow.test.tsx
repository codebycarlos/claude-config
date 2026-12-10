import { expect, test } from 'claude-code/testing'
import { arrange, verdict } from '../bash-command-common/testing'
import { githubCalls, isWrite } from './register'

const ENABLED = { '/work/.claude/settings.local.json': JSON.stringify({ enabledPlugins: { 'manage-team-pull-requests@some-marketplace': true } }) }
const CWD = '/work/repo/sub'
const LOADED = [{ role: 'assistant', text: '', toolUses: [{ tool_use_id: 't', tool: 'Skill', input: { skill: 'manage-team-pull-requests:manage-pull-requests' } }] }]

function session($: unknown, on: any, id: string, messages: unknown[] | (() => never) = [], files: Record<string, string> = ENABLED) {
  const world = arrange($, on, { files, cwd: CWD })
  on('session.id', () => ({ value: id }))
  on('session.messages', () => (typeof messages === 'function' ? messages() : { value: messages }))
  return world
}

test('the first read of a session carries the nudge and runs', async ($, on) => {
  const { bash } = session($, on, 'nudge-1')
  const first = await bash('gh pr view 1')
  expect(verdict(first)).toBe('allow')
  expect(first.context?.join('\n')).toMatch(/manage-pull-requests skill is not loaded/)
  const second = await bash('gh pr view 2')
  expect(second.context ?? []).toEqual([])
})

test('a write without the skill is refused', async ($, on) => {
  const { bash } = session($, on, 'write-1')
  for (const write of ['git push origin x', 'gh pr edit 3 --body-file b.md', 'gh api -X POST repos/o/r/issues/1/comments -f body=x']) {
    const result = await bash(write)
    expect([write, result.deny]).toEqual([write, 'This command writes to GitHub, and the manage-pull-requests skill is not loaded. Invoke it with the Skill tool, then run this command again.'])
  }
})

test('a write with the skill loaded passes', async ($, on) => {
  const { bash } = session($, on, 'loaded-1', LOADED)
  expect(verdict(await bash('git push origin x'))).toBe('allow')
})

test('a command that is not GitHub work is silent', async ($, on) => {
  const { bash } = session($, on, 'plain-1')
  const result = await bash('echo gh pr edit 3')
  expect(verdict(result)).toBe('allow')
  expect(result.context ?? []).toEqual([])
})

test('a project that does not enable the skill is left alone', async ($, on) => {
  const { bash } = session($, on, 'off-1', [], {})
  const result = await bash('git push origin x')
  expect(verdict(result)).toBe('allow')
  expect(result.context ?? []).toEqual([])
})

test('a failure inside the guard refuses the command', async ($, on) => {
  const { bash } = session($, on, 'boom-1', () => {
    throw new Error('boom')
  })
  const result = await bash('git push origin x')
  expect(result.deny).toMatch(/^github-workflow-guard failed/)
})

test('reads and writes are told apart', () => {
  const reads = ['pr view 1', 'pr list', 'pr checks', 'auth login', 'api repos/o/r/pulls', 'api -X GET repos/o/r', 'api graphql -f query=query{x}'.replace(' -f', ' --jq')]
  const writes = ['pr create', 'pr edit 3', 'pr comment 3', 'api -X POST repos/o/r/issues', 'api --method=PATCH x', 'api repos/o/r/issues -f body=x', 'api graphql -f query=mutation{x}']
  expect(reads.filter(command => isWrite(command.split(' ')))).toEqual([])
  expect(writes.filter(command => !isWrite(command.split(' ')))).toEqual([])
})

test('only a stage that is gh or git push counts', () => {
  expect(githubCalls('echo gh pr merge')).toEqual([])
  expect(githubCalls('FOO=1 gh pr view 1 | cat && git push origin x')).toEqual(['read', 'write'])
  expect(githubCalls('git log')).toEqual([])
})
