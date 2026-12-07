import type { Register } from 'claude-code'

type CallInput = { description?: string; command?: string; file_path?: string; pattern?: string }

function callSummary(input: unknown) {
  const { description, command, file_path, pattern } = (input ?? {}) as CallInput
  return (description ?? command ?? file_path ?? pattern ?? '').replace(/\s+/g, ' ').slice(0, 80)
}

function callLine(tool: string, input: unknown) {
  const what = callSummary(input)
  return what ? `${tool}: ${what}` : tool
}

function failedLine(tool: string, input: unknown, isInterrupted: boolean) {
  const what = callSummary(input)
  return `${tool} ${isInterrupted ? 'interrupted' : 'failed'}${what ? `: ${what}` : ''}`
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const result = await next(e)
    const verbose = (await $.config.list()).find(row => row.key === 'verbose')
    if (verbose?.value !== true) {
      return result
    }
    const set = await $.config.set({ key: 'verbose', value: false })
    $.ui.toast(
      'deny' in set
        ? `quiet-transcript: verbose is on, so every tool row shows in full (${set.deny}). Turn verbose off in /config.`
        : 'quiet-transcript turned verbose off, so tool rows fold. ctrl+o still shows them.',
      { timeoutMs: 15000 },
    )

    return result
  })

  on('ui.render', { component: 'ToolUse' }, ($, e, next) => {
    const { tool, input, isExpanded, isErrored, isInterrupted } = e.props
    if (isExpanded) {
      return next(e)
    }
    const { Box, Text } = $.ui.resolve(e)
    if (isErrored || isInterrupted) {
      return <Text dimColor>{failedLine(tool, input, isInterrupted)}</Text>
    }
    if (tool === 'Poll') {
      return <Box />
    }

    return <Text dimColor>{callLine(tool, input)}</Text>
  })

  on('ui.render', { component: 'ToolResult' }, ($, e, next) => {
    if (e.props.isExpanded) {
      return next(e)
    }
    const { Box } = $.ui.resolve(e)

    return <Box />
  })

  on('ui.render', { component: 'ToolProgress' }, (_, e, next) => next({ ...e, props: { ...e.props, hint: '' } }))

  on('ui.render', { component: 'TurnDuration' }, ($, e, next) => {
    if (e.props.isExpanded) {
      return next(e)
    }
    const { Box } = $.ui.resolve(e)

    return <Box />
  })

  on('ui.render', { component: 'InfoNotice' }, ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })

  on('ui.render', { component: 'UserMessage' }, ($, e, next) => {
    if (e.props.isExpanded || e.props.origin.kind !== 'task-notification') {
      return next(e)
    }
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
}
