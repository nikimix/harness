#!/usr/bin/env python3
"""Отчёт по времени работы с Claude Code: этапы, задачи, таймлайн.

Значения проекта — проектная часть (`.claude/harness/project.md` от корня проекта `--project`): § Выпуск
«Номер задачи в ветке», § Команды «Признаки проверки», § Отчёты «Прежние имена агентов»; читает их
`worklog_common.py` в этой же папке. Ключа нет — скрипт работает без него и пишет в stderr, что пропустил.
Этапы скиллов и агентов — словари ниже.
"""
import argparse, datetime as dt, glob, json, os, re, subprocess, sys
from collections import defaultdict

import worklog_common as wc

RECON, DESIGN, IMPL, VERIFY, REVIEW, REQ, GIT, TALK, OTHER = (
    'разведка', 'проектирование', 'реализация', 'верификация', 'ревью',
    'требования', 'git', 'обсуждение', 'прочее')
STRONG = {IMPL, VERIFY, REVIEW, GIT}

SKILL_STAGE = {
    'create-prd': REQ, 'gitlab-task': REQ,
    'design-feature': DESIGN, 'design-change': DESIGN, 'decide-approach': DESIGN,
    'create-plan': DESIGN, 'explore-design': DESIGN,
    'bugfix': RECON,
    'code-review': REVIEW, 'architecture-review': REVIEW, 'security-review': REVIEW,
    'simplify': REVIEW, 'mr-review': REVIEW, 'mr-feedback': REVIEW, 'run-phase': IMPL,
    'next': TALK, 'report': OTHER, 'work-review': OTHER,
}
AGENT_STAGE = {
    'harness-explorer': RECON, 'Explore': RECON,
    'harness-design-spec': DESIGN, 'Plan': DESIGN,
    'harness-strategy-reviewer': DESIGN,
    'harness-impl': IMPL, 'harness-ui': IMPL,
    'harness-ui-verify': VERIFY,
    'harness-conventions': REVIEW, 'harness-reviewer': REVIEW,
}
TOOL_STAGE = {
    'Read': RECON, 'Grep': RECON, 'Glob': RECON, 'ToolSearch': RECON,
    'ListAgents': RECON, 'WebSearch': RECON, 'WebFetch': RECON,
    'Edit': IMPL, 'Write': IMPL, 'NotebookEdit': IMPL,
    'AskUserQuestion': TALK,
}
BASH_RULES = [
    (r'\b(git commit|git push|git rebase|git merge|git cherry-pick|git checkout -b|glab mr (create|update)|release\.py (mr|bot))', GIT),
    (None, VERIFY),  # § Команды «Признаки проверки» — задаёт main
    (r'(sed -i|>\s*\S+\.(vue|ts|js|json|scss|md)|tee\s+\S|mkdir |^\s*mv |^\s*cp |^\s*rm )', IMPL),
    (r'\b(cat|head|tail|grep|rg|find|ls|wc|git (log|diff|status|show|reflog|blame)|glab (issue|mr) (list|view))\b', RECON),
]

def stage_for_tool(name, inp):
    if name == 'Agent':
        return AGENT_STAGE.get(wc.agent_name((inp or {}).get('subagent_type', ''), SET['old']), RECON)
    if name == 'Skill':
        return SKILL_STAGE.get(wc.bare((inp or {}).get('skill', '')).removesuffix('-nikimix'), OTHER)
    if name == 'Bash':
        cmd = (inp or {}).get('command', '')
        for pat, st in BASH_RULES:
            if re.search(pat, cmd, re.I | re.M):
                return st
        return OTHER
    if name.startswith('mcp__playwright'):
        return VERIFY
    if name.startswith('mcp__plugin_figma'):
        return DESIGN
    if name.startswith('mcp__code-review-graph') or re.match(r'mcp__webstorm__(read|search|get)', name):
        return RECON
    return TOOL_STAGE.get(name, OTHER)

PRIORITY = [IMPL, VERIFY, REVIEW, GIT, DESIGN, REQ, RECON, TALK, OTHER]

