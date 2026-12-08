"""Split a shell command into words the way the shell separates commands.

`shlex.split` keeps an unspaced operator glued to its neighbour, so
`git push origin branch; git status` yields the refspec `branch;`. A guard that
looks the refspec up then finds no such ref and checks nothing. Here `;`, `&&`,
`||`, `|` and `&` always come out as words of their own, while a quoted `a;b`
and a redirection such as `2>&1` or `&>log` stay one word.

`tokens` is the fuller reader for a guard that has to follow what a command
writes: it ends a command at a newline, reads here-document bodies apart from
the command, drops comments, and returns the commands inside `$(...)`,
backticks and `<(...)` so they can be checked too.
"""

import re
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


class Op(str):
    """A shell operator: a command separator or a redirection, never quoted text."""


class Heredoc(str):
    """A here-document body, placed straight after its delimiter word."""


SEPARATOR_OPS = {";;", "&&", "||", "|&", ";", "&", "|", "(", ")", "\n"}
OPERATORS = (
    "&>>", "<<<", "<<-",
    "&>", "&&", "||", "|&", ";;", ">>", ">|", ">&", "<<", "<>", "<&",
    ";", "&", "|", "(", ")", ">", "<", "\n",
)
DQ_ESCAPE = re.compile(r'\\([\\"$`\n])')


def _tick(text, i):
    while i < len(text):
        if text[i] == "\\":
            i += 2
            continue
        if text[i] == "`":
            return i
        i += 1
    return len(text)


def _dq_end(text, i):
    """(end of the content, index after the closing quote) for a double-quoted run."""
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == '"':
            return i, i + 1
        if text.startswith("$(", i):
            i = _close(text, i + 2, "(", ")") + 1
            continue
        if c == "`":
            i = _tick(text, i + 1) + 1
            continue
        i += 1
    return len(text), len(text)


def _close(text, i, opener, closer):
    """Index of the bracket that closes one opened just before i."""
    depth = 1
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "'":
            j = text.find("'", i + 1)
            i = len(text) if j < 0 else j + 1
            continue
        if c == '"':
            i = _dq_end(text, i + 1)[1]
            continue
        if c == opener:
            depth += 1
        elif c == closer:
            depth -= 1
            if not depth:
                return i
        i += 1
    return len(text)


def _subs_in(text):
    found, i = [], 0
    while i < len(text):
        if text.startswith("$((", i):
            i = _close(text, i + 3, "(", ")") + 2
        elif text.startswith("$(", i):
            end = _close(text, i + 2, "(", ")")
            found.append(text[i + 2:end])
            i = end + 1
        elif text[i] == "`":
            end = _tick(text, i + 1)
            found.append(text[i + 1:end])
            i = end + 1
        elif text[i] == "\\":
            i += 2
        else:
            i += 1
    return found


def _bodies(text, i, pending):
    """Read here-document bodies from i; return them and where the command resumes."""
    found = []
    for delimiter, strip, quoted, index in pending:
        lines = []
        while i < len(text):
            end = text.find("\n", i)
            end = len(text) if end < 0 else end
            line = text[i:end]
            i = end + 1
            if (line.lstrip("\t") if strip else line) == delimiter:
                break
            lines.append(line)
        found.append((index, "\n".join(lines), quoted))
    return found, min(i, len(text))


def _at_command_start(out):
    if not out:
        return True
    return isinstance(out[-1], Op) and out[-1] in SEPARATOR_OPS


