import { exportedNames, namedHashes } from './parse'

export type Run = { exitCode: number; stdout: string; stderr: string }

export type Host = {
  home: string
  pluginRoot: string
  env: (name: string) => Promise<string | undefined>
  run: (argv: readonly string[], init?: { cwd?: string; timeoutMs?: number; stdin?: string }) => Promise<Run | null>
  read: (path: string) => Promise<string | null>
}

export type Target = [string, string]

const MAX_NAMES = 25
const MAX_STACKED = 10
const MAX_PATHS = 400
const MAX_SCANNED_COMMITS = 40
const CONFIG_REPOS = ['claude-config', 'claude-config-private']
const TRUNKS = ['main', 'master']
const basenameOf = (path: string) => path.replace(/\/+$/, '').split('/').pop() ?? ''

export async function git(host: Host, dir: string, ...args: string[]) {
  const out = await host.run(['git', '-C', dir, ...args], { timeoutMs: 10000 })
  if (!out) {
    return null
  }
  return out.exitCode === 0 ? out.stdout.trim() : null
}

async function currentBranch(host: Host, dir: string) {
  return git(host, dir, 'symbolic-ref', '--short', '-q', 'HEAD')
}

async function ghOutput(host: Host, dir: string, args: string[]) {
  const out = await host.run(['gh', ...args], { cwd: dir, timeoutMs: 20000 })
  if (!out) {
    return null
  }
  return out.exitCode === 0 ? out.stdout : null
}

async function ownGithubLogin(host: Host) {
  const out = await host.run(['gh', 'api', 'user', '-q', '.login'], { timeoutMs: 10000 })
  if (!out) {
    return null
  }
  if (out.exitCode !== 0) {
    return null
  }
  return out.stdout.trim().toLowerCase() || null
}

export async function isOwnRepo(host: Host, dir: string) {
  if ((await host.env('CLAUDE_OWN_REPO')) === '1') {
    return true
  }
  const login = await ownGithubLogin(host)
  if (!login) {
    return false
  }
  const url = (await git(host, dir, 'remote', 'get-url', '--push', 'origin'))?.toLowerCase()
  if (!url) {
    return false
  }
  const ownsPath = url.includes(`/${login}/`)
  return ownsPath ? true : url.includes(`:${login}/`)
}

export async function unknownHash(host: Host, dir: string, rest: string[]) {
  for (const sha of namedHashes(rest)) {
    if ((await git(host, dir, 'cat-file', '-e', `${sha}^{commit}`)) === null) {
      return sha
    }
  }
  return undefined
}

async function prBase(host: Host, dir: string, branch: string) {
  const out = await ghOutput(host, dir, ['pr', 'list', '--head', branch, '--state', 'open', '--json', 'baseRefName', '-q', '.[0].baseRefName'])
  return out?.trim() || undefined
}