def pick(stages):
    for s in PRIORITY:
        if s in stages:
            return s
    return None

def load_events(projdir, day):
    start = dt.datetime.combine(day, dt.time.min).astimezone()
    events = []
    for path in glob.glob(os.path.join(projdir, '*.jsonl')):
        if dt.datetime.fromtimestamp(os.path.getmtime(path)).astimezone() < start:
            continue
        for line in open(path, errors='replace'):
            if '"timestamp"' not in line:
                continue
            try:
                d = json.loads(line)
            except Exception:
                continue
            ts = d.get('timestamp')
            if not ts or d.get('type') not in ('user', 'assistant'):
                continue
            t = dt.datetime.fromisoformat(ts.replace('Z', '+00:00')).astimezone()
            if t.date() != day:
                continue
            content = d.get('message', {}).get('content', [])
            blocks = content if isinstance(content, list) else [{'type': 'text', 'text': content}]
            stages, cmd, skill, human = set(), None, None, False
            for b in blocks:
                if not isinstance(b, dict):
                    continue
                if b.get('type') == 'tool_use':
                    stages.add(stage_for_tool(b.get('name', ''), b.get('input')))
                    if b.get('name') == 'Skill':
                        skill = (b.get('input') or {}).get('skill')
                txt = b.get('text') or ''
                m = re.search(r'<command-(?:name|message)>/?([a-z0-9:-]+)', txt)
                if m:
                    cmd = m.group(1)
                # ответы инструментов, уведомления агентов и тело скилла (isMeta) — не реплика человека
                if (d.get('type') == 'user' and not d.get('isMeta') and b.get('type') == 'text'
                        and not re.match(r'\s*<(task-notification|system-reminder|local-command)', txt)):
                    human = True
            events.append({'t': t, 'session': d.get('sessionId'), 'branch': d.get('gitBranch'),
                           'cwd': d.get('cwd'), 'stage': pick(stages), 'cmd': cmd,
                           'skill': skill, 'human': human, 'role': d.get('type')})
    events.sort(key=lambda e: e['t'])
    last, first_seen = {}, {}
    for e in events:
        s = e['session']
        if e['branch']:
            last[s] = e['branch']
            first_seen.setdefault(s, e['branch'])
        else:
            e['branch'] = last.get(s)
    for e in events:
        if not e['branch']:
            e['branch'] = first_seen.get(e['session'])
    return events

def build(events, idle_min):
    idle = dt.timedelta(minutes=idle_min)
    sticky, prev = {}, {}
    spans, pauses = [], dt.timedelta()
    for i, e in enumerate(events):
        s = e['session']
        skill = wc.bare(e['cmd'] or e['skill'] or '').removesuffix('-nikimix')
        if skill in SKILL_STAGE:
            sticky[s] = SKILL_STAGE[skill]
        st = e['stage']
        if st not in STRONG:
            if e['human'] or st:
                st = sticky.get(s) or st or TALK
            else:
                st = prev.get(s) or sticky.get(s) or TALK
        prev[s] = st
        e['final'] = st
        if i + 1 < len(events):
            gap = events[i + 1]['t'] - e['t']
            if gap <= idle:
                spans.append((e['t'], events[i + 1]['t'], st, e['branch']))
            else:
                pauses += gap
    return spans, pauses

