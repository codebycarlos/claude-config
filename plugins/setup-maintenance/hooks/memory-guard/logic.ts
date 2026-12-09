export const MEMORY_DIR = /\/projects\/[^/\s'"]+\/memory\/[^\s'"]*/
const WRITE_CALL = /\b(?:write|edit|appendFile|writeFile)\s*\(|\bWrite\b|\bEdit\b|>>?|\btee\b|\bsed\s+-i|\bmv\b|\bcp\b/

const TELLS: [RegExp, string][] = [
  [/^\s*type:\s*feedback\b/im, 'it is a feedback memory, which is the form a way of working takes'],
  [/\*\*How to apply:\*\*/, 'it has a How to apply line, which is a standing instruction'],
  [/\b(?:always|never|must|every time|from now on|by default)\b/i, 'it says always, never or must'],
  [
    /(?:^|\s)(?:~\/\.claude\/|~\/Code\/claude-config|AGENTS\.md|SKILL\.md|(?:skills|hooks|scripts|plugins|lib)\/[\w.-]+)/,
    'it names a setup or repo file, where the rule belongs',
  ],
  [
    /^\s*(?:\$\s*)?(?:gh|git|bun|npm|docker|gcloud|python3|curl|rspec|deno|make|brew)\s+\S/m,
    'it carries a command',
  ],
]
const TEMPORARY = /\b(?:until|for now|this week|today|temporar\w*|once .{0,40}(?:merges|ships|lands)|expires?|end condition)\b/i

type Written = { path: string; text: string }

/** The path and text a call writes, or empty strings when it is not a memory-shaped write. */
export function writtenText(tool: string, input: Record<string, any>): Written {
  if (tool === 'Write') return { path: input.file_path ?? '', text: input.content ?? '' }
  if (tool === 'Edit' || tool === 'MultiEdit') {
    const edits: any[] = input.edits ?? [input]
    return { path: input.file_path ?? '', text: edits.map(x => x.new_string ?? '').join('\n') }
  }
  if (tool === 'REPL' || tool === 'Bash') {
    const text: string = input.code ?? input.command ?? ''
    const found = MEMORY_DIR.exec(text)
    if (found && WRITE_CALL.test(text)) return { path: found[0], text: text.replace(/\\n/g, '\n') }
  }
  return { path: '', text: '' }
}

/** The warning for a memory write, or undefined when the call is not one. */
export function memoryNote(tool: string, input: Record<string, any>, guide: string): string | undefined {
  const { path, text } = writtenText(tool, input)
  if (!path.includes('/memory/') || path.endsWith('/MEMORY.md')) return undefined
  const reasons = TELLS.filter(([re]) => re.test(text)).map(([, why]) => why)
  if (reasons.length && TEMPORARY.test(text)) {
    reasons.push('it reads as temporary, which memory allows, so check its end condition is written down')
  }
  const lead =
    'memory-guard: memory holds facts about the author and temporary state with an end. A way of working goes in the setup (the guide below says where).'
  const detail = reasons.length
    ? ` This one looks like a way of working: ${reasons.join('; ')}. Move it into the file that owns that work unless it really is personal or temporary.`
    : ' Check this one is personal or temporary before you write it.'
  return `${lead}${detail}\n\n${guide}`
}
