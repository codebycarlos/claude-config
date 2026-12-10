import type { Register } from 'claude-code'
import { WATCHED_GLOBS, appHookMarkers, appPluginKeys, classify, classifyCheckout, comparable, report, watched } from './logic'

/**
 * Compares the config repos with ~/.claude at session start. session.start cannot add
 * model context, so the author gets a toast and the model gets the same text on the
 * first prompt.
 */
export const register: Register = on => {
  let note: string | undefined

  on('session.start', async ($, e, next) => {
    try {
      note = await drift($)
      if (note) {
        $.ui.toast(note)
        $.ui.status('config out of step')
      }
    } catch {}
    return next(e)
  })

  on('prompt.submit', async ($, e, next) => {
    if (!note || e.isMeta) return next(e)
    const text = note
    note = undefined
    return next({ ...e, context: [...(e.context ?? []), text] })
  })
}

async function drift($: any): Promise<string | undefined> {
  const home: string = (await $.env.get('HOME')) ?? ''
  if (!home) return undefined
  const repo = `${home}/Code/claude-config`
  const live = `${home}/.claude`
  const priv = `${home}/Code/claude-config-private`
  if (!(await $.fs.exists(`${repo}/.git`))) return undefined

  const git = async (root: string, args: string[]) => {
    try {
      const run = await $.process.run(['git', '-C', root, ...args], { timeoutMs: 10000 })
      return run.exitCode === 0 ? (run.stdout as string) : null
    } catch {
      return null
    }
  }
  const read = async (path: string) => {
    try {
      return (await $.fs.read(path)) as string
    } catch {
      return undefined
    }
  }
  const mtime = async (path: string) => {
    try {
      return (await $.fs.stat(path)).mtimeMs as number
    } catch {
      return undefined
    }
  }

  const markerText = await read(`${priv}/app-hook-markers.json`)
  const markers = appHookMarkers(markerText)
  const pluginKeys = appPluginKeys(markerText)
  const found: string[] = []
  const tracked = watched((await git(repo, ['ls-files', ...WATCHED_GLOBS])) ?? '')
  const results = await Promise.all(
    tracked.map(async rel => {
      const repoNow = comparable(rel, await read(`${repo}/${rel}`), home, markers, pluginKeys)
      const liveNow = comparable(rel, await read(`${live}/${rel}`), home, markers, pluginKeys)
      if (repoNow === undefined || liveNow === undefined || repoNow === liveNow) {
        return classify(rel, { repo: repoNow, live: liveNow })
      }
      const head = await git(repo, ['show', `HEAD:${rel}`])
      return classify(rel, {
        repo: repoNow,
        live: liveNow,
        head: head === null ? null : comparable(rel, head, home, markers, pluginKeys),
        repoMs: await mtime(`${repo}/${rel}`),
        liveMs: await mtime(`${live}/${rel}`),
      })
    }),
  )
  for (const r of results) if (r) found.push(r)

  let checkouts: Record<string, string> = {}
  try {
    checkouts = JSON.parse((await read(`${priv}/checkouts.json`)) ?? '{}')
  } catch {}
  for (const [name, dir] of Object.entries(checkouts)) {
    const target = `${dir.replace(/^~/, home)}/AGENTS.md`
    const rel = `conventions/${name}/AGENTS.md`
    const repoNow = await read(`${priv}/${rel}`)
    if (repoNow === undefined || !(await $.fs.exists(target.replace(/\/AGENTS\.md$/, '')))) continue
    const liveNow = await read(target)
    const head = await git(priv, ['show', `HEAD:${rel}`])
    const r = classifyCheckout(name, repoNow, liveNow, head)
    if (r) found.push(r)
  }
  return report(found)
}