export async function emptyingPush(host: Host, dir: string, remote: string, targetsIn: Target[]) {
  let targets = targetsIn
  if (targets.length === 0) {
    const current = await currentBranch(host, dir)
    if (!current) {
      return undefined
    }
    targets = [[current, current]]
  }
  const trunkTips = new Set<string>()
  for (const ref of [...TRUNKS, ...TRUNKS.map(name => `${remote}/${name}`)]) {
    const tip = await git(host, dir, 'rev-parse', '--verify', '--quiet', ref)
    if (tip) {
      trunkTips.add(tip)
    }
  }
  for (const [local, branch] of targets) {
    const tip = await git(host, dir, 'rev-parse', '--verify', '--quiet', local)
    if (!tip) {
      continue
    }
    const emptiesBranch = trunkTips.has(tip) ? !TRUNKS.includes(branch) : false
    if (emptiesBranch) {
      return `'${local}' points at the trunk commit ${tip.slice(0, 10)}, so this push would leave ${remote}/${branch} with nothing of its own and GitHub would mark its pull request merged. A \`git branch -f\` with an empty start point does exactly this. Check the commit you meant and point the branch at it first.`
    }
    const remoteTip = await git(host, dir, 'rev-parse', '--verify', '--quiet', `${remote}/${branch}`)
    if (!remoteTip) {
      continue
    }
    if (remoteTip === tip) {
      continue
    }
    const ahead = await git(host, dir, 'rev-list', '--count', `${remote}/${branch}..${local}`)
    const behind = await git(host, dir, 'rev-list', '--count', `${local}..${remote}/${branch}`)
    const onlyBehind = ahead === '0' ? behind !== null && behind !== '0' : false
    if (!onlyBehind) {
      continue
    }
    const base = await prBase(host, dir, branch)
    const bases = base ? [`${remote}/${base}`] : [...trunkTips].sort()
    for (const ref of bases) {
      if ((await git(host, dir, 'rev-list', '--count', `${ref}..${local}`)) === '0') {
        return `'${local}' has no commits over ${base ? `${remote}/${base}` : 'the trunk'}, so this push would leave ${remote}/${branch} with nothing of its own and GitHub would mark its pull request merged. Check the commit you meant and point the branch at it first.`
      }
    }
  }
  return undefined
}

async function stackedHeads(host: Host, dir: string, branch: string): Promise<[number, string][]> {
  const out = await ghOutput(host, dir, ['pr', 'list', '--base', branch, '--state', 'open', '--json', 'number,headRefName'])
  let prs: { number?: number; headRefName?: string }[] = []
  try {
    prs = out ? JSON.parse(out) : []
  } catch {
    return []
  }
  const heads: [number, string][] = []
  for (const pr of (Array.isArray(prs) ? prs : []).slice(0, MAX_STACKED)) {
    const head = pr?.headRefName
    if (head) {
      heads.push([pr.number ?? 0, head])
    }
  }
  return heads
}

export async function uncheckedStackPush(host: Host, dir: string, targets: Target[]) {
  let record: Record<string, string> = {}
  try {
    record = JSON.parse((await host.read(`${host.home}/.claude/state/stack-checks/${basenameOf(dir)}.json`)) ?? '{}')
  } catch {
    record = {}
  }
  for (const [local] of targets) {
    const branch = local.split(':')[0].replace('refs/heads/', '')
    if (!branch) {
      continue
    }
    const above = (await stackedHeads(host, dir, branch)).map(([, head]) => head)
    const stale: string[] = []
    for (const head of above) {
      const sha = await git(host, dir, 'rev-parse', head)
      const unrecorded = sha === null ? false : record[head] !== sha
      if (unrecorded) {
        stale.push(head)
      }
    }
    if (stale.length) {
      const more = stale.length <= 4 ? '' : ` and ${stale.length - 4} more`
      return `${branch} has layers stacked on it that nobody has compiled since this change: ${stale.slice(0, 4).join(', ')}${more}. A type narrowed here still satisfies the tip, because the tip carries the later commits that widened it again, so checking the tip proves nothing about the middle. Run \`python3 ${host.pluginRoot}/scripts/check-stack.py --repo ${dir}\` and push the layers it names.`
    }
  }
  return undefined
}

