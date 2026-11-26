#!/usr/bin/env python3
"""Метрики результата из GitLab по своим влитым MR: замечания ревьюера, доработки, время, автопроверка.

  gitlab-metrics.py [--since 2026-05-01] [--by month|week] [--author <логин>]

Строка — месяц (неделя) мёржа MR:
- MR — влитые MR автора; второй MR той же ветки (в другую базу) не считается;
- замеч. — треды ревьюеров (не автор, не бот), которые можно resolve: среднее / медиана на MR;
- с замеч. — доля MR хотя бы с одним;
- доработок — пушей (версий MR) после первого замечания, медиана по MR с замечаниями;
- до замеч., MR→мёрж — медианы в часах от создания MR;
- задача→мёрж — медиана в днях от первой «Метки в работе» задачи (§ Выпуск) до мёржа её первого MR, нет ключа — «—»;
- QA fail — задачи с «Меткой провала автопроверки» из задач, которые проверяла автопроверка (есть метка с «Приставкой
  меток автопроверки»); нет любого из двух ключей — «—».
Влитые MR кешируются в ~/.cache/harness-gitlab-metrics/<хост>/<проект>; задачи — каждый раз заново: автопроверка ставит
метки после мёржа.
Значения проекта — проектная часть (`.claude/harness/project.md`): § Трекер «Хост и проект» (обязателен), «Боты»,
§ Выпуск «Метка в работе», «Метка провала автопроверки», «Приставка меток автопроверки»; читает их `project_part.py`
в этой же папке. Запускать из папки проекта.
"""
import argparse
import datetime as dt
import json
import os
import re
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import project_part

HOST = PROJECT = None  # § Трекер «Хост и проект» — задаёт main
CACHE = None
BOT, BOTS = re.compile('bot', re.I), set()  # BOTS — § Трекер «Боты»
FAIL = QA = WORK = None  # § Выпуск: «Метка провала автопроверки», «Приставка меток автопроверки», «Метка в работе»
TASK = re.compile(r'(?<![\w/])#(\d+)')


def get(path):
    res = subprocess.run(['glab', 'api', '--hostname', HOST, path], capture_output=True, text=True)
    if res.returncode:
        raise LookupError(f'{path}: {(res.stderr or res.stdout).strip()}')
    return json.loads(res.stdout)


def pages(path):
    sep = '&' if '?' in path else '?'
    items, page = [], 1
    while True:
        chunk = get(f'{path}{sep}per_page=100&page={page}')
        items += chunk
        if len(chunk) < 100:
            return items
        page += 1


def when(text):
    return dt.datetime.fromisoformat(text.replace('Z', '+00:00'))


def hours(a, b):
    return (when(b) - when(a)).total_seconds() / 3600


def mr_data(mr):
    path = os.path.join(CACHE, f'{mr["iid"]}.json')
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    discussions = pages(f'{PROJECT}/merge_requests/{mr["iid"]}/discussions')
    versions = pages(f'{PROJECT}/merge_requests/{mr["iid"]}/versions')
    data = {
        'remarks': [{'at': n['created_at'], 'by': n['author']['username']}
                    for n in (d['notes'][0] for d in discussions)
                    if not n['system'] and n.get('resolvable') and n['author']['username'] != mr['author']['username']],
        'pushes': [v['created_at'] for v in versions],
    }
    with open(path, 'w') as f:
        json.dump(data, f)
    return data


def issue_data(iid):
    try:
        events = pages(f'{PROJECT}/issues/{iid}/resource_label_events')
    except LookupError:
        return None
    added = [(e['created_at'], e['label']['name']) for e in events if e['action'] == 'add' and e.get('label')]
    return {
        'start': min((at for at, name in added if name == WORK), default=None),
        'qa': min((at for at, name in added if name.startswith(QA)), default=None) if QA and FAIL else None,
        'fail': any(name == FAIL for _, name in added),
    }


def period(text, by):
    if by == 'month':
        return text[:7]
    year, week, _ = when(text).isocalendar()
    return f'{year}-W{week:02d}'


def med(values, digits=0):
    return f'{statistics.median(values):.{digits}f}' if values else '—'


