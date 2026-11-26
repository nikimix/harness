#!/usr/bin/env python3
"""Выпуск задачи: коммит → пуш → MR → метки задачи; ответ автопроверке в задаче.

Без --yes ничего не меняет: показывает, что будет сделано, и как подтвердить.
Значения проекта — проектная часть (`.claude/harness/project.md` от корня проекта): § Трекер «Хост и проект»,
§ Ветки и коммиты «Кандидаты базы», § Команды «Lint файлов», «Файлы для lint», § Выпуск; читает их
`project_part.py` в этой же папке. Запускать из папки проекта. Личные настройки — переменная HARNESS_RELEASE,
слова через пробел: one-line — сообщение одной строкой, no-signature — без подписи Claude, assignee-me —
исполнитель нового MR — ты; без неё скрипт этого не проверяет.

  release.py mr --message "<сообщение по формату проекта>" (--description "…" | --description-file F)
                [--amend] [--target <ветка>] [--reviewer <логин>] [--title "…"] [--files F …]
  release.py bot <id задачи> --note-file F [--close-fail] [--project <группа/проект>]

mr — в папке, из которой запущен. Номер задачи — из ветки (§ Выпуск «Номер задачи в ветке»), в сообщении
коммита тот же.
База — по `base-branch.md` в этой же папке, если не задан --target и нет открытого MR.
Коммит — все изменения `git status` (или --files), перед ним lint по ним (§ Команды «Lint файлов») и проверка
проекта (§ Выпуск «Проверка перед коммитом»).
Открытый MR в ту же ветку уже есть — только пуш. Нужен пуш с force (после amend или rebase) —
команду печатает для пользователя, сам не выполняет.
bot — картинки из заметки (`![подпись](путь.png)`, путь — от файла заметки или абсолютный)
загружаются в проект и подставляются;
--close-fail снимает метку провала автопроверки (§ Выпуск «Метка провала автопроверки»).
"""
import argparse
import json
import os
import re
import subprocess
import sys
from urllib.parse import quote

import project_part

HOST = PROJECT = ROOT = None  # из проектной части, задаются в main
MINE = set()  # личные настройки из HARNESS_RELEASE
SETTINGS = ('one-line', 'no-signature', 'assignee-me')
SIGNATURE = re.compile(r'Co-Authored-By|Generated with \[?Claude|🤖', re.I)
LOCAL_IMAGE = re.compile(r'!\[([^\]]*)\]\(((?!https?://|/uploads/)[^)\s]+)\)')
MR_FIELDS = {'remove_source_branch': 'удалить ветку после мёржа', 'squash': 'squash'}


class Stop(Exception):
    pass


def run(cmd, input=None, check=True):
    res = subprocess.run(cmd, input=input, capture_output=True, text=True)
    if check and res.returncode:
        raise Stop(f'{" ".join(cmd[:4])}…: {(res.stderr or res.stdout).strip()}')
    return res


def git(*args, check=True):
    return run(['git', *args], check=check).stdout.strip()


def api(path, method='GET', body=None):
    cmd = ['glab', 'api', '--hostname', HOST, path]
    if method != 'GET':
        cmd += ['-X', method]
    if body is not None:
        cmd += ['-H', 'Content-Type: application/json', '--input', '-']
    out = run(cmd, input=None if body is None else json.dumps(body)).stdout
    return json.loads(out) if out.strip() else None


def project_api(project):
    return 'projects/' + quote(project, safe='')


def need(section, key):
    found = project_part.value(section, key, ROOT)
    if found is None:
        raise Stop(project_part.missing(section, key))
    return found


def tracker():
    found = project_part.values('Трекер', 'Хост и проект', ROOT)
    if len(found) < 2:
        raise Stop(project_part.missing('Трекер', 'Хост и проект'))
    return found[0], found[1]


def personal():
    words = os.environ.get('HARNESS_RELEASE', '').split()
    unknown = [w for w in words if w not in SETTINGS]
    if unknown:
        raise Stop(f'HARNESS_RELEASE: неизвестно {", ".join(unknown)} — есть {", ".join(SETTINGS)}')
    return set(words)


def check_text(text, what):
    if SIGNATURE.search(text):
        raise Stop(f'{what}: подпись Claude (Co-Authored-By, «Generated with Claude», 🤖) — убери')


# --- mr -------------------------------------------------------------------------------------------

