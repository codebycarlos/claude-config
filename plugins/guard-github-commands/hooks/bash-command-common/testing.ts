export type Proc = { exitCode?: number; stdout?: string; stderr?: string }

export type Host = {
  env?: Record<string, string | undefined>
  files?: Record<string, string>
  pluginFiles?: string[]
  dirs?: string[]
  cwd?: string
  transcript?: string
  proc?: (argv: readonly string[], cwd: string | undefined) => Proc | undefined
  answer?: string
}

export const HOME = '/home/tester'
export const fakeIdentity = { name: 'Owner Example', commit_email: 'owner@example.com', work_email: 'owner@work.example.com' }

export function arrange($: any, on: any, host: Host = {}) {
  const ran: string[] = []
  const processes: string[][] = []
  const asked: string[] = []
  const files: Record<string, string> = { [`${HOME}/.claude/identity.json`]: JSON.stringify(fakeIdentity), ...host.files }
  const dirs = new Set(host.dirs ?? [])
  const env: Record<string, string | undefined> = { HOME, ...host.env }
  on('tool.call', (_: unknown, e: { tool: string; command: string; questions?: { question: string }[] }) => {
    if (e.tool === 'AskUserQuestion') {
      const question = e.questions?.[0]?.question ?? ''
      asked.push(question)
      return { result: { questions: e.questions, answers: { [question]: host.answer ?? 'Refuse' } }, text: 'answered' }
    }
    ran.push(e.command)
    return { result: 'ran', text: 'ran' }
  })
  on('env.get', (_: unknown, e: { name: string }) => ({ value: env[e.name] }))
  on('session.cwd', () => ({ value: host.cwd ?? '/work/repo' }))
  on('session.info', () => ({ value: { transcriptPath: host.transcript ?? '' } }))
  on('process.hookEnv', () => ({ value: { CLAUDE_PID: '100' } }))
  on('fs.read', (_: unknown, e: { path: string; offset?: number; length?: number }) => {
    const text = files[e.path]
    return text === undefined ? { deny: 'ENOENT' } : { value: e.length === undefined ? text : text.slice(e.offset ?? 0, (e.offset ?? 0) + e.length) }
  })
  const inPlugin = (path: string) => (host.pluginFiles ?? []).some(suffix => path.endsWith(suffix))
  on('fs.exists', (_: unknown, e: { path: string }) => ({ value: e.path in files || dirs.has(e.path) || inPlugin(e.path) }))
  on('fs.stat', (_: unknown, e: { path: string; resolve: boolean }) => {
    if (e.path in files) {
      return { value: { kind: 'file', size: files[e.path].length, mtimeMs: 0, isLink: false, realPath: e.resolve ? e.path : undefined } }
    }
    if (dirs.has(e.path)) {
      return { value: { kind: 'dir', size: 0, mtimeMs: 0, isLink: false, realPath: e.resolve ? e.path : undefined } }
    }
    return { deny: 'ENOENT' }
  })
  on('fs.list', (_: unknown, e: { path: string }) => ({
    value: Object.keys(files)
      .filter(path => path.startsWith(e.path + '/'))
      .map(path => ({ name: path.slice(e.path.length + 1), kind: 'file', size: 0, mtimeMs: 0, isLink: false })),
  }))
  on('process.run', (_: unknown, e: { argv: readonly string[]; init?: { cwd?: string } }) => {
    processes.push([...e.argv])
    const out = host.proc?.(e.argv, e.init?.cwd)
    return { value: { exitCode: out?.exitCode ?? (out ? 0 : 1), stdout: out?.stdout ?? '', stderr: out?.stderr ?? '' } }
  })
  return {
    ran,
    processes,
    asked,
    files,
    bash: (command: string, extra: Record<string, unknown> = {}): Promise<{ deny?: string; context?: readonly string[] }> => $.tool.call({ tool: 'Bash', command, ...extra }),
  }
}

export const verdict = (result: { deny?: string }) => (result.deny === undefined ? 'allow' : 'deny')
