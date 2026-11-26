#!/usr/bin/env python3
"""Значения проектной части обвязки для скриптов.

Манифест — `.claude/harness/project.md` от корня проекта (описание — `project-part.md` в этой же
папке): разделы `## <раздел>`, в разделе строки `- <ключ>: <значение>`. Скрипт берёт из значения
только фрагменты в обратных кавычках: значение — первый фрагмент, список — по фрагменту на элемент,
команда — один фрагмент, слова через пробел без кавычек и подстановок shell, `<файлы>` — место
списка файлов.

  python3 project_part.py "<раздел>" "<ключ>" [--all]

Печатает первый фрагмент значения, с --all — все, по строке. Нет манифеста, раздела, ключа или
фрагмента — код выхода 1 и `Missing project part: <раздел> «<ключ>»` в stderr.
Корень проекта ищется от текущей папки: она сама, её git-корень, основная рабочая копия.
"""
import os
import re
import subprocess
import sys

MANIFEST = os.path.join('.claude', 'harness', 'project.md')
FRAGMENT = re.compile(r'`([^`]+)`')
FILES = '<файлы>'


def find_root(root=None):
    """Корень проекта с манифестом, от папки root (по умолчанию — текущей), или None."""
    start = root or os.getcwd()
    res = subprocess.run(['git', '-C', start, 'rev-parse', '--show-toplevel', '--path-format=absolute',
                          '--git-common-dir'], capture_output=True, text=True)
    top, common = res.stdout.split('\n')[:2] if res.returncode == 0 else (None, None)
    for path in (start, top, common and os.path.dirname(common)):
        if path and os.path.isfile(os.path.join(path, MANIFEST)):
            return path
    return None


def values(section, key, root=None):
    """Все фрагменты в обратных кавычках из значения ключа, по порядку; нет — []."""
    found = find_root(root)
    if not found:
        return []
    inside = False
    with open(os.path.join(found, MANIFEST), encoding='utf-8') as f:
        for line in f:
            line = line.rstrip('\n')
            if line.startswith('#'):
                inside = line.rstrip() == f'## {section}'
            elif inside and line.startswith(f'- {key}:'):
                return FRAGMENT.findall(line[len(key) + 3:])
    return []


def value(section, key, root=None):
    """Первый фрагмент значения ключа или None."""
    found = values(section, key, root)
    return found[0] if found else None


def command(section, key, args=(), root=None):
    """Команда из значения ключа: слова первого фрагмента, `<файлы>` заменён на args (нет — args в конце); или None."""
    template = value(section, key, root)
    if template is None:
        return None
    words = template.split()
    if FILES not in words:
        return words + list(args)
    i = words.index(FILES)
    return words[:i] + list(args) + words[i + 1:]


def missing(section, key):
    return f'Missing project part: {section} «{key}»'


def main():
    args = [a for a in sys.argv[1:] if a != '--all']
    if len(args) != 2:
        sys.exit('python3 project_part.py "<раздел>" "<ключ>" [--all]')
    found = values(*args)
    if not found:
        print(missing(*args), file=sys.stderr)
        sys.exit(1)
    print('\n'.join(found if '--all' in sys.argv else found[:1]))


if __name__ == '__main__':
    main()
