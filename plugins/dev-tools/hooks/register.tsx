import type { Register } from 'claude-code'
import { register as openZedDiff } from './open-zed-diff/register'
import { register as quietTranscript } from './quiet-transcript/register'

export const register: Register = (on, options) => {
  quietTranscript(on, options)
  openZedDiff(on, options)
}
