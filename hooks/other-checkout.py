#!/usr/bin/env python3
"""Хук на Edit|Write|Bash: работа в другом проекте — с одним подтверждением пользователя на сессию.

PreToolUse: изменение в другом проекте, ещё не разрешённом в этой сессии, — вопрос пользователю.
PostToolUse / PostToolUseFailure: вызов выполнен, значит пользователь разрешил — проект запоминается
до конца сессии, дальше изменения в нём идут без вопросов.

Edit/Write — любой файл вне текущего checkout, /tmp, ~/.claude и репозитория обвязки; проект — его git-корень.
Bash — команда, которая меняет файлы или ветку в другом checkout этого репозитория
(`git worktree list`); чтение (`git status`, `git diff`, `grep`, `cat`) проходит без вопроса.
Рабочая папка команды отслеживается по `cd`, пути — с подстановкой `VAR=…` из той же команды.
Команды проекта, которые пишут в рабочую папку, — проектная часть § Команды «Пишут в рабочую папку»;
без неё — только общие (`--fix`, `prettier --write`, установка пакетов).
`.claude/` любого checkout и репозиторий обвязки — обвязка, а не код: правки в них проходят без вопроса.
"""
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile

HARNESS = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))  # репозиторий обвязки: hooks/ → ..
sys.path.append(os.path.join(HARNESS, 'skills', '_shared'))
import project_part

HOME = os.path.expanduser('~')
START = r'(?:^|[;&|(\n`{]|\$\(|\b(?:then|do|else|xargs|sudo|time)\b)\s*'
END = r'(?![-\w])'
GIT_WRITE = re.compile(
    START + r'git(?:\s+-C\s+(\S+))?\s+(?:switch|checkout|commit|reset|restore|merge|rebase|cherry-pick|pull|am'
    r'|apply|add|rm|mv|clean|stash(?!\s+(?:list|show))|branch\s+-[dDmMfu]|worktree\s+(?:add|remove|move))' + END)
ARG_WRITE = re.compile(  # пишут в файлы из своих аргументов; у cp и ln — только в последний
    START + r'((?:touch|rm|rmdir|mv|cp|mkdir|ln|truncate|patch)(?=\s)'
    + r'|(?:sed|perl)(?:\s+-[a-zA-Z]+)*\s+-[a-zA-Z]*i' + END + r')([^;&|\n]*)')
CWD_WRITE = (  # пишут в файлы рабочей папки; команды проекта добавляет cwd_write()
    r'\s--fix' + END + r'|\bprettier\b[^;&|\n]*\s--write' + END
    + r'|' + START + r'(?:yarn|npm|npx)(?:\s+-\S+)*\s+(?:add|remove|install|i)' + END)
REDIRECT = re.compile(r'(?:^|[^<>&\d])\d?>>?\s*([^\s;&|)<>]+)|' + START + r'tee\s+(?:-a\s+)?([^\s;&|)<>]+)')
CD = re.compile(START + r'(?:cd|pushd)\s+([^\s;&|)]+)')
SCRIPT = re.compile(START + r'(?:python3?|node)\b([^;&|\n]*)')
BODY_WRITE = re.compile(r'open\([^)]*[\'"][wax]\+?[\'"]|\.write\(|write_text\(|writeFileSync|fs\.writeFile|shutil\.'
                        r'|os\.(?:remove|rename|unlink|replace)')
HEREDOC = re.compile(r'(<<-?\s*([\'"]?)(\w+)\2[^\n]*\n)(.*?)(\n\s*\3\s*(?:\n|$))', re.S)
INLINE = re.compile(r'(\b(?:python3?|node)\s+(?:-\S+\s+)*?-[ce]\s+)([\'"])(.*?)(?<!\\)\2', re.S)
QUOTED = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")


def ask(reason):
    print(json.dumps({'hookSpecificOutput': {
        'hookEventName': 'PreToolUse',
        'permissionDecision': 'ask',
        'permissionDecisionReason': reason,
    }}, ensure_ascii=False))
    sys.exit(0)


