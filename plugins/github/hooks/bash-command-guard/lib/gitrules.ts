import { basename, gitRuns, splitRaw } from '../../bash-command-common/shell'
import { targetPlan } from '../../bash-command-common/target'
import type { Check } from '../../bash-command-common/types'

const CREATE_OPTS = new Set(['-b', '-B', '-c', '-C'])
const BRANCH_NON_CREATE = new Set(['-l', '--list', '-d', '-D', '--delete', '-m', '-M', '--move', '-a', '--all', '-r', '--remotes', '-v', '-vv', '--verbose', '--show-current', '--merged', '--no-merged', '--contains', '--no-contains', '--points-at', '--sort', '--format', '--edit-description', '--set-upstream-to', '-u', '--unset-upstream', '--copy', '-c', '-C'])
const REQUIRED_FORM = 'Branch names must be flat <ticket-key>-<slug>, all lower case, for example ab-123-login-timeout.'
const RELEASE_BRANCH = /^release\/[a-z0-9]+(-[a-z0-9]+)*\/\d+\.\d+\.\d+$/
const BARE_TICKET = /^[A-Za-z]{2,5}-\d+$/
const UPPER_TICKET = /^[A-Za-z]*[A-Z][A-Za-z]*-\d+/
const AGENT_PREFIX = /^(claude|codex|gemini|copilot|cursor|agent|bot|ai|assistant)[/-]/i

function looksGenerated(name: string) {
  const parts = name.split('-')
  if (parts.length < 3) {
    return false
  }
  const tail = parts[parts.length - 1]
  return /^[0-9a-f]{4,12}$/.test(tail) && /\d/.test(tail) && parts.slice(0, -1).every(part => /^[a-z]+$/.test(part))
}

export function branchNameProblem(name: string) {
  if (RELEASE_BRANCH.test(name)) {
    return undefined
  }
  if (name.includes('/')) {
    return `'${name}' has a slash in it. Slashed refs become directories and collide on a case-insensitive filesystem, breaking fetch for the whole team. ${REQUIRED_FORM}`
  }
  if (AGENT_PREFIX.test(name)) {
    return `'${name}' carries an agent prefix. ${REQUIRED_FORM}`
  }
  if (BARE_TICKET.test(name)) {
    return `'${name}' is a bare ticket key with no slug describing the work. ${REQUIRED_FORM}`
  }
  if (looksGenerated(name)) {
    return `'${name}' is an auto-generated name. Name the branch after the ticket and the work. ${REQUIRED_FORM}`
  }
  if (UPPER_TICKET.test(name)) {
    return `'${name}' has an upper-case ticket key. ${REQUIRED_FORM}`
  }
  return undefined
}

function optionValue(args: string[], options: Set<string>) {
  for (let index = 0; index < args.length; index += 1) {
    const token = args[index]
    if (options.has(token)) {
      return args[index + 1]
    }
    for (const option of options) {
      if (option.length === 2 && token.startsWith(option) && token.length > 2) {
        return token.slice(2)
      }
    }
  }
  return undefined
}

function candidateNames(sub: string, args: string[]) {
  if (sub === 'checkout' || sub === 'switch') {
    const name = optionValue(args, CREATE_OPTS)
    return name ? [name] : []
  }
  if (sub === 'branch') {
    if (args.some(arg => BRANCH_NON_CREATE.has(arg))) {
      return []
    }
    return args.filter(arg => !arg.startsWith('-')).slice(0, 1)
  }
  if (sub === 'worktree') {
    if (args[0] !== 'add') {
      return []
    }
    const name = optionValue(args.slice(1), new Set(['-b', '-B']))
    return name ? [name] : []
  }
  return []
}

function forcedWithoutStartPoint(sub: string, args: string[]) {
  if (sub !== 'branch' || !args.some(arg => arg === '-f' || arg === '--force')) {
    return false
  }
  if (args.some(arg => BRANCH_NON_CREATE.has(arg))) {
    return false
  }
  const positional = args.filter(arg => !arg.startsWith('-'))
  return positional.length < 2 || positional[1] === ''
}

export const branchGuard: Check = ctx => {
  const { command, raw } = ctx
  if (!command.includes('git') || !['checkout', 'switch', 'branch', 'worktree'].some(word => command.includes(word)) || !raw) {
    return undefined
  }
  for (const { sub, args } of gitRuns(raw)) {
    if (forcedWithoutStartPoint(sub, args)) {
      return { deny: '`git branch -f <name>` with no start point resets the branch to HEAD, usually main, and a variable that expanded to nothing looks exactly like this. Give the commit explicitly, and check it is not empty first.' }
    }
    for (const name of candidateNames(sub, args)) {
      const found = branchNameProblem(name)
      if (found) {
        return { deny: found }
      }
    }
  }
  return undefined
}

export const targetGuard: Check = ctx => {
  const plan = targetPlan(ctx)
  return plan && 'deny' in plan ? { deny: plan.deny } : undefined
}

const IDENTITY_RUN = /\bgit\b[^;&|\n`]*?\bconfig\b([^;&|\n`]*)/g
const IDENTITY_SAFE = new Set(['--global', '--system', '--get', '--get-all', '--get-regexp', '--list', '-l', '--unset', '--unset-all', '--file', '-f', '--blob'])
const IDENTITY_KEY = /^user\.(name|email)$/i

function writesIdentity(args: string) {
  const words = (splitRaw(args) ?? args.split(/\s+/).filter(Boolean)).map(w => w.replace(/^["'()]+|["'()]+$/g, ''))
  if (words.some(w => IDENTITY_SAFE.has(w) || w.startsWith('--file=') || w.startsWith('--blob='))) {
    return false
  }
  const at = words.findIndex(w => IDENTITY_KEY.test(w))
  return at >= 0 && words.slice(at + 1).some(w => w && !w.startsWith('-'))
}

export const identityGuard: Check = ctx => {
  const text = ctx.command
  if (!text.includes('config') || !text.includes('user.')) {
    return undefined
  }
  if (ctx.env.CLAUDE_ALLOW_REPO_GIT_IDENTITY === '1' || text.includes('CLAUDE_ALLOW_REPO_GIT_IDENTITY=1')) {
    return undefined
  }
  const hit = [...text.matchAll(IDENTITY_RUN)].some(match => writesIdentity(match[1]))
  return hit ? { deny: 'Repo git identity is blocked; use git -c user.name=t -c user.email=t@t commit, or GIT_AUTHOR_*/GIT_COMMITTER_* env. CLAUDE_ALLOW_REPO_GIT_IDENTITY=1 overrides.' } : undefined
}

export { basename }
