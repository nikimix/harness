#!/usr/bin/env python3
"""Общее для отчётов по транскриптам Claude Code (`worklog.py`, `worklog-digest.py`, `worklog-metrics.py`):
каталог транскриптов, номер задачи из ветки, имя агента обвязки, признаки проверки. Значения проекта —
проектная часть через `project_part.py` в этой же папке; ключа нет — строка в stderr, работа без него."""
import os
import re
import sys

import project_part

VERIFY_ALWAYS = r'verify-changed\.sh'


def projdir(project):
    """Каталог транскриптов: Claude Code заменяет в пути проекта всё, кроме [a-zA-Z0-9], на '-'."""
    return os.path.expanduser('~/.claude/projects/' + re.sub(r'[^a-zA-Z0-9]', '-', os.path.abspath(project)))


def skipped(section, key, what):
    print(f'{project_part.missing(section, key)} — {what}', file=sys.stderr)


def settings(project):
    """Значения проекта для отчётов, один раз на запуск."""
    root = project_part.find_root(project)
    task = project_part.value('Выпуск', 'Номер задачи в ветке', root)
    if not task:
        skipped('Выпуск', 'Номер задачи в ветке', 'задачи названы ветками')
    old = project_part.values('Отчёты', 'Прежние имена агентов', root)
    if not old:
        skipped('Отчёты', 'Прежние имена агентов', 'агенты считаются только по именам обвязки')
    verify = project_part.values('Команды', 'Признаки проверки', root)
    if not verify:
        skipped('Команды', 'Признаки проверки', 'проверкой считаются только verify-changed.sh, браузер и harness-ui-verify')
    return {'root': root, 'task': re.compile(task) if task else None, 'old': old,
            'verify': '|'.join([VERIFY_ALWAYS] + verify)}


def bare(name):
    """Имя без приставки плагина: `code-review:code-review` → `code-review`."""
    return (name or '').rsplit(':', 1)[-1]


def agent_name(name, old):
    """Прежнее имя агента обвязки из `old` → `harness-…`: приставка (`old-` — `old-impl` → `harness-impl`)
    или имя целиком (`strategy-reviewer` → `harness-strategy-reviewer`)."""
    name = bare(name)
    for o in old:
        if o.endswith('-') and name.startswith(o):
            return 'harness-' + name[len(o):]
        if name == o:
            return 'harness-' + name
    return name


def task_id(branch, task):
    m = task.search(branch or '') if task else None
    return m.group('id') if m else None