def base_branch(branch):
    refs = project_part.values('Ветки и коммиты', 'Кандидаты базы', ROOT)
    if not refs:
        raise Stop(project_part.missing('Ветки и коммиты', 'Кандидаты базы'))
    rows = []
    for line in git('for-each-ref', f'--format=%(ahead-behind:{branch}) %(refname:short)', *refs).splitlines():
        _, own, ref = line.split()
        rows.append((int(own), ref))
    if not rows:
        raise Stop('нет кандидатов в базу (' + ' '.join(refs) + ') — спроси пользователя и задай --target')
    least = min(own for own, _ in rows)
    best = [ref for own, ref in rows if own == least]
    if len(best) > 1:
        on_line = [ref for ref in best
                   if (point := git('merge-base', branch, ref))
                   in git('rev-list', '--first-parent', ref, '--not', f'{point}^@').split()]
        best = on_line or best
    if len(best) != 1:
        raise Stop('база неоднозначна: ' + ', '.join(best) + ' — спроси пользователя и задай --target')
    return best[0].removeprefix('origin/')


def changes(only, cwd):
    out = run(['git', 'status', '--porcelain=v1', '-z', '--untracked-files=all']).stdout
    items, found, i = out.split('\0'), [], 0
    while i < len(items):
        item, i = items[i], i + 1
        if not item:
            continue
        paths = [item[3:]]
        if item[0] in 'RC':
            paths.append(items[i])
            i += 1
        found.append((item[:2], paths))
    if only:
        wanted = {os.path.relpath(os.path.abspath(os.path.join(cwd, f))) for f in only}
        found = [c for c in found if wanted & set(c[1])]
        missing = wanted - {p for _, paths in found for p in paths}
        if missing:
            raise Stop('нет изменений в: ' + ', '.join(sorted(missing)))
    return found


def lint(paths):
    ext = tuple(project_part.values('Команды', 'Файлы для lint', ROOT))
    files = [p for p in paths if (not ext or p.endswith(ext)) and os.path.exists(p)]
    if not files:
        return 'нет файлов для lint'
    cmd = project_part.command('Команды', 'Lint файлов', files, ROOT)
    if cmd is None:
        return 'не задан (§ Команды «Lint файлов»)'
    res = run(cmd, check=False)
    if res.returncode:
        raise Stop('lint — ошибки, коммит не делаю:\n' + (res.stdout or res.stderr).strip())
    return f'чисто ({len(files)})'


def project_check(base):
    """Проверка проекта перед коммитом (§ Выпуск «Проверка перед коммитом»): исполняемый файл, `<файл> <база>`
    из корня рабочей копии; код 0 — строка вывода в пробный прогон, иначе стоп."""
    path = project_part.value('Выпуск', 'Проверка перед коммитом', ROOT)
    if not path:
        return None
    res = run([os.path.join(ROOT, path), base], check=False)
    out = (res.stdout or res.stderr).strip()
    if res.returncode:
        raise Stop(out or f'{path}: код выхода {res.returncode}')
    return out or None


def is_ancestor(a, b):
    return run(['git', 'merge-base', '--is-ancestor', a, b], check=False).returncode == 0


