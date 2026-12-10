import { expect, test } from 'bun:test'
import { drafts } from './guard'

const FENCE = '````'
const TICKS = '```'

test('a four-backtick fence is a draft', () => {
  expect(drafts(`Here:\n${FENCE}\nthe draft\n${FENCE}\nDone.`)).toEqual(['the draft'])
})

test('a run of blockquote lines is one draft, with the markers removed', () => {
  expect(drafts('Here:\n> line one\n> line two\n\nAfter.')).toEqual(['line one\nline two'])
})

test('two separate blockquotes are two drafts', () => {
  expect(drafts('> one\n\nmiddle\n\n> two')).toEqual(['one', 'two'])
})

test('plain prose and triple-backtick code are not drafts', () => {
  expect(drafts('A bare sentence.')).toEqual([])
  expect(drafts(`${TICKS}\ncode\n${TICKS}`)).toEqual([])
})
