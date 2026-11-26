#!/usr/bin/env python3
"""Метрики работы с LLM за период: потери времени, переделка, контекст, дробление.

Значения проекта — проектная часть (`.claude/harness/project.md` от корня проекта `--project`): § Команды
«Признаки проверки», § Код «Исходники», § Выпуск «Номер задачи в ветке», § Отчёты «Прежние имена агентов»;
читает их `worklog_common.py` и `project_part.py` в этой же папке. Ключа нет — скрипт работает без него и пишет
в stderr, что пропустил.
"""
import argparse, csv, datetime as dt, fnmatch, glob, json, os, re, sys
from collections import Counter, defaultdict

import project_part
import worklog_common as wc

IDLE = 25
REVERT_RE = re.compile(r'(^|&&|;)\s*git (checkout \S+ --|restore|revert|reset --hard)', re.I)
is_code = None  # правка кода: § Код «Исходники» — задаёт main
VERIFY_RE = None  # § Команды «Признаки проверки» — задаёт main
WAIT_RE = re.compile(r"^(жду|ждём|подожду|ожидаю|waiting|still waiting|i'll wait)\b", re.I)
VERIFY_AGENTS = {'harness-ui-verify'}


def load(projdir, days):
    ev = []
    for path in glob.glob(os.path.join(projdir, '*.jsonl')):
        for line in open(path, errors='replace'):
            if '"timestamp"' not in line:
                continue
            try:
                d = json.loads(line)
            except Exception:
                continue
            ts = d.get('timestamp')
            if not ts:
                continue
            t = dt.datetime.fromisoformat(ts.replace('Z', '+00:00')).astimezone()
            if t.date() not in days or d.get('type') not in ('user', 'assistant'):
                continue
            d['_t'] = t
            ev.append(d)
    ev.sort(key=lambda d: d['_t'])
    last = {}
    for d in ev:
        s = d.get('sessionId')
        if d.get('gitBranch'):
            last[s] = d['gitBranch']
        else:
            d['gitBranch'] = last.get(s)
    return ev


def task_of(branch):
    i = wc.task_id(branch, SET['task'])
    return '#' + i if i else (branch or '—')