def mr(args, cwd):
    branch = git('branch', '--show-current')
    if not branch:
        raise Stop('ветки нет (detached HEAD)')
    if args.branch and args.branch != branch:
        raise Stop(f'ветка сменилась: {args.branch} → {branch}. Ничего не делаю')
    if args.yes and not args.branch:
        raise Stop('с --yes нужен --branch — из пробного запуска')
    if not re.search(rf'[@/]{re.escape(HOST)}(?::\d+)?[:/]{re.escape(PROJECT)}(?:\.git)?/?$',
                     git('remote', 'get-url', 'origin')):
        raise Stop(f'origin — не {HOST}:{PROJECT}')
    task = re.search(need('Выпуск', 'Номер задачи в ветке'), branch)
    if not task:
        raise Stop(f'в ветке {branch} нет номера задачи (§ Выпуск «Номер задачи в ветке») — спроси пользователя')

    found = changes(args.files, cwd)
    paths = [p for _, ps in found for p in ps]
    commit = bool(found) or args.amend
    message = args.message
    if commit and not message and not args.amend:
        raise Stop('есть изменения, нужен --message')
    issue_project = PROJECT
    if message:
        m = re.match(need('Выпуск', 'Сообщение коммита'), message)
        one_line = 'one-line' in MINE
        if not m or (one_line and '\n' in message):
            raise Stop('сообщение не по формату проекта (§ Выпуск «Сообщение коммита»; правило — § Ветки и коммиты '
                       '«Формат ветки и коммита»)' + ('; одна строка, без тела' if one_line else ''))
        if m.group('id') != task.group('id'):
            raise Stop(f'в сообщении #{m.group("id")}, в ветке — {task.group("id")}')
        issue_project = m.groupdict().get('project') or PROJECT
        if 'no-signature' in MINE:
            check_text(message, 'сообщение коммита')

    run(['git', 'fetch', '--quiet', 'origin'])
    mrs = api(f'{project_api(PROJECT)}/merge_requests?state=opened&source_branch={quote(branch, safe="")}')
    target = args.target
    if not target:
        if len(mrs) > 1:
            raise Stop('открытых MR из ветки несколько (' + ', '.join(f'!{x["iid"]} → {x["target_branch"]}'
                                                                     for x in mrs) + ') — задай --target')
        target = mrs[0]['target_branch'] if mrs else base_branch('HEAD')
    existing = next((x for x in mrs if x['target_branch'] == target), None)
    if not existing and not commit and is_ancestor('HEAD', f'origin/{target}'):
        raise Stop(f'ветка уже влита в {target}, нового нет — MR не нужен')
    checked = project_check(git('merge-base', 'HEAD', f'origin/{target}'))
    description = open(args.description_file).read() if args.description_file else args.description
    if not existing:
        if not description:
            raise Stop('MR новый — нужно --description или --description-file')
        if 'no-signature' in MINE:
            check_text(description, 'описание MR')
    title = args.title or (message or '').split('\n')[0] or git('log', '-1', '--format=%s')

    remote = git('rev-parse', '--verify', '-q', f'refs/remotes/origin/{branch}', check=False) or None
    after = 'HEAD~1' if args.amend else 'HEAD'
    if remote is None:
        push = 'новая ветка'
    elif not commit and remote == git('rev-parse', 'HEAD'):
        push = None
    elif is_ancestor(remote, after):
        push = 'обычный'
    else:
        push = 'force'

    review = project_part.value('Выпуск', 'Метка на ревью', ROOT)
    work = project_part.value('Выпуск', 'Метка в работе', ROOT)
    fields = project_part.values('Выпуск', 'Поля нового MR', ROOT)
    labels = None
    if not existing and issue_project == PROJECT and (review or work):
        labels = api(f'{project_api(PROJECT)}/issues/{task.group("id")}')['labels']

    print(f'Папка: {os.getcwd()}')
    print(f'Ветка: {branch} → {target}' + (' (база по base-branch.md)' if not args.target and not mrs else ''))
    print('Личные настройки (HARNESS_RELEASE): ' + (', '.join(sorted(MINE)) or 'нет'))
    if commit:
        print(f'Файлы ({len(found)}): ' + (', '.join(f'{code.strip()} {ps[0]}' for code, ps in found) or '—'))
        print('lint: ' + lint(paths))
        print(('Amend: ' if args.amend else 'Коммит: ') + (message or 'сообщение прежнее'))
    else:
        print('Коммит: изменений нет — пропускаю')
    if checked:
        print(checked)
    print({None: 'Пуш: не нужен', 'новая ветка': 'Пуш: новая ветка, -u origin', 'обычный': 'Пуш: обычный',
           'force': 'Пуш: нужен force — выполнишь сам'}[push])
    if existing:
        print(f'MR: уже есть !{existing["iid"]} {existing["web_url"]}')
    else:
        reviewer = f', ревьюер {args.reviewer}' if args.reviewer else ''
        print(f'MR: новый «{title}»' + (f', метка {review}' if review else '')
              + (', исполнитель — ты' if 'assignee-me' in MINE else '') + reviewer
              + ''.join(f', {MR_FIELDS.get(field, field)}' for field in fields))
        print('Описание MR:\n  ' + description.strip().replace('\n', '\n  '))
    if labels is not None:
        print(f'Задача #{task.group("id")}: метки {labels} → '
              + ', '.join(([f'+ {review}'] if review else []) + ([f'− {work}'] if work else [])))
    elif not existing:
        print(f'Задача {issue_project}#{task.group("id")}: метки не трогаю — '
              + ('другой проект' if issue_project != PROJECT else 'не заданы (§ Выпуск «Метка на ревью», «Метка в работе»)'))
    if not args.yes:
        print(f'\nПодтвердить: та же команда с --branch {branch} --yes')
        return

    if commit:
        if paths:
            run(['git', 'add', '-A', '--', *paths])
        cmd = ['git', 'commit', '--amend'] if args.amend else ['git', 'commit']
        cmd += ['-m', message] if message else ['--no-edit']
        run(cmd + ['--', *paths] if paths else cmd)
        print('✓ ' + git('log', '-1', '--format=%h %s'))
    if push == 'force':
        print(f'\nПуш с force — сам: ! git push --force-with-lease origin {branch}')
        if not existing:
            print('MR не создан: после пуша запусти команду снова')
        return
    if push:
        run(['git', 'push', '-u', 'origin', branch] if push == 'новая ветка' else ['git', 'push', 'origin', branch])
        print('✓ пуш')
    if existing:
        print(f'✓ MR !{existing["iid"]} {existing["web_url"]}')
        return
    body = {'source_branch': branch, 'target_branch': target, 'title': title, 'description': description,
            **{field: True for field in fields}}
    if review:
        body['labels'] = review
    if 'assignee-me' in MINE:
        body['assignee_id'] = api('user')['id']
    if args.reviewer:
        users = api(f'users?username={quote(args.reviewer)}')
        if not users:
            raise Stop(f'нет пользователя {args.reviewer}; ветка запушена, MR не создан')
        body['reviewer_ids'] = [users[0]['id']]
    created = api(f'{project_api(PROJECT)}/merge_requests', 'POST', body)
    print(f'✓ MR !{created["iid"]} {created["web_url"]}')
    if labels is not None:
        api(f'{project_api(PROJECT)}/issues/{task.group("id")}', 'PUT',
            {key: label for key, label in (('add_labels', review), ('remove_labels', work)) if label})
        print(f'✓ задача #{task.group("id")}: ' + (review or f'− {work}'))


