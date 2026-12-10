import { expect, test } from 'claude-code/testing'
import { pushInvocations, refsPushed } from './lib/push'
import { splitWords } from '../bash-command-common/shell'

const CASES: [string, string[]][] = [
  ['git push origin br; git status', ['git', 'push', 'origin', 'br', ';', 'git', 'status']],
]

for (const [command, expected] of CASES) {
  test(`splitWords keeps operators apart: ${command}`, () => {
    expect(splitWords(command)).toEqual(expected)
  })
}

test('a glued semicolon never joins the refspec', () => {
  const pushed = pushInvocations('X=1 git push -q --force-with-lease origin br; git status -sb').map(args => refsPushed(args, 'br'))
  expect(pushed).toEqual([[['br', 'br']]])
})

test('splitWords reports an unterminated quote as unparsed', () => {
  expect(splitWords("echo 'open")).toBeNull()
})
