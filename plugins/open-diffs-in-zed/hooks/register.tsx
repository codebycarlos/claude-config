import type { Register } from 'claude-code'

const TOOL = (name: string) => new RegExp(`^mcp__open-diffs-in-zed__${name}$`)
const LOCKFILE = /(^|\/)(bun\.lock|package-lock\.json|yarn\.lock|pnpm-lock\.yaml)$/
const ZED_DIFF_FILE = /(^|[\s;&|(])zed\s+(?:(?:-[a-z]+|--[a-z-]+)\s+)*[^\s;&|]*\.diff(\s|$|[;&|)])/

const OPEN_DIFF_DENY =
  'Opening a .diff file in Zed shows plain text with no highlighting or per-file view. Call the open-zed-diff tool (mcp__open-diffs-in-zed__open-zed-diff) with the two revisions instead.'

type OpenDiffInput = { from: string; to?: string; name?: string }

// Zed opens the command's working folder as the window's project, so the diff runs from the
// snapshot folder, where a project setting keeps language servers from starting.
const OPEN_IN_ZED = 'cd "$1" && exec zed "$2" --diff "$3/before" "$3/after"'
const NO_LANGUAGE_SERVERS = '{ "enable_language_server": false }\n'

export const register: Register = (on, options) => {
  let openedWindow = false
  on('session.start', { isInteractive: true }, async ($, e, next) => {
    await $.tool.register({
      name: 'open-zed-diff',
      description:
        'Opens a comparison of two git revisions in Zed as one multi-file diff (one window per session, a tab per diff, no language servers). Builds the before and after trees of the changed text files, skipping binaries and lockfiles. Use it instead of opening a .diff file in Zed.',
      isDeferred: false,
      inputSchema: {
        type: 'object',
        properties: {
          from: { type: 'string', description: 'The older revision, branch or commit' },
          to: { type: 'string', description: 'The newer revision; HEAD when left out' },
          name: { type: 'string', description: 'Names the snapshot pair (pr-123-local), so the tab says what it holds; diff when left out' },
        },
        required: ['from'],
      },
    })
    return next(e)
  })

  on('tool.run', { tool: TOOL('open-zed-diff') }, async ($, e) => {
    const { from, to = 'HEAD', name = 'diff' } = e as unknown as OpenDiffInput
    const git = (argv: string[]) => $.process.run(['git', ...argv])
    const numstat = await git(['diff', '--numstat', '--no-renames', from, to])
    if (numstat.exitCode !== 0) {
      return { deny: `git diff ${from} ${to} failed: ${numstat.stderr.trim()}` }
    }
    const rows = numstat.stdout.split('\n').filter(line => line.trim() !== '').map(line => line.split('\t'))
    const fileOf = (row: string[]) => row[2] ?? ''
    const binary = rows.filter(([added]) => added === '-').map(fileOf)
    const lockfiles = rows.filter(row => row[0] !== '-' && LOCKFILE.test(fileOf(row))).map(fileOf)
    const files = rows.filter(row => row[0] !== '-' && !LOCKFILE.test(fileOf(row))).map(fileOf)
    if (files.length === 0) {
      return { result: `No text files differ between ${from} and ${to}.${binary.length > 0 ? ` Binary files, not shown: ${binary.join(', ')}.` : ''}` }
    }
    const info = await $.session.info()
    const base = `${info.scratchpadDir}/zed-diff`
    const root = `${base}/${name}`
    await $.process.run(['rm', '-rf', root])
    await $.fs.write(`${base}/.zed/settings.json`, NO_LANGUAGE_SERVERS)
    for (const [side, rev] of [['before', from], ['after', to]] as const) {
      for (const file of files) {
        const exists = await git(['cat-file', '-e', `${rev}:${file}`])
        if (exists.exitCode !== 0) {
          continue
        }
        const shown = await git(['show', `${rev}:${file}`])
        await $.fs.write(`${root}/${side}/${file}`, shown.stdout)
      }
    }
    const opened = await $.process.run(['sh', '-c', OPEN_IN_ZED, 'sh', base, openedWindow ? '-e' : '-n', name])
    if (opened.exitCode !== 0) {
      return { deny: `zed failed: ${opened.stderr.trim()}` }
    }
    openedWindow = true
    const notes = [
      `Opened ${files.length} files in Zed as one diff: ${from} (before) against ${to} (after).`,
      `Snapshots: ${root}/before and ${root}/after.`,
      binary.length > 0 ? `Binary files, not shown: ${binary.join(', ')}.` : '',
      lockfiles.length > 0 ? `Lockfiles, skipped: ${lockfiles.join(', ')}.` : '',
    ]
    return { result: notes.filter(line => line !== '').join('\n') }
  })

  on('tool.call', { tool: 'Bash' }, async ($, e, next) => {
    if (!ZED_DIFF_FILE.test(e.command)) {
      return next(e)
    }
    if (options.watch === false) {
      return { deny: OPEN_DIFF_DENY }
    }
    return next(e)
  })
}