def tokens(command):
    """Shell tokens of a command, plus the commands nested inside it.

    Returns (tokens, subcommands). Each token is a plain str word, an Op, or a
    Heredoc body. Words keep `$NAME` and `$(...)` as literal text.
    """
    text, n = command, len(command)
    out, subs, pending, bodies = [], [], [], []
    word, started, quoted = [], False, False
    expect_delimiter, in_test = None, False
    i = 0

    def flush():
        nonlocal word, started, quoted, expect_delimiter, in_test
        if not started:
            return
        value = "".join(word)
        out.append(value)
        if expect_delimiter:
            pending.append((value, expect_delimiter == "<<-", quoted, len(out)))
            expect_delimiter = None
        elif not quoted:
            in_test = {"[[": True, "]]": False}.get(value, in_test)
        word, started, quoted = [], False, False

    while i < n:
        c = text[i]
        fresh = not started
        if c == "\\":
            if text.startswith("\n", i + 1):
                i += 2
                continue
            word.append(text[i + 1:i + 2])
            started = True
            i += 2
            continue
        if c == "'":
            j = text.find("'", i + 1)
            j = n if j < 0 else j
            word.append(text[i + 1:j])
            started = quoted = True
            i = j + 1
            continue
        if c == '"':
            end, nxt = _dq_end(text, i + 1)
            inner = text[i + 1:end]
            subs.extend(_subs_in(inner))
            word.append(DQ_ESCAPE.sub(lambda m: "" if m.group(1) == "\n" else m.group(1), inner))
            started = quoted = True
            i = nxt
            continue
        if text.startswith("$((", i):
            end = _close(text, i + 3, "(", ")")
            word.append(text[i:end + 2])
            started = True
            i = end + 2
            continue
        if text.startswith("$(", i):
            end = _close(text, i + 2, "(", ")")
            subs.append(text[i + 2:end])
            word.append(text[i:end + 1])
            started = True
            i = end + 1
            continue
        if text.startswith("${", i):
            end = _close(text, i + 2, "{", "}")
            word.append(text[i:end + 1])
            started = True
            i = end + 1
            continue
        if c == "`":
            end = _tick(text, i + 1)
            subs.append(text[i + 1:end])
            word.append(text[i:end + 1])
            started = True
            i = end + 1
            continue
        process_substitution = fresh and text.startswith(("<(", ">("), i)
        if process_substitution:
            end = _close(text, i + 2, "(", ")")
            subs.append(text[i + 2:end])
            word.append(text[i:end + 1])
            started = True
            i = end + 1
            continue
        comment = fresh and c == "#"
        if comment:
            end = text.find("\n", i)
            i = n if end < 0 else end
            continue
        if c in " \t":
            flush()
            i += 1
            continue
        current = "".join(word)
        array_value = c == "(" and current.endswith("=") and not quoted
        if array_value:
            end = _close(text, i + 1, "(", ")")
            word.append(text[i:end + 1])
            i = end + 1
            continue
        arithmetic = fresh and text.startswith("((", i) and _at_command_start(out)
        if arithmetic:
            end = _close(text, i + 2, "(", ")")
            word.append(text[i:end + 2])
            started = True
            i = end + 2
            continue
        test_operator = in_test and c in "<>()"
        if test_operator:
            word.append(c)
            started = True
            i += 1
            continue
        if c in "&|;<>()\n":
            op = next(o for o in OPERATORS if text.startswith(o, i))
            fd_number = op[0] in "<>" and current.isdigit() and not quoted
            prefix = ""
            if fd_number:
                prefix, word, started = current, [], False
            else:
                flush()
            out.append(Op(prefix + op))
            i += len(op)
            if op in ("<<", "<<-"):
                expect_delimiter = op
            if op in (";", "\n"):
                in_test = False
            bodies_follow = op == "\n" and pending
            if bodies_follow:
                read, i = _bodies(text, i, pending)
                bodies.extend(read)
                pending = []
            continue
        word.append(c)
        started = True
        i += 1
    flush()
    if pending:
        bodies.extend(_bodies("", 0, pending)[0])
    for index, body, was_quoted in sorted(bodies, key=lambda b: b[0], reverse=True):
        out.insert(index, Heredoc(body))
        if not was_quoted:
            subs.extend(_subs_in(body))
    return out, subs
