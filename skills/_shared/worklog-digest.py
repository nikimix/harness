#!/usr/bin/env python3
"""Содержание промежутков дня: реплики, файлы, агенты, git — по диапазонам ЧЧ:ММ-ЧЧ:ММ."""
import argparse, datetime as dt, glob, json, os, re, sys
from collections import Counter

import worklog_common as wc

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('ranges', nargs='+', help='диапазоны вида 13:20-13:46')
    ap.add_argument('--date', default=dt.date.today().isoformat())
    ap.add_argument('--project', default=os.getcwd())
    ap.add_argument('--chars', type=int, default=260, help='обрезка реплики')
    a = ap.parse_args()
    projdir = wc.projdir(a.project)
    if not os.path.isdir(projdir):
        sys.exit(f'нет транскриптов: {projdir}')
    ev = []
    for p in glob.glob(os.path.join(projdir, '*.jsonl')):
        for line in open(p, errors='replace'):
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
            if t.date().isoformat() != a.date:
                continue
            ev.append((t, d))
    ev.sort(key=lambda x: x[0])
    flat = lambda s: re.sub(r'\s+', ' ', s).strip()
    for rng in a.ranges:
        lo, hi = [dt.time(*map(int, x.split(':'))) for x in rng.split('-')]
        print(f'\n===== {rng} =====')
        users, asst, files, cmds = [], [], Counter(), []
        for t, d in ev:
            if not lo <= t.time() <= hi:
                continue
            c = d.get('message', {}).get('content')
            if d.get('type') == 'user':
                txt = c if isinstance(c, str) else ' '.join(
                    x.get('text', '') for x in c if isinstance(x, dict) and x.get('type') == 'text')
                txt = txt.strip()
                if txt.startswith('Base directory'):
                    m = re.search(r'skills/([a-z0-9-]+)', txt)
                    users.append(f'{t:%H:%M} SKILL: ' + (m.group(1) if m else '?'))
                elif txt and not txt.startswith('<') and not d.get('isMeta'):
                    users.append(f'{t:%H:%M} U: ' + flat(txt)[:a.chars])
            elif d.get('type') == 'assistant' and isinstance(c, list):
                for x in c:
                    if not isinstance(x, dict):
                        continue
                    if x.get('type') == 'text' and x.get('text', '').strip():
                        asst.append(f'{t:%H:%M} A: ' + flat(x['text'])[:a.chars])
                    elif x.get('type') == 'tool_use':
                        n, i = x.get('name', ''), x.get('input') or {}
                        if n in ('Edit', 'Write', 'NotebookEdit'):
                            files[os.path.basename(i.get('file_path', ''))] += 1
                        elif n == 'Agent':
                            files['[agent:' + str(i.get('subagent_type')) + ']'] += 1
                        elif n == 'Bash':
                            cm = i.get('command', '')
                            if re.search(r'git (commit|push|rebase|reset|checkout)|glab |release\.py ', cm):
                                cmds.append(flat(cm)[:110])
                        elif n.startswith('mcp__playwright'):
                            files['[browser]'] += 1
                        elif n.startswith('mcp__plugin_figma'):
                            files['[figma]'] += 1
        for x in users[:16]:
            print(x)
        for x in asst[-8:]:
            print(x)
        if files:
            print('FILES:', dict(files.most_common(12)))
        for x in cmds[:6]:
            print('GIT:', x)

main()