def fmt(td):
    m = int(td.total_seconds() // 60)
    return f'{m // 60}:{m % 60:02d}'


def commits_of(project, day):
    import subprocess
    try:
        who = subprocess.run(['git', 'config', 'user.name'], cwd=project, capture_output=True, text=True).stdout.strip()
        out = subprocess.run(['git', 'log', '--all', '--no-merges', '--author=' + (who or '.'),
                              f'--since={day} 00:00', f'--until={day} 23:59', '--pretty=%h'],
                             cwd=project, capture_output=True, text=True, timeout=15).stdout.strip()
        return len(out.splitlines()) if out else 0
    except Exception:
        return 0


def day_metrics(ev, commits=0):
    idle = dt.timedelta(minutes=IDLE)
    active = dt.timedelta()
    blocks = []          # (task, начало, конец) непрерывной работы по задаче
    switches = 0
    tokens_in = tokens_out = 0
    counted = set()      # message.id: записи одного сообщения несут один и тот же usage
    edits = Counter()    # файл -> число правок
    edit_times = []
    verify_times = []
    interrupts = 0
    waits = 0
    reverts = []
    bucket = defaultdict(Counter)
    skills = Counter()
    agents = Counter()

    for i, d in enumerate(ev):
        t, kind = d['_t'], d.get('type')
        msg = d.get('message') if isinstance(d.get('message'), dict) else {}
        u = msg.get('usage') or {}
        if u and msg.get('id') not in counted:
            counted.add(msg.get('id'))
            tokens_in += u.get('input_tokens', 0) + u.get('cache_read_input_tokens', 0) + u.get('cache_creation_input_tokens', 0)
            tokens_out += u.get('output_tokens', 0)

        content = msg.get('content')
        blocks_c = content if isinstance(content, list) else ([{'type': 'text', 'text': content}] if content else [])
        for b in blocks_c:
            if not isinstance(b, dict):
                continue
            txt = (b.get('text') or '').strip()
            if kind == 'user' and 'interrupted by user' in txt:
                interrupts += 1
            if kind == 'assistant' and WAIT_RE.match(txt) and len(txt) < 120:
                waits += 1
            if b.get('type') != 'tool_use':
                continue
            n, inp = b.get('name', ''), b.get('input') or {}
            if n in ('Edit', 'Write', 'NotebookEdit'):
                f = inp.get('file_path', '')
                if f:
                    edits[f] += 1
                    if is_code(f):
                        edit_times.append(t)
            elif n == 'Agent':
                a = wc.agent_name(str(inp.get('subagent_type')), SET['old'])
                agents[a] += 1
                if a in VERIFY_AGENTS:
                    verify_times.append(t)
            elif n == 'Skill':
                sk = inp.get('skill')
                skills[f"{task_of(d.get('gitBranch'))} {sk}"] += 1
            elif n.startswith('mcp__playwright'):
                verify_times.append(t)
            elif n == 'Bash':
                cmd = inp.get('command', '')
                head = cmd.split('<<')[0]
                if REVERT_RE.search(head):
                    reverts.append((t, head.strip()[:90]))
                if VERIFY_RE.search(head):
                    verify_times.append(t)

        if i + 1 < len(ev):
            gap = ev[i + 1]['_t'] - t
            if gap <= idle:
                active += gap
        bucket[t.replace(minute=t.minute // 5 * 5, second=0, microsecond=0)][d.get('sessionId')] += 1

    blocks, switches = [], 0
    for slot in sorted(bucket):
        owner = bucket[slot].most_common(1)[0][0]
        end = slot + dt.timedelta(minutes=5)
        if blocks and blocks[-1][0] == owner and slot - blocks[-1][2] <= idle:
            blocks[-1][2] = end
        else:
            if blocks:
                switches += 1
            blocks.append([owner, slot, end])

    span = lambda b: b[2] - b[1]
    longest = max((span(b) for b in blocks), default=dt.timedelta())
    avg_block = sum((span(b) for b in blocks), dt.timedelta()) / len(blocks) if blocks else dt.timedelta()
    runs, cur = [], 0
    for t_ in sorted(edit_times + [(v, 'v') for v in verify_times], key=lambda x: x[0] if isinstance(x, tuple) else x):
        if isinstance(t_, tuple):
            runs.append(cur)
            cur = 0
        else:
            cur += 1
    runs.append(cur)
    runs = [r for r in runs if r]
    blind_max = max(runs, default=0)
    blind_med = sorted(runs)[len(runs) // 2] if runs else 0
    hot = [f'{os.path.basename(f)}×{c}' for f, c in edits.most_common(3) if c >= 5]
    repeat = [k for k, c in skills.items() if c > 1]

    return {
        'время в сессиях': fmt(active),
        'переключений между сессиями': switches,
        'средний блок в одной сессии': fmt(avg_block),
        'самый длинный блок': fmt(longest),
        'правок кода без проверки: макс': blind_max,
        'правок кода без проверки: медиана': blind_med,
        'коммитов': commits,
        'прерываний': interrupts,
        'ожидание агентов (реплик)': waits,
        'откатов': len(reverts),
        'токенов вход': f'{tokens_in / 1e6:.1f}M',
        'токенов выход': f'{tokens_out / 1e3:.0f}k',
        'правок файлов': sum(edits.values()),
        'токенов на правку': f'{tokens_in / sum(edits.values()) / 1e6:.1f}M' if edits else '—',
        '_горячие файлы': hot,
        '_повторные скиллы': repeat,
        '_откаты': reverts[:5],
        '_агенты': agents.most_common(5),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--from', dest='frm')
    ap.add_argument('--to')
    ap.add_argument('--days', type=int, default=7, help='последние N дней, если не задан период')
    ap.add_argument('--project', default=os.getcwd())
    ap.add_argument('--csv', nargs='?', const='', metavar='ФАЙЛ',
                    help='дописать строки в ФАЙЛ; без ФАЙЛ — в .claude/reports/metrics.csv проекта')
    a = ap.parse_args()
    global SET, VERIFY_RE, is_code
    SET = wc.settings(a.project)
    VERIFY_RE = re.compile(SET['verify'], re.I)
    src = project_part.values('Код', 'Исходники', SET['root'])
    base = os.path.abspath(a.project) + os.sep
    if src:
        is_code = lambda f: any(fnmatch.fnmatch(f, '*/' + p.strip('/') + '/*') for p in src)
    else:
        wc.skipped('Код', 'Исходники', 'правкой кода считается любая правка в папке проекта, кроме .claude/')
        is_code = lambda f: f.startswith(base) and not f.startswith(base + '.claude' + os.sep)

    today = dt.date.today()
    if a.frm:
        start = dt.date.fromisoformat(a.frm)
        end = dt.date.fromisoformat(a.to) if a.to else today
    else:
        end = today
        start = end - dt.timedelta(days=a.days - 1)
    days = [start + dt.timedelta(days=i) for i in range((end - start).days + 1)]

    projdir = wc.projdir(a.project)
    if not os.path.isdir(projdir):
        sys.exit(f'нет транскриптов: {projdir}')
    ev = load(projdir, set(days))
    if not ev:
        sys.exit(f'за {start}…{end} записей нет')

    by_day = defaultdict(list)
    for d in ev:
        by_day[d['_t'].date()].append(d)

    rows = {}
    for day in days:
        if by_day.get(day):
            rows[day] = day_metrics(by_day[day], commits_of(a.project, day))

    keys = [k for k in next(iter(rows.values())) if not k.startswith('_')]
    print(f'# Метрики работы с LLM: {start} … {end}\n')
    print('| Метрика | ' + ' | '.join(f'{d:%d.%m}' for d in rows) + ' |')
    print('|---' * (len(rows) + 1) + '|')
    for k in keys:
        print(f'| {k} | ' + ' | '.join(str(rows[d][k]) for d in rows) + ' |')

    print('\n## Куда смотреть\n')
    for d, m in rows.items():
        notes = []
        if m['_горячие файлы']:
            notes.append('файлы под многократной правкой: ' + ', '.join(m['_горячие файлы']))
        if m['_повторные скиллы']:
            notes.append('скилл запускался повторно: ' + ', '.join(m['_повторные скиллы']))
        if m['_откаты']:
            notes.append('откаты: ' + '; '.join(f'{t:%H:%M} {c}' for t, c in m['_откаты']))
        if m['_агенты']:
            notes.append('агенты: ' + ', '.join(f'{a}×{c}' for a, c in m['_агенты']))
        if notes:
            print(f'**{d:%d.%m}** — ' + '; '.join(notes) + '\n')

    if a.csv is not None:
        path = a.csv or os.path.join(a.project, '.claude/reports/metrics.csv')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        new = not os.path.exists(path)
        with open(path, 'a', newline='') as fh:
            w = csv.writer(fh)
            if new:
                w.writerow(['дата'] + keys)
            for d, m in rows.items():
                w.writerow([d.isoformat()] + [m[k] for k in keys])
        print(f'\nДописано в {path}')


main()
