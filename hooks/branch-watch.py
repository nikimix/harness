#!/usr/bin/env python3
"""Хук: ветка рабочей папки сменилась под сессией — вопрос пользователю.

SessionStart: запоминает ветку сессии (по session_id), если ещё не запомнена — после resume
старая остаётся, и смена за время простоя всплывёт первым же вызовом.
PreToolUse: ветка не та, что запомнена, — вопрос «Ветка сменилась: X → Y».
PostToolUse / PostToolUseFailure: вызов после вопроса прошёл — пользователь разрешил: новая ветка
запоминается, сессия получает об этом строку в контекст. Ветку сменила своя команда
(`git switch|checkout|rebase|bisect`, `glab mr checkout`) — запоминается без вопроса.
"""
import json
import os
import re
import subprocess
import sys
import tempfile

OWN_SWITCH = re.compile(r'\bgit\b[^;&|\n]*\s(?:switch|checkout|rebase|bisect)\b|\b(?:glab\s+mr|gh\s+pr)\s+checkout\b')


def current_branch(project):
    try:
        out = subprocess.run(['git', '-C', project, 'branch', '--show-current'],
                             capture_output=True, text=True, timeout=3)
    except Exception:
        return None
    if out.returncode:
        return None
    return out.stdout.strip() or 'detached HEAD'


def state_path(session):
    folder = os.path.join(tempfile.gettempdir(), 'claude-branch-watch')
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, re.sub(r'[^\w-]', '_', session or 'unknown') + '.json')


def load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def save(path, branch, pending=None):
    with open(path, 'w') as f:
        json.dump({'branch': branch, 'pending': pending}, f, ensure_ascii=False)


def reply(event, **fields):
    print(json.dumps({'hookSpecificOutput': {'hookEventName': event, **fields}}, ensure_ascii=False))


def main():
    data = json.load(sys.stdin)
    project = os.environ.get('CLAUDE_PROJECT_DIR') or data.get('cwd') or os.getcwd()
    branch = current_branch(project)
    if branch is None:
        return
    path = state_path(data.get('session_id'))
    state = load(path)
    if state is None:
        save(path, branch)
        return
    known, pending = state.get('branch'), state.get('pending')
    if branch == known:
        if pending:
            save(path, branch)
        return
    event, folder = data.get('hook_event_name'), os.path.basename(project)
    if event == 'PreToolUse':
        if pending != branch:
            save(path, known, branch)
        reply(event, permissionDecision='ask',
              permissionDecisionReason=f'Ветка в {folder} сменилась под сессией: {known} → {branch}. '
                                       f'Разрешишь — сессия продолжит на {branch}.')
    elif event in ('PostToolUse', 'PostToolUseFailure'):
        if pending == branch:
            save(path, branch)
            reply(event, additionalContext=f'Ветка в {folder} сменилась вне сессии: {known} → {branch}; '
                                           f'пользователь разрешил продолжить на {branch}.')
        elif data.get('tool_name') == 'Bash' and OWN_SWITCH.search((data.get('tool_input') or {}).get('command') or ''):
            save(path, branch)


if __name__ == '__main__':
    main()