# --- bot ------------------------------------------------------------------------------------------

def upload(project, path):
    token = run(['glab', 'config', 'get', 'token', '--host', HOST]).stdout.strip()
    res = run(['curl', '-sS', '--fail-with-body', '-H', '@-', '-F', f'file=@{path}',
               f'https://{HOST}/api/v4/{project_api(project)}/uploads'], input=f'Authorization: Bearer {token}\n')
    return json.loads(res.stdout)['url']


def bot(args, cwd):
    text = open(args.note_file).read()
    if 'no-signature' in MINE:
        check_text(text, 'ответ')
    project = args.project or PROJECT
    fail = need('Выпуск', 'Метка провала автопроверки') if args.close_fail else None
    base = os.path.dirname(os.path.abspath(args.note_file))
    images = [(caption, path, os.path.join(base, path)) for caption, path in LOCAL_IMAGE.findall(text)]
    missing = [path for _, path, full in images if not os.path.isfile(full)]
    if missing:
        raise Stop('нет картинок: ' + ', '.join(missing))
    issue_api = f'{project_api(project)}/issues/{args.issue}'
    issue = api(issue_api)
    close = bool(fail) and fail in issue['labels']

    print(f'Задача #{args.issue} «{issue["title"]}», метки {issue["labels"]}')
    print(f'Картинки ({len(images)}): ' + (', '.join(path for _, path, _ in images) or '—'))
    print('Ответ:\n  ' + text.strip().replace('\n', '\n  '))
    if args.close_fail:
        print(f'Метка «{fail}»: ' + ('снять' if close else 'её нет'))
    if not args.yes:
        print('\nПодтвердить: та же команда с --yes')
        return

    for caption, path, full in images:
        text = text.replace(f'![{caption}]({path})', f'![{caption}]({upload(project, full)})')
    note = api(f'{issue_api}/notes', 'POST', {'body': text})
    print(f'✓ ответ {issue["web_url"]}#note_{note["id"]}')
    if close:
        api(issue_api, 'PUT', {'remove_labels': fail})
        print(f'✓ метка «{fail}» снята')


def main():
    global HOST, PROJECT, ROOT, MINE
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('mr')
    p.add_argument('--message')
    desc = p.add_mutually_exclusive_group()
    desc.add_argument('--description')
    desc.add_argument('--description-file')
    p.add_argument('--amend', action='store_true')
    p.add_argument('--target')
    p.add_argument('--reviewer')
    p.add_argument('--title')
    p.add_argument('--files', nargs='+')
    p.add_argument('--branch')
    p.add_argument('--yes', action='store_true')
    b = sub.add_parser('bot')
    b.add_argument('issue', type=int)
    b.add_argument('--note-file', required=True)
    b.add_argument('--close-fail', action='store_true')
    b.add_argument('--project')
    b.add_argument('--yes', action='store_true')
    args = parser.parse_args()

    cwd = os.getcwd()
    try:
        if args.command == 'mr':
            os.chdir(git('rev-parse', '--show-toplevel'))
        ROOT = project_part.find_root()
        HOST, PROJECT = tracker()
        MINE = personal()
        (mr if args.command == 'mr' else bot)(args, cwd)
    except Stop as e:
        print(f'\nСтоп: {e}', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