export async function strandingPush(host: Host, dir: string, remote: string, targets: Target[]) {
  for (const [local, branch] of targets) {
    const old = `${remote}/${branch}`
    if ((await git(host, dir, 'rev-parse', '--verify', '-q', old)) === null) {
      continue
    }
    const diff = await git(host, dir, 'diff', '--no-ext-diff', old, local)
    if (!diff) {
      continue
    }
    const removed = new Set<string>()
    const added = new Set<string>()
    for (const line of diff.split('\n')) {
      const isFileHeader = line.startsWith('---') || line.startsWith('+++')
      if (isFileHeader) {
        continue
      }
      if (line.startsWith('-')) {
        exportedNames(line).forEach(name => removed.add(name))
      } else if (line.startsWith('+')) {
        exportedNames(line).forEach(name => added.add(name))
      }
    }
    const gone = [...removed].filter(name => !added.has(name)).sort().slice(0, MAX_NAMES)
    if (gone.length === 0) {
      continue
    }
    for (const [number, head] of await stackedHeads(host, dir, branch)) {
      const ref = `${remote}/${head}`
      if ((await git(host, dir, 'rev-parse', '--verify', '-q', ref)) === null) {
        continue
      }
      const changed = await git(host, dir, 'diff', '--no-ext-diff', '--name-only', old, ref)
      const paths = (changed ?? '').split('\n').filter(Boolean).slice(0, MAX_PATHS)
      if (paths.length === 0) {
        continue
      }
      for (const name of gone) {
        const hit = await git(host, dir, 'grep', '-l', '-w', '-F', '-e', name, ref, '--', ...paths)
        if (hit) {
          const first = hit.split('\n')[0]
          const where = first.includes(':') ? first.split(':').slice(1).join(':') : first
          return `This push deletes \`${name}\`, and #${number} on ${head}, stacked above ${branch}, still calls it in ${where}. A branch low in a stack reads as though nothing uses a name that the branches above it use. Keep it, or take the callers out first. CLAUDE_ALLOW_STRANDING_PUSH=1 silences this.`
        }
      }
    }
  }
  return undefined
}

const SLOPCHECK_PROBE = `
import importlib.util, sys
spec = importlib.util.spec_from_file_location("slopcheck", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
text = sys.stdin.read()
for _, line, label, _, matched in module.scan(text, module.OUTWARD_ONLY):
    print(f"{label}: {matched!r} in {line!r}")
    sys.exit(0)
for _, line, label, _, matched in module.bare_section_refs(text):
    print(f"{label}: {matched!r} in {line!r}")
    sys.exit(0)
`

async function privateSetupHit(host: Host, text: string) {
  const out = await host.run(['python3', '-I', '-c', SLOPCHECK_PROBE, `${host.pluginRoot}/scripts/slopcheck.py`], { stdin: text, timeoutMs: 20000 })
  if (!out) {
    return undefined
  }
  return out.exitCode === 0 ? out.stdout.trim() || undefined : undefined
}

async function ownNewCommits(host: Host, dir: string, remote: string, local: string) {
  const author = (await git(host, dir, 'config', 'user.name')) ?? ''
  const listed = await git(host, dir, 'rev-list', `--max-count=${MAX_SCANNED_COMMITS}`, `--author=${author}`, local, '--not', `--remotes=${remote}`)
  return (listed ?? '').split('\n').filter(Boolean)
}

export async function leakingPush(host: Host, dir: string, remote: string, targetsIn: Target[]) {
  if ((await host.env('CLAUDE_OWN_REPO')) === '1') {
    return undefined
  }
  const top = (await git(host, dir, 'rev-parse', '--show-toplevel')) ?? ''
  if (CONFIG_REPOS.includes(basenameOf(top))) {
    return undefined
  }
  let targets = targetsIn
  if (targets.length === 0) {
    const current = await currentBranch(host, dir)
    if (!current) {
      return undefined
    }
    targets = [[current, current]]
  }
  for (const [local] of targets) {
    for (const sha of await ownNewCommits(host, dir, remote, local)) {
      const message = await git(host, dir, 'log', '-1', '--format=%B', sha)
      if (!message) {
        continue
      }
      const hit = await privateSetupHit(host, message)
      if (hit) {
        return `Commit ${sha.slice(0, 10)} names the private setup in its message (${hit}). That message reached the branch through a rewrite the commit guard never saw. Reword it (a plain reason of its own, no section numbers, no AGENTS.md) before pushing. Set CLAUDE_ALLOW_LEAKING_PUSH=1 to override.`
      }
    }
  }
  return undefined
}
