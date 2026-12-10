/** The slice of `$` these mods use. */
export type Engine = {
  process: { run(argv: readonly string[], init?: { cwd?: string; timeoutMs?: number }): Promise<{ exitCode: number; stdout: string; stderr: string }> }
  fs: { read(path: string, options?: { as?: 'text' }): Promise<string>; stat(path: string, options?: { resolve?: boolean }): Promise<{ realPath?: string }> }
}

export type Out = { exitCode: number; stdout: string; stderr: string }

/** Runs argv without a shell; null when it cannot start or times out. */
export async function run($: Engine, argv: readonly string[], cwd?: string, timeoutMs = 15000): Promise<Out | null> {
  try {
    const out = await $.process.run(argv, { cwd, timeoutMs })
    return { exitCode: out.exitCode, stdout: out.stdout, stderr: out.stderr }
  } catch {
    return null
  }
}

/** Stdout of a command that exited 0, else null. */
export async function ok($: Engine, argv: readonly string[], cwd?: string, timeoutMs?: number): Promise<string | null> {
  const out = await run($, argv, cwd, timeoutMs)
  return out && out.exitCode === 0 ? out.stdout : null
}

export async function realpath($: Engine, path: string): Promise<string | undefined> {
  try {
    return (await $.fs.stat(path, { resolve: true })).realPath
  } catch {
    return undefined
  }
}

export const dirname = (path: string) => {
  const trimmed = path.replace(/\/+$/, '')
  const i = trimmed.lastIndexOf('/')
  return i <= 0 ? '/' : trimmed.slice(0, i)
}

export const basename = (path: string) => path.replace(/\/+$/, '').split('/').pop() ?? ''

export function expandHome(path: string, home: string) {
  return path === '~' ? home : path.startsWith('~/') ? home + path.slice(1) : path
}

export const joinPath = (base: string, rel: string) => (base.endsWith('/') ? base + rel : `${base}/${rel}`)
