import type { Register } from 'claude-code'
import { DEFAULT_PEOPLE, followUp, headingName, mapNames, unbacked } from './logic'

export const register: Register = on => {
  let answeringFollowUp = false
  let people: Set<string> | undefined

  on('turn.complete', { reason: 'answer' }, async ($, e, next) => {
    const out = await next(e)
    const isMainAnswer = e.agentId === undefined && e.reason === 'answer'
    if (!isMainAnswer) {
      return out
    }
    if (answeringFollowUp) {
      answeringFollowUp = false
      return out
    }
    if (!e.answer.trim()) {
      return out
    }
    people ??= await loadPeople($)
    const misses = unbacked(e.answer, people)
    if (misses.length) {
      answeringFollowUp = true
      $.prompt.submit({ text: followUp(misses[0]) }).catch(() => undefined)
    }
    return out
  }).catch(($, e, next) => next(e))
}

async function loadPeople($: any): Promise<Set<string>> {
  const found = new Set(DEFAULT_PEOPLE)
  const home = (await $.env.get('HOME').catch(() => undefined)) ?? ''
  const base = `${home}/.claude`
  try {
    for (const entry of await $.fs.list(`${base}/reviewers`)) {
      if (entry.name.endsWith('.md')) {
        const name = headingName(await $.fs.read(`${base}/reviewers/${entry.name}`).catch(() => ''))
        if (name) found.add(name)
      }
    }
  } catch {}
  try {
    for (const project of await $.fs.list(`${base}/projects`)) {
      const file = `${base}/projects/${project.name}/memory/github-login-name-map.md`
      if (await $.fs.exists(file)) {
        for (const name of mapNames(await $.fs.read(file))) found.add(name)
      }
    }
  } catch {}
  found.delete('Code')
  return found
}
