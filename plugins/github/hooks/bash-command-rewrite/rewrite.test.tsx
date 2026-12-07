import { expect, test } from 'claude-code/testing'
import { arrange, verdict } from '../bash-command-common/testing'

const STAR = '*'
const RELATIVE_AMEND = 'cd sub && git commit --amend --no-edit'

test('a history rewrite after a relative cd gets -C and the model is told', async ($, on) => {
  const { bash, ran } = arrange($, on, { cwd: '/work/repo' })
  const result = await bash(RELATIVE_AMEND)
  expect(ran).toEqual(["cd sub && git -C '/work/repo/sub' commit --amend --no-edit"])
  expect(result.context?.join('\n')).toMatch(/bash-command-rewrite added -C \/work\/repo\/sub to the git command that rewrites history after a cd/)
})



test('a glob after --include or --exclude is quoted and the model is told', async ($, on) => {
  const { bash, ran } = arrange($, on)
  const result = await bash(`grep -rn foo --include=${STAR}.ts --exclude=${STAR}.min.js .`)
  expect(ran).toEqual([`grep -rn foo --include='${STAR}.ts' --exclude='${STAR}.min.js' .`])
  expect(result.context?.join('\n')).toMatch(/bash-command-rewrite single-quoted the unquoted --include\/--exclude glob/)
})


const GLOB_ALLOWED = [
  `grep -rn foo --include='${STAR}.ts' .`,
  `grep -rn foo --include="${STAR}.ts" .`,
  `grep -rn foo "--include=${STAR}.ts" .`,
  'grep -rn foo --include=Makefile .',
  `bash -c 'grep -rn foo --include=${STAR}.ts .'`,
  `cat > n.md <<'EOF'\nwriting --include=${STAR}.ts unquoted breaks under zsh\nEOF`,
  `echo '{"command":"grep --include=${STAR}.ts ."}' | python3 h.py`,
  `python3 -c "print('--include=${STAR}.ts')"`,
  'echo hi',
  `rg -n foo -g '${STAR}.ts' .`,
]

test('quoted, data and unrelated globs are left alone', async ($, on) => {
  const { bash, ran } = arrange($, on)
  for (const command of GLOB_ALLOWED) {
    expect(verdict(await bash(command))).toBe('allow')
  }
  expect(ran).toEqual(GLOB_ALLOWED)
})
