import { expect, test } from 'claude-code/testing'

const ok = (stdout = '', exitCode = 0, stderr = '') => ({ value: { exitCode, stdout, stderr } })


const chat = (draftReply: string) => [
  { role: 'user', text: 'first', toolUses: [] },
  { role: 'assistant', text: 'sure\n\n> hello there\n>\n> second line', toolUses: [] },
  { role: 'user', text: 'again', toolUses: [] },
  { role: 'assistant', text: draftReply, toolUses: [] },
  { role: 'user', text: 'thanks', toolUses: [] },
  { role: 'assistant', text: 'no draft here', toolUses: [] },
]

async function copyDraft($: any, on: any, messages: unknown[], args = '') {
  const copied: string[] = []
  on('session.messages', () => ({ value: messages }))
  on('ui.copy', (_: unknown, e: { text: string }) => { copied.push(e.text); return { value: { isCopied: true } } })
  const out = await $.command.run({ command: 'copy-draft', args })
  return { copied, text: out.text as string }
}

test('copy-draft copies the last blockquote with the marker stripped', async ($, on) => {
  const { copied, text } = await copyDraft($, on, chat('plain'))
  expect(copied).toEqual(['hello there\n\nsecond line'])
  expect(text).toMatch(/copied draft \(4 words/)
})


test('copy-draft reads a four-backtick fence', async ($, on) => {
  const { copied } = await copyDraft($, on, chat('Here:\n\n````\nfenced ```code``` inside\n````'))
  expect(copied).toEqual(['fenced ```code``` inside'])
})



test('copy-draft --back 3 reaches the first reply', async ($, on) => {
  const { copied } = await copyDraft($, on, chat('> newest'), '--back 3')
  expect(copied).toEqual(['hello there\n\nsecond line'])
})








