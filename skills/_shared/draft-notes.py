#!/usr/bin/env python3
"""Черновики замечаний к MR в GitLab одним запуском, с привязкой к строке без второго POST.

  python3 draft-notes.py --project <группа/проект> [--host <хост>] <iid> <notes.json> [--dry-run]

--host — по умолчанию GITLAB_HOST из окружения.

notes.json — список:
  {"path": "src/x.vue", "line": 42, "note": "…"}              — к строке head MR (добавленной или контекстной)
  {"reply_to": "<discussion_id>", "note": "…"}                — ответ в тред
  {"note": "…"}                                                — общий черновик
"""
import argparse, hashlib, json, os, re, subprocess, sys
from urllib.parse import quote

HOST = PROJECT = None  # из аргументов --host и --project


def api(path, method='GET', body=None):
    cmd = ['glab', 'api', '--hostname', HOST, path]
    if method != 'GET':
        cmd += ['-X', method]
    if body is not None:
        cmd += ['-H', 'Content-Type: application/json', '--input', '-']
    res = subprocess.run(cmd, input=None if body is None else json.dumps(body), capture_output=True, text=True)
    if res.returncode:
        raise RuntimeError((res.stderr or res.stdout).strip())
    return json.loads(res.stdout) if res.stdout.strip() else None


def mr_diffs(iid):
    files, page = [], 1
    while True:
        chunk = api(f'{PROJECT}/merge_requests/{iid}/diffs?per_page=100&page={page}')
        files += chunk
        if len(chunk) < 100:
            return files
        page += 1


def find_line(diff, line):
    """(old для line_code, old_line позиции) строки head или None, если её нет в диффе."""
    old = new = 0
    for raw in diff.split('\n'):
        if raw.startswith('@@'):
            m = re.match(r'@@ -(\d+)(?:,\d+)? \+(\d+)', raw)
            old, new = int(m.group(1)), int(m.group(2))
        elif not raw or raw.startswith('\\'):
            continue
        elif raw[0] == '-':
            old += 1
        elif raw[0] == '+':
            # у добавленной строки в line_code — счётчик старых строк в этой точке хунка (у нового файла 0)
            if new == line:
                return old, None
            new += 1
        else:
            if new == line:
                return old, old
            old += 1
            new += 1
    return None


def build(item, refs, files):
    body = {'note': item['note']}
    if 'reply_to' in item:
        body['in_reply_to_discussion_id'] = item['reply_to']
        return body
    if 'path' not in item:
        return body
    f = next((x for x in files if x['new_path'] == item['path']), None)
    if f is None:
        raise ValueError('файла нет в диффе MR')
    if not f['diff']:
        raise ValueError('GitLab не отдал дифф файла (too_large / collapsed)')
    found = find_line(f['diff'], item['line'])
    if found is None:
        raise ValueError(f"строки нет в диффе MR — привязать к ближайшей изменённой, код ссылкой "
                         f"-/blob/{refs['head_sha']}/{item['path']}#L{item['line']}")
    code_old, pos_old = found
    point = {'line_code': f"{hashlib.sha1(f['new_path'].encode()).hexdigest()}_{code_old}_{item['line']}",
             'type': 'new', 'old_line': pos_old, 'new_line': item['line']}
    body['position'] = {'position_type': 'text', **refs, 'old_path': f['old_path'], 'new_path': f['new_path'],
                        'new_line': item['line'], 'line_range': {'start': point, 'end': point}}
    if pos_old is not None:
        body['position']['old_line'] = pos_old
    return body


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('iid', type=int)
    ap.add_argument('notes')
    ap.add_argument('--dry-run', action='store_true', help='только показать тела запросов')
    ap.add_argument('--project', required=True, help='группа/проект в GitLab, например acme/web')
    ap.add_argument('--host', help='хост GitLab; по умолчанию GITLAB_HOST')
    a = ap.parse_args()
    global HOST, PROJECT
    HOST = a.host or os.environ.get('GITLAB_HOST')
    if not HOST:
        ap.error('нет хоста GitLab: --host или GITLAB_HOST (проектная часть, § Трекер «Хост и проект»)')
    PROJECT = 'projects/' + quote(a.project, safe='')
    items = json.load(open(a.notes))
    refs = api(f'{PROJECT}/merge_requests/{a.iid}')['diff_refs']
    files = mr_diffs(a.iid) if any('path' in x for x in items) else []
    created, failed = [], 0
    for item in items:
        where = f"{item['path']}:{item['line']}" if 'path' in item else item.get('reply_to', 'общий')
        try:
            body = build(item, refs, files)
            if a.dry_run:
                print(where, json.dumps(body, ensure_ascii=False))
                continue
            note = api(f'{PROJECT}/merge_requests/{a.iid}/draft_notes', 'POST', body)
            created.append((note['id'], where, body.get('position', {}).get('line_range', {}).get('start', {}).get('line_code')))
        except (ValueError, RuntimeError) as e:
            failed += 1
            print(f'НЕ СОЗДАН {where}: {e}')
    if not created:
        sys.exit(1 if failed else 0)
    drafts = {d['id']: d for d in api(f'{PROJECT}/merge_requests/{a.iid}/draft_notes')}
    for nid, where, line_code in created:
        pos = (drafts.get(nid) or {}).get('position') or {}
        got = ((pos.get('line_range') or {}).get('start') or {}).get('line_code')
        status = 'без строки' if line_code is None else ('привязан' if got == line_code else f'НЕ привязан (line_code {got})')
        print(f'{nid} {where}: {status}')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
