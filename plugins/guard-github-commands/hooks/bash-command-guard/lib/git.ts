import { basename, gitRuns, type GitRun } from '../../bash-command-common/shell'
import type { Check, Ctx, Outcome } from '../../bash-command-common/types'

const AGENT_NAMES = 'anthropic|claude|codex|copilot|cursor|gemini|openai'
const TICKET_KEY = /\b([A-Z]{2,5})-\d+\b/g
const NOT_A_TICKET = new Set(['AES', 'GPT', 'COVID', 'CLIP', 'BERT', 'LLAMA', 'SHA1', 'SHA2', 'IPV4', 'IPV6', 'BASE64', 'SSE', 'AVX', 'SM', 'CUDA', 'ARM', 'CVE', 'EN', 'ES', 'GB', 'HTTP', 'IEEE', 'IPV', 'ISO', 'JIS', 'MD', 'RFC', 'RGBA', 'SHA', 'TLS', 'UTF', 'WCAG', 'X'])
const AGENT_AUTHOR = new RegExp(`\\b(?:${AGENT_NAMES})\\b|(?:^|[\\s<])noreply@|\\[bot\\]`, 'i')
const ATTRIBUTION: [RegExp, string][] = [
  [/co-authored-by:\s*claude/i, 'an agent Co-Authored-By trailer'],
  [/claude-session\s*:/i, 'a Claude-Session trailer'],
  [/generated with/i, "a 'Generated with' attribution line"],
  [/claude\.ai\/code/i, 'a claude.ai/code link'],
  [new RegExp(`co-authored-by:\\s*(?:${AGENT_NAMES})`, 'i'), 'an agent Co-Authored-By trailer'],
  [/\u{1F916}/u, 'the robot emoji agent attribution'],
]
const SELF_REPORT: [RegExp, string][] = [
  [/measured\s*\(/i, "a 'Measured (' line"],
  [/verified against/i, "a 'Verified against' line"],
  [/all cases pass/i, "an 'all cases pass' line"],
  [/all (?:the )?tests? pass/i, "an 'all tests pass' line"],
  [/(?:tested|verified) manually/i, "a 'tested manually' line"],
  [/manually (?:tested|verified)/i, "a 'manually tested' line"],
]
const EMAIL = /[\w.+-]+@[\w.-]+\.\w+/g
const DIFF_NARRATION: [RegExp, string][] = [
  [/^\s*this (?:commit|change|patch|pr)\b/im, 'a "This commit" / "This change" opener'],
  [/^\s*(?:key |summary of |list of )?(?:changes|files changed|what changed|changes made)\s*:?\s*$/im, 'a "Changes:" heading'],
]
const DIFF_BULLET = /^\s*(?:[-*\u2022]|\d+[.)])\s+(?:add(?:s|ed)?|updat(?:e|es|ed)|remov(?:e|es|ed)|delet(?:e|es|ed)|renam(?:e|es|ed)|mov(?:e|es|ed)|refactor(?:s|ed)?|fix(?:es|ed)?|chang(?:e|es|ed)|introduc(?:e|es|ed)|implement(?:s|ed)?|creat(?:e|es|ed)|replac(?:e|es|ed)|extract(?:s|ed)?|tweak(?:s|ed)?|adjust(?:s|ed)?|bump(?:s|ed)?|clean(?:s|ed)? up|simplif(?:y|ies|ied))\b/gim
const DIFF_BULLET_LIMIT = 2
const FOLD_OVERRIDE = 'CLAUDE_ALLOW_NEW_COMMIT'
const BASE_CANDIDATES = ['origin/main', 'origin/master', 'main', 'master']
const CONFIG_REPOS = ['claude-config', 'claude-config-private']

export function commitSegments(tokens: string[]): { segment: string[]; run: GitRun }[] {
  return gitRuns(tokens)
    .filter(run => run.sub === 'commit')
    .map(run => ({ segment: tokens.slice(run.gitIndex, run.end), run }))
}