def fmt(td):
    m = int(td.total_seconds() // 60)
    return f'{m // 60}:{m % 60:02d}'

def merge(spans, gap_min, min_min):
    blocks = [list(x) for x in spans]
    for _ in range(5):
        out = []
        for s, en, st, br in blocks:
            if out and out[-1][2] == st and out[-1][3] == br and (s - out[-1][1]).total_seconds() <= gap_min * 60:
                out[-1][1] = max(out[-1][1], en)
            else:
                out.append([s, en, st, br])
        kept = [b for b in out if (b[1] - b[0]).total_seconds() >= min_min * 60]
        if kept == blocks:
            break
        blocks = kept
    return blocks

def issue_of(br):
    return wc.task_id(br, SET['task'])

def label_of(br):
    i = issue_of(br)
    return f'#{i} `{br}`' if i else f'`{br}`'

def git_facts(cwd, day):
    if not cwd or not os.path.isdir(cwd):
        return ''
    def run(args):
        try:
            return subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=15).stdout.strip()
        except Exception:
            return ''
    log = run(['git', 'log', '--all', '--no-merges', f'--since={day} 00:00', f'--until={day} 23:59',
               '--pretty=%h %s', '--author=' + (run(['git', 'config', 'user.name']) or '.')])
    dirty = run(['git', 'status', '--porcelain'])
    out = []
    if log:
        out.append('**Коммиты:**\n' + '\n'.join('- `' + l + '`' for l in log.splitlines()))
    if dirty:
        out.append(f'**Незакоммичено:** {len(dirty.splitlines())} файлов')
    return '\n\n'.join(out)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', default=dt.date.today().isoformat())
    ap.add_argument('--project', default=os.getcwd())
    ap.add_argument('--idle', type=int, default=25, help='пауза больше N минут не считается работой')
    ap.add_argument('--gap', type=int, default=3, help='склеивать соседние промежутки одного этапа с разрывом до N минут')
    ap.add_argument('--min-block', type=int, default=1, help='промежутки короче N минут не показывать')
    a = ap.parse_args()
    day = dt.date.fromisoformat(a.date)
    global SET
    SET = wc.settings(a.project)
    BASH_RULES[1] = (SET['verify'], VERIFY)
    projdir = wc.projdir(a.project)
    if not os.path.isdir(projdir):
        sys.exit(f'нет транскриптов: {projdir}')
    events = load_events(projdir, day)
    if not events:
        sys.exit(f'за {day} записей нет')
    spans, pauses = build(events, a.idle)
    blocks = merge(spans, a.gap, a.min_block)
    if not blocks:
        sys.exit(f'за {day} нет промежутков длиннее {a.min_block} мин')
    by_task = defaultdict(lambda: defaultdict(list))
    total = dt.timedelta()
    for s, en, st, br in blocks:
        by_task[br or '—'][st].append((s, en))
        total += en - s
    print(f'# Отчёт за {day}\n')
    print(f'Окно: {events[0]["t"]:%H:%M}–{events[-1]["t"]:%H:%M} · '
          f'активно с LLM: **{fmt(total)}** · '
          f'сессий: {len({e["session"] for e in events})}\n')
    print('## Время по задачам и этапам\n')
    print('| Задача | Этап | Время | Промежутки |')
    print('|---|---|---:|---|')
    def dur(iv):
        return sum((e - s for s, e in iv), dt.timedelta())
    for br, stages in sorted(by_task.items(), key=lambda kv: -dur([i for v in kv[1].values() for i in v]).total_seconds()):
        sub = dur([i for v in stages.values() for i in v])
        first = min(s for v in stages.values() for s, _ in v)
        last = max(e for v in stages.values() for _, e in v)
        print(f'| **{label_of(br)}** | *всего* | **{fmt(sub)}** | {first:%H:%M}–{last:%H:%M} |')
        for st, iv in sorted(stages.items(), key=lambda kv: -dur(kv[1]).total_seconds()):
            ranges = ', '.join(f'{s:%H:%M}–{e:%H:%M}' for s, e in iv)
            print(f'| | {st} | {fmt(dur(iv))} | {ranges} |')
    print('\n## Таймлайн\n')
    for s, en, st, br in blocks:
        i = issue_of(br)
        print(f'- `{s:%H:%M}–{en:%H:%M}` ({fmt(en - s)}) — {st}' + (f' · #{i}' if i else ''))
    g = git_facts(events[-1]['cwd'], day)
    if g:
        print('\n## Артефакты\n\n' + g)
    print(f'\n---\n\nСчитается только время в сессиях Claude Code; работа в IDE, браузере и созвоны сюда не попадают. '
          f'Промежутки короче {a.min_block} мин отброшены.')

main()