def row(name, mrs, issues):
    remarks = [len(m['remarks']) for m in mrs]
    with_remarks = [m for m in mrs if m['remarks']]
    rework = [sum(p > m['remarks'][0]['at'] for p in m['pushes']) for m in with_remarks]
    first = [hours(m['created_at'], m['remarks'][0]['at']) for m in with_remarks]
    merge = [hours(m['created_at'], m['merged_at']) for m in mrs]
    task = [hours(i['start'], i['merged_at']) / 24 for i in issues if i['start'] and i['start'] < i['merged_at']]
    qa = [i for i in issues if i['qa']]
    fail = f'{sum(i["fail"] for i in qa)}/{len(qa)}' if qa else '—'
    mean = f'{statistics.mean(remarks):.1f}' if remarks else '—'
    share = f'{len(with_remarks) * 100 // len(mrs)}%' if mrs else '—'
    return [name, str(len(mrs)), f'{mean} / {med(remarks)}', share, med(rework), med(first), med(merge), med(task, 1), fail]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--since', default=(dt.date.today() - dt.timedelta(days=183)).isoformat())
    parser.add_argument('--by', choices=('month', 'week'), default='month')
    parser.add_argument('--author')
    args = parser.parse_args()
    global HOST, PROJECT, CACHE, BOTS, FAIL, QA, WORK
    root = project_part.find_root()
    found = project_part.values('Трекер', 'Хост и проект', root)
    if len(found) < 2:
        print(project_part.missing('Трекер', 'Хост и проект'), file=sys.stderr)
        sys.exit(1)
    HOST, project = found[:2]
    PROJECT = 'projects/' + quote(project, safe='')
    CACHE = os.path.expanduser(os.path.join('~/.cache/harness-gitlab-metrics', HOST, quote(project, safe='')))
    BOTS = set(project_part.values('Трекер', 'Боты', root))
    if not BOTS:
        print(project_part.missing('Трекер', 'Боты') + ' — не ревьюеры только логины с bot', file=sys.stderr)
    WORK = project_part.value('Выпуск', 'Метка в работе', root)
    if not WORK:
        print(project_part.missing('Выпуск', 'Метка в работе') + ' — колонка «задача→мёрж» пуста', file=sys.stderr)
    FAIL = project_part.value('Выпуск', 'Метка провала автопроверки', root)
    QA = project_part.value('Выпуск', 'Приставка меток автопроверки', root)
    for key, found_value in (('Метка провала автопроверки', FAIL), ('Приставка меток автопроверки', QA)):
        if not found_value:
            print(project_part.missing('Выпуск', key) + ' — колонка «QA fail» пуста', file=sys.stderr)
    os.makedirs(CACHE, exist_ok=True)
    author = args.author or get('user')['username']
    created_after = (dt.date.fromisoformat(args.since) - dt.timedelta(days=60)).isoformat()

    listed = pages(f'{PROJECT}/merge_requests?state=merged&author_username={author}'
                   f'&created_after={created_after}T00:00:00Z')
    first_of_branch, repeats = {}, 0
    for mr in sorted(listed, key=lambda m: m['created_at']):
        if mr['merged_at'] and mr['merged_at'][:10] >= args.since:
            repeats += mr['source_branch'] in first_of_branch
            first_of_branch.setdefault(mr['source_branch'], mr)
    mrs = sorted(first_of_branch.values(), key=lambda m: m['merged_at'])
    print(f'Влитых MR {author} с {args.since}: {len(mrs)}, ещё {repeats} — вторые MR той же ветки, '
          f'не считаются; загрузка…', file=sys.stderr)

    with ThreadPoolExecutor(8) as pool:
        for mr, data in zip(mrs, pool.map(mr_data, mrs)):
            mr['remarks'] = [r for r in data['remarks'] if not (BOT.search(r['by']) or r['by'] in BOTS)]
            mr['pushes'] = data['pushes']
        task_of = {}
        for mr in mrs:
            m = TASK.search(mr['title'])
            if m:
                task_of.setdefault(m.group(1), mr)
        issues = dict(zip(task_of, pool.map(issue_data, task_of)))

    rows = defaultdict(lambda: ([], []))
    for mr in mrs:
        rows[period(mr['merged_at'], args.by)][0].append(mr)
    for iid, mr in task_of.items():
        if issues[iid]:
            rows[period(mr['merged_at'], args.by)][1].append({**issues[iid], 'merged_at': mr['merged_at']})
    all_issues = [i for _, issues_ in rows.values() for i in issues_]

    header = ['период', 'MR', 'замеч. ср/мед', 'с замеч.', 'доработок', 'до замеч., ч', 'MR→мёрж, ч',
              'задача→мёрж, дн', 'QA fail']
    table = [header] + [row(name, *rows[name]) for name in sorted(rows)] + [row('всего', mrs, all_issues)]
    widths = [max(len(r[i]) for r in table) for i in range(len(header))]
    for r in table:
        print('  '.join(c.ljust(w) if i == 0 else c.rjust(w) for i, (c, w) in enumerate(zip(r, widths))))

    authors = Counter(r['by'] for m in mrs for r in m['remarks'])
    print('\nЗамечания по ревьюерам: ' + ', '.join(f'{a} {n}' for a, n in authors.most_common()))
    qa_start = min((i['qa'] for i in all_issues if i['qa']), default=None)
    print((f'Автопроверка — с {qa_start[:10]}' + (f'; задач без метки {WORK}: '
          f'{sum(1 for i in all_issues if not i["start"])} из {len(all_issues)}' if WORK else ''))
          if qa_start else 'Автопроверки в периоде нет')


if __name__ == '__main__':
    main()