def checkouts(project):
    try:
        out = subprocess.run(['git', '-C', project, 'worktree', 'list', '--porcelain'],
                             capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return [project]
    return [line[9:] for line in out.splitlines() if line.startswith('worktree ')] or [project]


def other_checkouts(project):
    return [p for p in checkouts(project) if p != project]


def boundary(path):
    return re.escape(path) + r'(?=$|[/\s"\';&|)])'


def under(path, root):
    return (path == root or path.startswith(root + '/')) and not path.startswith(root + '/.claude')


class Command:
    """Bash-команда: текст без тел скриптов, тот же текст без строк в кавычках, `cd` и переменные."""

    def __init__(self, cmd, project):
        cmd = cmd.replace('${HOME}', HOME).replace('$HOME', HOME)
        cmd = re.sub(r'(^|[\s"\'=:(])~(?=/)', lambda m: m.group(1) + HOME, cmd)
        self.raw = cmd
        self.bodies = []  # (позиция, текст скрипта)
        blank = lambda s: re.sub(r'[^\n]', ' ', s)

        def cut_heredoc(m):
            self.bodies.append((m.start(), m.group(4)))
            return m.group(1) + blank(m.group(4)) + m.group(5)

        def cut_inline(m):
            self.bodies.append((m.start(), m.group(3)))
            return m.group(1) + 'Q' * (len(m.group(3)) + 2)

        self.shell = INLINE.sub(cut_inline, HEREDOC.sub(cut_heredoc, cmd))
        self.bare = QUOTED.sub(lambda m: 'Q' * len(m.group(0)), self.shell)
        self.vars = {m.group(1): m.group(2).strip('"\'') for m in
                     re.finditer(r'(?:^|[;&\s(])([A-Za-z_]\w*)=("[^"]*"|\'[^\']*\'|[^\s;&|)]+)', self.shell)}
        self.cds = []
        for m in CD.finditer(self.bare):
            path = self.word(m.start(1), m.end(1))
            if path and path != '-':
                self.cds.append((m.start(), self.resolve(path, self.cwd(m.start()) if self.cds else project)))
        self.project = project

    def word(self, start, end):
        text = self.shell[start:end]
        try:
            parts = shlex.split(text)
        except ValueError:
            parts = text.split()
        return self.expand(parts[0]) if parts else ''

    def expand(self, text):
        return re.sub(r'\$\{?([A-Za-z_]\w*)\}?', lambda m: self.vars.get(m.group(1), m.group(0)), text)

    def resolve(self, path, cwd):
        path = self.expand(path)
        if path.startswith('$'):
            return ''
        return os.path.normpath(path if path.startswith('/') else os.path.join(cwd, path))

    def cwd(self, pos):
        last = [path for at, path in self.cds if at < pos]
        return last[-1] if last else getattr(self, 'project', '')

    def args(self, start, end):
        text = self.shell[start:end]
        try:
            words = shlex.split(text)
        except ValueError:
            words = text.split()
        return [w for w in words if not w.startswith('-')]


def cwd_write(project):
    """Общие команды, которые пишут в рабочую папку, и команды проекта (§ Команды «Пишут в рабочую папку»)."""
    own = [START + r'(?:\s+-\S+)*\s+'.join(map(re.escape, command.split())) + END
           for command in project_part.values('Команды', 'Пишут в рабочую папку', project)]
    return re.compile('|'.join([CWD_WRITE, *own]))


def bash_zone(cmd, project):
    """(что делает команда, другой checkout) или None."""
    if not any(re.search(boundary(o), cmd.replace('~/', HOME + '/').replace('$HOME', HOME))
               for o in other_checkouts(project)):
        return None
    c = Command(cmd, project)
    writes = cwd_write(project)
    for other in other_checkouts(project):
        for m in GIT_WRITE.finditer(c.bare):
            target = c.resolve(c.word(m.start(1), m.end(1)), c.cwd(m.start())) if m.group(1) else c.cwd(m.start())
            if under(target, other):
                return 'git-команда меняет ветку или файлы', other
        for m in writes.finditer(c.bare):
            if under(c.cwd(m.start()), other):
                return 'команда меняет файлы', other
        for m in ARG_WRITE.finditer(c.bare):
            args = c.args(m.start(2), m.end(2))
            if m.group(1) in ('cp', 'ln'):
                args = args[-1:]
            if any(under(c.resolve(a, c.cwd(m.start())), other) for a in args):
                return 'команда меняет файлы', other
        for m in REDIRECT.finditer(c.bare):
            group = 1 if m.group(1) else 2
            target = c.shell[m.start(group):m.end(group)]
            if not target.startswith(('&', 'Q')) and under(c.resolve(target, c.cwd(m.start())), other):
                return 'запись в файл', other
        for pos, body in c.bodies:
            if not BODY_WRITE.search(body):
                continue
            script = [m for m in SCRIPT.finditer(c.bare) if m.start() <= pos]
            script_args = c.args(script[-1].start(1), script[-1].end(1)) if script else []
            if under(c.cwd(pos), other) or re.search(boundary(other), body) \
                    or any(under(c.resolve(a, c.cwd(pos)), other) for a in script_args if '/' in a):
                return 'скрипт пишет в файлы', other
    return None


def git_root(path):
    d = os.path.dirname(path)
    while d and d != '/' and not os.path.isdir(d):
        d = os.path.dirname(d)
    probe = d
    while probe and probe != '/':
        if os.path.exists(os.path.join(probe, '.git')):
            return probe
        probe = os.path.dirname(probe)
    return d


def edit_zone(path, project):
    """(что делается, проект) для правки вне текущего checkout или None."""
    allowed = (project + '/', '/tmp/', HOME + '/.claude/', HARNESS + '/') + tuple(c + '/.claude/' for c in checkouts(project))
    if not path or path.startswith(allowed):
        return None
    zone = next((c for c in other_checkouts(project) if under(path, c)), None) or git_root(path)
    return 'правка файла', zone


def approvals(session):
    folder = os.path.join(tempfile.gettempdir(), 'claude-checkout-approvals')
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, re.sub(r'[^\w-]', '_', session or 'unknown'))


def approved(session):
    try:
        return set(open(approvals(session)).read().split('\n'))
    except OSError:
        return set()


def main():
    data = json.load(sys.stdin)
    project = os.environ.get('CLAUDE_PROJECT_DIR') or data.get('cwd') or os.getcwd()
    tool, inp = data.get('tool_name'), data.get('tool_input') or {}
    if tool in ('Edit', 'Write'):
        found = edit_zone(inp.get('file_path') or '', project)
    elif tool == 'Bash':
        found = bash_zone(inp.get('command') or '', project)
    else:
        found = None
    if not found:
        return
    what, zone = found
    session = data.get('session_id')
    if data.get('hook_event_name') == 'PreToolUse':
        if zone not in approved(session):
            ask(f'Работа в другом проекте: {os.path.basename(zone)} ({what}). '
                f'Разрешишь — до конца сессии изменения там без вопросов.')
    elif zone not in approved(session):
        with open(approvals(session), 'a') as f:
            f.write(zone + '\n')


if __name__ == '__main__':
    main()
