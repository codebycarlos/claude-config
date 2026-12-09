import type { Register } from 'claude-code'
import { register as replyGuard } from './reply-guard/register'
import { register as slopcheck } from './slopcheck/register'
import { register as pastMisses } from './past-misses-context/register'
import { register as copyDraft } from './copy-draft/register'
import { register as concisionWarn } from './concision-warn/register'

export const register: Register = (on, options) => {
  replyGuard(on, options)
  slopcheck(on, options)
  pastMisses(on, options)
  copyDraft(on, options)
  concisionWarn(on, options)
}
