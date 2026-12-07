import { expect, test } from 'claude-code/testing'

const plugin = 'quiet-transcript'
const call = { tool_use_id: 't1', tool: 'Bash', input: { command: 'ls' }, isRunning: false, isErrored: false, isInterrupted: false }

for (const surface of ['terminal'] as const) {
  test(`${surface}: a tool call draws one line naming it`, async $ => {
    const ui = await $.ui.mount({ plugin, surface, component: 'ToolUse', props: { ...call, isExpanded: false } })
    expect(await ui.find({ type: 'Text', text: 'Bash: ls' })).toBeDefined()
    await ui.unmount()
  })


  test(`${surface}: a background task notification draws nothing`, async $ => {
    const ui = await $.ui.mount({ plugin, surface, component: 'UserMessage', props: { text: 'Agent finished', origin: { kind: 'task-notification' }, isExpanded: false } })
    expect(await ui.find({ type: 'Text', text: /Agent finished/ })).toBeUndefined()
    await ui.unmount()
  })
}

for (const surface of ['terminal'] as const) {
  for (const tool of ['REPL']) {
    test(`${surface}: a ${tool} call draws its description, never its code or prompt`, async $ => {
      const ui = await $.ui.mount({ plugin, surface, component: 'ToolUse', props: { ...call, tool, input: { code: 'await $\`ls\`', description: 'List files', prompt: 'LONG PROMPT' }, isExpanded: false } })
      expect(await ui.find({ type: 'Text', text: `${tool}: List files` })).toBeDefined()
      expect(await ui.find({ type: 'Text', text: /LONG PROMPT|await/ })).toBeUndefined()
      await ui.unmount()
    })
  }
}

for (const surface of ['terminal'] as const) {
  test(`${surface}: a failed call draws one line naming it`, async $ => {
    const ui = await $.ui.mount({ plugin, surface, component: 'ToolUse', props: { ...call, isErrored: true, isExpanded: false } })
    expect(await ui.find({ type: 'Text', text: /Bash failed: ls/ })).toBeDefined()
    await ui.unmount()
  })
}

for (const [name, setResult, want] of [
  ['turns verbose off and says so', { value: false }, /turned verbose off/],
  ['warns when verbose cannot be turned off', { deny: 'settings.json owns it' }, /verbose is on.*settings\.json owns it/],
] as const) {
  test(`a session started with verbose on ${name}`, async ($, on) => {
    const toasts: string[] = []
    on('session.start', (_, e) => ({ cwd: e.cwd }))
    on('tool.register', () => ({ value: { tool: 'x' } }))
    on('config.list', () => ({ value: [{ key: 'verbose', label: 'Verbose output', kind: 'boolean', value: true, provider: { plugin: 'engine', tier: 'core' }, isLocked: false }] }))
    on('config.set', () => setResult)
    on('ui.toast', (_, e) => { toasts.push(e.text); return { value: undefined } })
    await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
    expect(toasts.join('\n')).toMatch(want)
  })
}

