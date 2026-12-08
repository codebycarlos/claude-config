#!/usr/bin/env python3
"""Check the domain guard against a made-up domain.

Run with: python3 lib/tests/test-domain-guard.py
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LIB))

import domain_guard  # noqa: E402

root = Path(tempfile.mkdtemp()).resolve()
acme = root / "acme"
other = root / "other"
scratch = root / "scratch"
for folder in (acme, other, scratch):
    folder.mkdir()
subprocess.run(["git", "init", "-q", str(acme)], check=True)
subprocess.run(["git", "-C", str(acme), "remote", "add", "origin", "git@github.com:acme-org/app.git"], check=True)
clone = root / "elsewhere"
subprocess.run(["git", "init", "-q", str(clone)], check=True)
subprocess.run(["git", "-C", str(clone), "remote", "add", "origin", "https://github.com/acme-org/tools.git"], check=True)
worktree = root / "acme-wt"
subprocess.run(["git", "-C", str(acme), "commit", "-q", "--allow-empty", "-m", "init"], check=True)
subprocess.run(["git", "-C", str(acme), "worktree", "add", "-q", str(worktree)], check=True)

spec = root / "domain.json"
spec.write_text(json.dumps({
    "folders": [str(acme)],
    "scratch": [str(scratch)],
    "repos": ["acme-org/*"],
    "servers": ["linear-acme"],
    "neutral_servers": ["writing"],
    "terms": [r"\bacme\b", r"\bAC-\d+"],
}))
domain = domain_guard.load(str(spec))


def call(start, tool, tool_input, cwd=None):
    os.environ["CLAUDE_PROJECT_DIR"] = str(start)
    return domain_guard.verdict(domain, {"tool_name": tool, "tool_input": tool_input, "cwd": str(cwd or start)})


neutral = root / "setup"
neutral.mkdir()
data = json.loads(spec.read_text())
data["neutral_folders"] = [str(neutral)]
data["neutral_repos"] = ["me/setup"]
spec.write_text(json.dumps(data))
domain = domain_guard.load(str(spec))

CASES = [
    ("inside edits its own file", call(acme, "Write", {"file_path": str(acme / "a.txt"), "content": "acme"}), False),
    ("a checkout of a domain repo counts as inside", call(clone, "Write", {"file_path": str(other / "a.md"), "content": "hello"}), True),
    ("worktree counts as inside", call(worktree, "Write", {"file_path": str(worktree / "a.txt"), "content": "AC-1"}), False),
    ("inside writes scratch", call(acme, "Write", {"file_path": str(scratch / "n.md"), "content": "acme"}), False),
    ("inside writes a neutral folder", call(acme, "Write", {"file_path": str(neutral / "a.md"), "content": "hello"}), False),
    ("inside writes terms to a neutral folder", call(acme, "Write", {"file_path": str(neutral / "a.md"), "content": "AC-12"}), True),
    ("inside writes another folder", call(acme, "Write", {"file_path": str(other / "a.md"), "content": "hello"}), True),
    ("old text is not judged", call(acme, "Edit", {"file_path": str(neutral / "a.md"), "old_string": "acme", "new_string": ""}), False),
    ("inside writes to its server", call(acme, "mcp__linear-acme__save_issue", {"title": "x"}), False),
    ("inside writes to a foreign server", call(acme, "mcp__mail__send_message", {"body": "x"}), True),
    ("inside writes to a neutral server", call(acme, "mcp__writing__slopcheck", {"text": "x"}), False),
    ("inside reads a foreign server", call(acme, "mcp__mail__search_threads", {"q": "x"}), False),
    ("unknown verb counts as a write", call(acme, "mcp__mail__frobnicate", {}), True),
    ("inside gh on its repo", call(acme, "Bash", {"command": "gh pr comment 1 --body 'AC-3 done'"}), False),
    ("inside gh on a foreign repo", call(acme, "Bash", {"command": "gh pr comment 1 --repo you/x --body hi"}), True),
    ("inside gh on a neutral repo", call(acme, "Bash", {"command": "gh pr comment 1 --repo me/setup --body hi"}), False),
    ("inside gh terms on a neutral repo", call(acme, "Bash", {"command": "gh pr create --repo me/setup --title 'from acme'"}), True),
    ("inside pushes a foreign checkout", call(acme, "Bash", {"command": f"git -C {other} push"}), True),
    ("inside pushes a neutral checkout", call(acme, "Bash", {"command": f"git -C {neutral} push"}), False),
    ("a variable set earlier names the checkout", call(acme, "Bash", {"command": f"R={acme}; git -C $R commit -m x"}), False),
    ("a variable set earlier names a foreign checkout", call(acme, "Bash", {"command": f"R={other}; git -C ${{R}} push"}), True),
    ("read-only commands pass", call(acme, "Bash", {"command": f"git -C {other} log; gh pr view 1 --repo you/x"}), False),
    ("inside cp into another folder", call(acme, "Bash", {"command": f"cp a {other}/"}), True),
    ("inside cp into itself", call(acme, "Bash", {"command": f"cp a {acme}/b"}), False),
    ("inside cp into scratch", call(acme, "Bash", {"command": f"cp a {scratch}/"}), False),
    ("inside mv into another folder", call(acme, "Bash", {"command": f"mv a {other}/b"}), True),
    ("inside mkdir another folder", call(acme, "Bash", {"command": f"mkdir -p {other}/x"}), True),
    ("inside redirect to another folder", call(acme, "Bash", {"command": f"echo hi > {other}/a.txt"}), True),
    ("inside append redirect", call(acme, "Bash", {"command": f"echo hi >> {other}/a.txt"}), True),
    ("inside attached redirect", call(acme, "Bash", {"command": f"echo hi >{other}/a.txt"}), True),
    ("inside stderr merge passes", call(acme, "Bash", {"command": "ls 2>&1 | head"}), False),
    ("inside tee to another folder", call(acme, "Bash", {"command": f"echo hi | tee {other}/a.txt"}), True),
    ("inside -o flag to another folder", call(acme, "Bash", {"command": f"curl -o {other}/a.png http://x"}), True),
    ("inside --output flag", call(acme, "Bash", {"command": f"tool --output={other}/a.png"}), True),
    ("inside --out flag", call(acme, "Bash", {"command": f"tool --out {other}/a.png"}), True),
    ("inside relative redirect stays inside", call(acme, "Bash", {"command": "echo hi > a.txt"}), False),
    ("inside HOME expansion crosses", call(acme, "Bash", {"command": "cp a $HOME/__no_such_domain__/"}), True),
    ("outside cp does nothing", call(other, "Bash", {"command": f"cp a {acme}/"}), False),
    ("outside does nothing", call(other, "Write", {"file_path": str(acme / "a.txt"), "content": "AC-1"}), False),
    ("outside server write passes", call(other, "mcp__linear-acme__save_issue", {"title": "acme"}), False),
    ("outside push passes", call(other, "Bash", {"command": f"cd {acme} && git push"}), False),
]

data["terms"] = [r"\bacme\b", r"\bAC-\d+", "zeta"]
spec.write_text(json.dumps(data))
domain = domain_guard.load(str(spec))
os.environ["GUARD_TEST_SCRATCH"] = str(scratch)


def bash(command, start=acme):
    return call(start, "Bash", {"command": command})


CASES += [
    ("a newline ends a command", bash(f"mkdir -p out\nls {other}"), False),
    ("a heredoc body is not part of the command", bash(f"D={scratch}/x; mkdir -p $D\ncat > $D/a <<'EOF'\nsee //x and > {other}/y | tee {other}/z\nEOF"), False),
    ("a comment writes nothing", bash(f"ls # > {other}/x"), False),
    ("grep -o takes a pattern", bash(f"grep -o '{other}/.*' f"), False),
    ("rg -o takes no value", bash(f"rg -o '{other}' src"), False),
    ("find -o is an or", bash("find . -name a -o -name b"), False),
    ("cd - returns to the last folder", bash(f"cd {other} && cd - && touch x"), False),
    ("cp -t names the destination", bash(f"cp -t {acme}/d {other}/a {other}/b"), False),
    ("touch -r reads its reference", bash(f"touch -r {other}/ref new"), False),
    ("a quoted > is text", bash(f"gh pr comment 1 --body '>{other}/q'"), False),
    ("a [[ comparison is not a redirect", bash(f"[[ $a > {other} ]] && echo y"), False),
    ("gh placeholders mean the current repo", bash("gh api repos/{owner}/{repo}/pulls/1/comments -f body=x"), False),
    ("gh --repo given as a URL", bash("gh pr comment 1 --repo https://github.com/acme-org/app --body ok"), False),
    ("gh -X GET after a field is a read", bash("gh api repos/you/x/pulls -f state=open -X GET"), False),
    ("a worktree made in the same command is the domain's", bash(f"git -C {acme} worktree add {scratch}/wt -b y && git -C {scratch}/wt commit -m z"), False),
    ("an environment variable expands", bash("touch $GUARD_TEST_SCRATCH/a"), False),
    ("$_ is the last argument, not the guard's own", bash(f"mkdir -p {scratch}/u && cd $_ && touch a"), False),
    ("a commit in a scratch repo passes", bash(f"git init -q {scratch}/r && cd {scratch}/r && git commit -qm i"), False),
    ("a loop over neutral folders passes", bash(f"for d in {neutral} {scratch}; do touch $d/a; done"), False),
    ("echo of a term into a neutral folder asks", bash(f"echo AC-12 >> {neutral}/a"), True),
    ("echo of plain text into a neutral folder passes", bash(f"echo hello >> {neutral}/a"), False),
    ("a heredoc carrying a term into a neutral folder asks", bash(f"cat > {neutral}/a <<'X'\nthe zeta app\nX"), True),
    ("sed writing a term into a neutral folder asks", bash(f"sed -i '' 's/a/AC-12/' {neutral}/a"), True),
    ("a copy from the domain into a neutral folder passes", bash(f"cp {acme}/a {neutral}/a"), False),
    ("a subshell cd does not carry over", bash(f"(cd {other}) && touch a"), False),
    ("sed -i inside passes", bash("sed -i '' 's/a/b/' f"), False),
    ("a term inside a longer word is not the term", call(acme, "Write", {"file_path": str(neutral / "a.md"), "content": "zetabyte"}), False),
    ("a term on its own still counts", call(acme, "Write", {"file_path": str(neutral / "a.md"), "content": "the zeta app"}), True),
    ("a get tool is a read", call(acme, "mcp__mail__get_draft", {}), False),
    ("recall is a read", call(acme, "mcp__mail__Recall-Context", {}), False),
    ("a camelCase read is a read", call(acme, "mcp__mail__getJiraIssue", {}), False),
    ("signing in is not a write", call(acme, "mcp__mail__complete_authentication", {}), False),
    ("certify is a write", call(acme, "mcp__mail__certify_query", {}), True),
    ("the first verb decides", call(acme, "mcp__mail__Bulk-Edit-Events", {}), True),
    ("a write inside a loop", bash(f"for f in a b; do cp $f {other}/; done"), True),
    ("a write inside an if", bash(f"if true; then touch {other}/z; fi"), True),
    ("a cd inside a subshell", bash(f"(cd {other} && touch a)"), True),
    ("pushd changes folder", bash(f"pushd {other} && touch a"), True),
    ("bash -c is read", bash(f"bash -c 'echo x > {other}/f'"), True),
    ("a command substitution is read", bash(f"echo $(cp a {other}/b)"), True),
    ("sudo wraps a command", bash(f"sudo tee {other}/x"), True),
    ("env wraps a command", bash(f"env X=1 cp a {other}/b"), True),
    ("xargs wraps a command", bash(f"ls | xargs -I{{}} cp {{}} {other}/"), True),
    ("find -exec runs a command", bash(f"find . -exec cp {{}} {other}/ \\;"), True),
    ("rm writes", bash(f"rm -rf {other}/x"), True),
    ("sed -i writes its files", bash(f"sed -i '' 's/a/b/' {other}/f"), True),
    ("python -c writes a file", bash(f"python3 -c \"open('{other}/x', 'w')\""), True),
    ("a redirect glued to a word", bash(f"echo a>{other}/x"), True),
    ("a redirect before the command", bash(f"> {other}/x ls"), True),
    ("a clobber redirect", bash(f"ls >|{other}/x"), True),
    ("a >& file redirect", bash(f"ls >& {other}/x"), True),
    ("export sets a variable", bash(f"export D={other}; cp a $D/x"), True),
    ("a command on a later line", bash(f"ls\ncp a {other}/b"), True),
    ("an apostrophe in a heredoc body", bash(f"cat <<EOF > {other}/out\ndon't\nEOF"), True),
    ("tar -C extracts into a folder", bash(f"tar -xzf x.tgz -C {other}/d"), True),
    ("unzip -d extracts into a folder", bash(f"unzip x.zip -d {other}/d"), True),
    ("wget -O writes a file", bash(f"wget -O {other}/a.zip http://x"), True),
    ("gcc -o joined to its value", bash(f"gcc -o{other}/out a.c"), True),
    ("gh --method=POST is a write", bash("gh api repos/you/x/issues --method=POST"), True),
    ("gh run rerun is a write", bash("gh run rerun 1 --repo you/x"), True),
    ("gh download into another folder", bash(f"gh release download v1 -R acme-org/app -D {other}/rel"), True),
    ("GH_REPO names the repo", bash("GH_REPO=you/x gh pr comment 3 -b hi"), True),
    ("a PR URL names the repo", bash("gh pr comment https://github.com/you/x/pull/3 -b hi"), True),
    ("git clone into another folder", bash(f"git clone https://github.com/acme-org/app {other}/app"), True),
    ("git worktree add into another folder", bash(f"git worktree add {other}/wt"), True),
    ("a loop reaching another folder asks", bash(f"for d in {scratch} {other}; do f=$d/a; touch $f; done"), True),
    ("find -exec rm reaches the folder find searches", bash(f"find {other} -name x -exec rm {{}} \\;"), True),
    ("find -exec grep in another folder passes", bash(f"find {other} -name x -exec grep y {{}} \\;"), False),
    ("a push to another repo's URL asks", bash("git push https://github.com/foo/bar main"), True),
    ("git pull in another repo asks", bash(f"git -C {other} pull"), True),
    ("git checkout in another repo asks", bash(f"git -C {other} checkout -b x"), True),
    ("git stash list in another repo passes", bash(f"git -C {other} stash list"), False),
    ("git branch in another repo passes", bash(f"git -C {other} branch --show-current"), False),
    ("python writing through a literal variable asks", bash(f"python3 -c \"p='{other}/y'; open(p,'w')\""), True),
    ("python writing to scratch through a variable passes", bash(f"python3 -c \"p='{scratch}/y'; open(p,'w')\""), False),
    ("os.system with a literal command asks", bash(f"python3 -c \"import os; os.system('rm {other}/y')\""), True),
    ("subprocess with a literal list asks", bash(f"python3 -c \"import subprocess; subprocess.run(['touch', '{other}/y'])\""), True),
]



def equip_in(start, keys):
    data = json.loads(spec.read_text())
    data["plugins"] = keys
    spec.write_text(json.dumps(data))
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(start))
    subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(LIB)!r}); import domain_guard; sys.exit(domain_guard.equip({str(spec)!r}))"],
                   input="{}", text=True, env=env, capture_output=True, check=True)
    settings = start / ".claude" / "settings.local.json"
    return json.loads(settings.read_text()).get("enabledPlugins") if settings.exists() else None


(worktree / ".claude").mkdir()
(worktree / ".claude" / "settings.local.json").write_text(json.dumps({"enabledPlugins": {"x@m": False}, "outputStyle": "Concise"}))
CASES += [
    ("equip enables plugins inside", equip_in(worktree, ["x@m", "y@m"]), {"x@m": True, "y@m": True}),
    ("equip leaves outside alone", equip_in(other, ["x@m"]), None),
]

def rules_in(start):
    (root / "rules").mkdir(exist_ok=True)
    (root / "rules" / "a.md").write_text("Files go to ~/Out.")
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(start))
    out = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(LIB)!r}); import domain_guard; sys.exit(domain_guard.rules({str(spec)!r}))"],
                         input="{}", text=True, env=env, capture_output=True, check=True).stdout
    return "Files go to ~/Out." in out


CASES += [
    ("rules print inside", rules_in(acme), True),
    ("rules stay quiet outside", rules_in(other), False),
]

def run_out(start, tool, tool_input):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(start))
    env.pop("CLAUDE_DOMAIN_OVERRIDE", None)
    payload = json.dumps({"cwd": str(start), "tool_name": tool, "tool_input": tool_input})
    out = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(LIB)!r}); import domain_guard; sys.exit(domain_guard.run({str(spec)!r}))"],
                         input=payload, text=True, env=env, capture_output=True)
    try:
        return out.returncode, json.loads(out.stdout)["hookSpecificOutput"]["permissionDecision"]
    except (ValueError, KeyError):
        return out.returncode, None


CASES += [
    ("refusal asks for approval", run_out(acme, "Write", {"file_path": str(other / "a.txt"), "content": "x"}), (0, "ask")),
    ("allowed write is silent", run_out(acme, "Write", {"file_path": str(acme / "a.txt"), "content": "x"}), (0, None)),
]

failures = 0
for name, got, expected in CASES:
    if got != expected:
        failures += 1
        print(f"FAIL {name}: got {got}, expected {expected}")

print("ok" if not failures else f"{failures} failed")
sys.exit(1 if failures else 0)
