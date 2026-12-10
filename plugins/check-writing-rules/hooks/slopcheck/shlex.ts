export function shlexSplit(input: string): string[] {
  const tokens: string[] = []
  let current = ''
  let inToken = false
  let i = 0
  while (i < input.length) {
    const ch = input[i] ?? ''
    if (/\s/.test(ch)) {
      if (inToken) {
        tokens.push(current)
        current = ''
        inToken = false
      }
      i += 1
    } else if (ch === "'") {
      const end = input.indexOf("'", i + 1)
      if (end < 0) {
        throw new Error('No closing quotation')
      }
      current += input.slice(i + 1, end)
      inToken = true
      i = end + 1
    } else if (ch === '"') {
      i += 1
      let closed = false
      while (i < input.length) {
        const c = input[i] ?? ''
        if (c === '"') {
          closed = true
          i += 1
          break
        }
        if (c === '\\' && i + 1 < input.length && '"\\$`\n'.includes(input[i + 1] ?? '')) {
          if (input[i + 1] !== '\n') {
            current += input[i + 1]
          }
          i += 2
        } else {
          current += c
          i += 1
        }
      }
      if (!closed) {
        throw new Error('No closing quotation')
      }
      inToken = true
    } else if (ch === '\\') {
      if (i + 1 >= input.length) {
        throw new Error('No escaped character')
      }
      if (input[i + 1] !== '\n') {
        current += input[i + 1]
      }
      inToken = true
      i += 2
    } else {
      current += ch
      inToken = true
      i += 1
    }
  }
  if (inToken) {
    tokens.push(current)
  }

  return tokens
}