function heredocBodies(command: string) {
  const bodies: string[] = []
  const pattern = /<<-?\s*(['"]?)([A-Za-z_][A-Za-z0-9_]*)\1/g
  for (const match of command.matchAll(pattern)) {
    const rest = command.slice(match.index + match[0].length)
    const closing = new RegExp(`^[ \\t]*${match[2]}[ \\t]*$`, 'm').exec(rest)
    bodies.push(closing ? rest.slice(0, closing.index) : rest)
  }
  return bodies
}

async function messageText(ctx: Ctx, segment: string[]) {
  const parts: string[] = []
  let index = 0
  while (index < segment.length) {
    const token = segment[index]
    if (token === '-m' || token === '--message' || /^-[A-Za-z]{2,}$/.test(token) && token.slice(1).includes('m')) {
      if (index + 1 < segment.length) {
        parts.push(segment[index + 1])
      }
      index += 2
      continue
    }
    if (token === '-F' || token === '--file') {
      if (index + 1 < segment.length) {
        parts.push((await ctx.read(segment[index + 1])) ?? '')
      }
      index += 2
      continue
    }
    for (const opt of ['-m', '--message=']) {
      if (token.startsWith(opt) && token.length > opt.length) {
        parts.push(token.slice(opt.length))
        break
      }
    }
    for (const opt of ['-F', '--file=']) {
      if (token.startsWith(opt) && token.length > opt.length) {
        parts.push((await ctx.read(token.slice(opt.length))) ?? '')
        break
      }
    }
    index += 1
  }
  parts.push(...heredocBodies(ctx.command))
  return parts.filter(Boolean).join('\n')
}

function identityProblem(segment: string[], tokens: string[], own: string): { kind: 'agent' | 'committer'; value: string } | undefined {
  const authors: string[] = []
  const committers: string[] = []
  for (let index = 0; index < segment.length; index += 1) {
    const token = segment[index]
    if (token === '--author' && index + 1 < segment.length) {
      authors.push(segment[index + 1])
      index += 1
    } else if (token.startsWith('--author=')) {
      authors.push(token.slice('--author='.length))
    }
  }
  for (const token of tokens) {
    const lowered = token.toLowerCase()
    const value = token.includes('=') ? token.slice(token.indexOf('=') + 1) : ''
    for (const key of ['author.email=', 'author.name=']) {
      if (lowered.startsWith(key) || lowered.includes('.' + key)) {
        authors.push(value)
      }
    }
    for (const key of ['user.email=', 'committer.email=', 'committer.name=']) {
      if (lowered.startsWith(key) || lowered.includes('.' + key)) {
        committers.push(value)
        if (key === 'user.email=') {
          authors.push(value)
        }
      }
    }
    if (lowered.startsWith('git_author_email=') || lowered.startsWith('git_author_name=')) {
      authors.push(value)
    }
    if (lowered.startsWith('git_committer_email=') || lowered.startsWith('git_committer_name=')) {
      committers.push(value)
    }
  }
  for (const candidate of authors) {
    if (AGENT_AUTHOR.test(candidate)) {
      return { kind: 'agent', value: candidate }
    }
  }
  for (const candidate of committers) {
    if (AGENT_AUTHOR.test(candidate)) {
      return { kind: 'agent', value: candidate }
    }
    for (const found of candidate.match(EMAIL) ?? []) {
      if (found.toLowerCase() !== own) {
        return { kind: 'committer', value: found }
      }
    }
  }
  return undefined
}

function narrationProblem(text: string) {
  const body = text.includes('\n') ? text.slice(text.indexOf('\n') + 1) : ''
  if (!body.trim()) {
    return undefined
  }
  for (const [pattern, label] of DIFF_NARRATION) {
    if (pattern.test(body)) {
      return `Commit body carries ${label}, which restates the diff. Write it for the developer running git blame in two years: what was wrong, why this way, what they would otherwise rediscover. Or drop the body.`
    }
  }
  if ((body.match(DIFF_BULLET) ?? []).length >= DIFF_BULLET_LIMIT) {
    return 'Commit body lists the changes down a bullet list, which restates the diff. Write it for the developer running git blame in two years: what was wrong, why this way, what they would otherwise rediscover. Or drop the body.'
  }
  return undefined
}

export function messageProblem(text: string, skipTicket = false) {
  for (const [pattern, label] of ATTRIBUTION) {
    if (skipTicket && label === 'a Claude-Session trailer') {
      continue
    }
    if (pattern.test(text)) {
      return `Commit message carries ${label}. No agent attribution in commits: drop the trailer and commit as the author.`
    }
  }
  if (!skipTicket) {
    for (const match of text.matchAll(TICKET_KEY)) {
      if (!NOT_A_TICKET.has(match[1])) {
        return `Commit message references the ticket ${match[0]}. Commits never carry ticket keys: name the work instead.`
      }
    }
  }
  if (text.includes('\u2014') || text.includes('\u2013')) {
    return 'Commit message contains an em or en dash. Use a comma, brackets or a hyphen instead.'
  }
  for (const [pattern, label] of SELF_REPORT) {
    if (pattern.test(text)) {
      return `Commit message contains ${label}. Test reports and measurements go in the chat summary, not the git history.`
    }
  }
  return narrationProblem(text)
}

async function trunkBase(ctx: Ctx, root: string) {
  for (const candidate of BASE_CANDIDATES) {
    const base = await ctx.git(root, 'merge-base', 'HEAD', candidate)
    if (base) {
      return base
    }
  }
  return null
}

async function stackBase(ctx: Ctx, root: string, trunk: string | null) {
  const refs = await ctx.git(root, 'for-each-ref', '--merged', 'HEAD', '--format=%(refname)', 'refs/remotes/origin')
  if (!refs) {
    return null
  }
  const own = await ctx.git(root, 'symbolic-ref', '--short', '-q', 'HEAD')
  let best: string | null = null
  let bestCount: number | null = null
  if (trunk) {
    const count = await ctx.git(root, 'rev-list', '--count', `${trunk}..HEAD`)
    bestCount = count && /^\d+$/.test(count) ? Number(count) : null
  }
  for (const line of refs.split('\n')) {
    const name = line.trim()
    if (!name || name === 'refs/remotes/origin/HEAD' || (own && name === `refs/remotes/origin/${own}`)) {
      continue
    }
    const tip = await ctx.git(root, 'rev-parse', name)
    const count = await ctx.git(root, 'rev-list', '--count', `${name}..HEAD`)
    if (!tip || !count || !/^\d+$/.test(count)) {
      continue
    }
    if (bestCount === null || Number(count) < bestCount) {
      best = tip
      bestCount = Number(count)
    }
  }
  return best
}

async function branchBase(ctx: Ctx, root: string) {
  const head = await ctx.git(root, 'rev-parse', 'HEAD')
  const trunk = await trunkBase(ctx, root)
  const base = (await stackBase(ctx, root, trunk)) ?? trunk
  return !base || base === head ? null : base
}

async function foldProblem(ctx: Ctx, segment: string[], tokens: string[]) {
  if (ctx.env[FOLD_OVERRIDE] || tokens.includes(`${FOLD_OVERRIDE}=1`)) {
    return undefined
  }
  if (['--fixup', '--squash', '--amend'].some(opt => segment.includes(opt)) || segment.some(t => t.startsWith('--fixup=') || t.startsWith('--squash='))) {
    return undefined
  }
  const root = await ctx.git(ctx.cwd, 'rev-parse', '--show-toplevel')
  if (!root) {
    return undefined
  }
  const base = await branchBase(ctx, root)
  if (!base) {
    return undefined
  }
  const staged = await ctx.git(root, 'diff', '--cached', '--name-only', '--diff-filter=ACMR')
  if (!staged) {
    return undefined
  }
  const owners = new Map<string, string[]>()
  for (const raw of staged.split('\n')) {
    const name = raw.trim()
    if (!name) {
      continue
    }
    const found = await ctx.git(root, 'log', '--format=%h %s', '-1', `${base}..HEAD`, '--', name)
    if (found) {
      owners.set(found, [...(owners.get(found) ?? []), name])
    }
  }
  if (owners.size === 0) {
    return undefined
  }
  const lines = [...owners.entries()]
    .sort((a, b) => b[1].length - a[1].length)
    .map(([commit, names]) => {
      const more = names.length > 3 ? `, and ${names.length - 3} more` : ''
      return `  ${commit}\n    touches ${names.slice(0, 3).join(', ')}${more}`
    })
  return `These staged files were last changed by commits on this branch:\n\n${lines.join('\n')}\n\nIf this changes behaviour one of those introduced, it belongs in that commit: \`git commit --fixup=<sha>\` then \`GIT_SEQUENCE_EDITOR=true git rebase -i --autosquash <sha>^\`. If a fold conflicts, the change spans two concerns and splits. Only when this is genuinely a separate concern, set ${FOLD_OVERRIDE}=1 and say in your reply why it stands alone.`
}

async function dogfoodProblem(ctx: Ctx) {
  const top = await ctx.git(ctx.cwd, 'rev-parse', '--show-toplevel')
  const slopcheck = `${ctx.pluginRoot}/scripts/slopcheck.py`
  if (!top || !CONFIG_REPOS.includes(basename(top)) || !(await ctx.exists(slopcheck))) {
    return undefined
  }
  const names = ((await ctx.git(top, 'diff', '--cached', '--name-only', '--diff-filter=ACM')) ?? '').split('\n').filter(n => n.trim().endsWith('.md'))
  const hits: string[] = []
  for (const name of names) {
    const path = `${top}/${name}`
    if (!(await ctx.exists(path))) {
      continue
    }
    const out = await ctx.run(['python3', slopcheck, path], { timeoutMs: 30000 })
    let inside = false
    for (const line of (out?.stdout ?? '').split('\n')) {
      if (line.includes('CONFIRMED') && line.includes('fix these')) {
        inside = true
      } else if (inside) {
        if (!line.trim() || /^\s*(WATCHLIST|Who fixes)/.test(line)) {
          inside = false
        } else if (line.startsWith('  ') && !line.startsWith('    ')) {
          hits.push(line.trim())
        }
      }
    }
  }
  if (hits.length === 0) {
    return undefined
  }
  const more = hits.length > 10 ? `\n... and ${hits.length - 10} more` : ''
  return `${hits.length} confirmed slopcheck ${hits.length === 1 ? 'hit' : 'hits'} in the instruction files this commit stages. The rules have to pass their own checker.\n\n${hits.slice(0, 10).join('\n')}${more}`
}

export const commitGuard: Check = async ctx => {
  const { command, raw } = ctx
  if (!command.includes('commit') || !command.includes('git') || !raw) {
    return undefined
  }
  const dogfood = await dogfoodProblem(ctx)
  if (dogfood) {
    return { deny: dogfood }
  }
  const fields = await ctx.identity()
  for (const { segment } of commitSegments(raw)) {
    if (segment.includes('--dry-run')) {
      continue
    }
    const bad = identityProblem(segment, raw, (fields.commit_email ?? '').toLowerCase())
    if (bad) {
      const address = fields.commit_email ?? ''
      if (bad.kind === 'agent') {
        return { deny: `This commit would be authored by ${bad.value}, an agent or bot.` }
      }
      if (!address) {
        return { deny: `This commit sets the committer to ${bad.value}, and ${ctx.identityPath()} is missing, so the address cannot be checked.` }
      }
      return { deny: `This commit would be committed as ${bad.value}. The committer is ${fields.name ?? ''} <${address}>.` }
    }
    const fold = await foldProblem(ctx, segment, raw)
    if (fold) {
      return { deny: fold }
    }
    const problem = messageProblem(await messageText(ctx, segment), ctx.env.CLAUDE_ALLOW_TICKET_KEYS === '1')
    if (problem) {
      return { deny: problem }
    }
  }
  return undefined
}

export type { Outcome }
