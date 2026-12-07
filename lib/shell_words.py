"""Split a shell command into words the way the shell separates commands.

`shlex.split` keeps an unspaced operator glued to its neighbour, so
`git push origin branch; git status` yields the refspec `branch;`. A guard that
looks the refspec up then finds no such ref and checks nothing. Here `;`, `&&`,
`||`, `|` and `&` always come out as words of their own, while a quoted `a;b`
and a redirection such as `2>&1` or `&>log` stay one word.
"""

import shlex


def split_words(command, comments=False):
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|")
    lexer.whitespace_split = True
    if not comments:
        lexer.commenters = ""
    words = []
    for word in lexer:
        if words and words[-1] == "&" and word.startswith(">") and (len(words) < 2 or not words[-2].endswith((">", "<"))):
            words[-1] = "&" + word
        elif words and words[-1].endswith((">", "<")) and word == "&":
            words[-1] += "&"
        elif words and words[-1].endswith((">&", "<&")):
            words[-1] += word
        else:
            words.append(word)
    return words
