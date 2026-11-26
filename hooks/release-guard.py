#!/usr/bin/env python3
"""Хук PreToolUse на Bash: в проекте с § Выпуск (проектная часть) коммит и MR модели — только через release.py
(`~/.claude/skills/_shared/release.py`).

Блокирует `git commit` (кроме --fixup/--squash) и `glab mr create`. Тела heredoc и строки в кавычках
не проверяются: это текст, а не команда. Команды пользователя через `!` хук не видит.
Хук действует, только если в проектной части сессии есть § Выпуск «Сообщение коммита»: иначе release.py
в проекте не работает.
"""
import json
import os
import re
import sys

HARNESS = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))  # репозиторий обвязки: hooks/ → ..
sys.path.append(os.path.join(HARNESS, 'skills', '_shared'))
import project_part

START = r'(?:^|[;&|(\n`{]|\$\(|\b(?:then|do|else|xargs|sudo|time)\b)\s*(?:\w+=\S*\s+)*'
HEREDOC = re.compile(r'(<<-?\s*([\'"]?)(\w+)\2[^\n]*\n)(.*?)(\n\s*\3\s*(?:\n|$))', re.S)
QUOTED = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")
COMMIT = re.compile(START + r'git(?:\s+-[Cc]\s+\S+)*\s+commit(?![-\w])(?![^;&|\n]*\s--(?:fixup|squash)\b)')
MR_CREATE = re.compile(START + r'glab\s+mr\s+create(?![-\w])')


def active(data):
    """Выпуск через release.py настроен в проекте сессии."""
    root = os.environ.get('CLAUDE_PROJECT_DIR') or data.get('cwd')
    return project_part.value('Выпуск', 'Сообщение коммита', root) is not None


def main():
    data = json.load(sys.stdin)
    command = (data.get('tool_input') or {}).get('command') or ''
    command = HEREDOC.sub(lambda m: m.group(1) + m.group(5), command)
    command = QUOTED.sub('Q', command)
    if (COMMIT.search(command) or MR_CREATE.search(command)) and active(data):
        print(json.dumps({'hookSpecificOutput': {
            'hookEventName': 'PreToolUse',
            'permissionDecision': 'deny',
            'permissionDecisionReason': 'Коммит и MR — через ~/.claude/skills/_shared/release.py mr (сначала без --yes, '
                                        'порядок — ~/.claude/skills/_shared/release.md). '
                                        'Напрямую — только git commit --fixup/--squash.',
        }}, ensure_ascii=False))


if __name__ == '__main__':
    main()
