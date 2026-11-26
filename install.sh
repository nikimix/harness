#!/usr/bin/env bash
# Подключает обвязку к Claude Code: ярлыки skills/* → <config>/skills/, agents/*.md → <config>/agents/;
# хуки из hooks/hooks.json (и файлов --hooks) — в <config>/settings.json, с бэкапом; остальное в файле не трогает.
# Чужое не перезаписывает: на месте ярлыка что-то другое — конфликт, код выхода 1.
#   ./install.sh                 поставить ярлыки и хуки
#   ./install.sh --dry-run       только показать
#   ./install.sh --hooks FILE    ещё хуки из FILE (формат hooks.json), например личные; можно несколько раз
#   ./install.sh --uninstall [--dry-run] [--hooks FILE]  снять ярлыки и хуки, ведущие в этот репозиторий, и хуки из FILE
set -euo pipefail

repo=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
config=${CLAUDE_CONFIG_DIR:-$HOME/.claude}
dry=0
mode=install
extra=()
while (($#)); do
  case $1 in
    --dry-run) dry=1 ;;
    --uninstall) mode=uninstall ;;
    --hooks) [[ -f ${2-} ]] || { echo "--hooks: нет файла ${2-}" >&2; exit 2; }; extra+=("$2"); shift ;;
    *) echo "неизвестный аргумент: $1" >&2; exit 2 ;;
  esac
  shift
done

run() { if ((dry)); then echo "  (dry-run) $*"; else "$@"; fi; }

# хуки → <config>/settings.json: меняется только ключ hooks; свои записи — команды с путём <repo>/hooks/
# и команды из файлов --hooks; установка снимает свои и вписывает заново, чужие остаются на месте
hooks() {
  python3 - "$1" "$dry" "$config/settings.json" "$repo" "$repo/hooks/hooks.json" ${extra[@]+"${extra[@]}"} <<'PY'
import datetime, difflib, json, os, shutil, sys

mode, dry, path, repo, *files = sys.argv[1:]
mine = repo + '/hooks/'


def load(file):
    with open(file, encoding='utf-8') as f:
        hooks = json.load(f).get('hooks', {})
    for groups in hooks.values():
        for group in groups:
            for hook in group.get('hooks', []):
                if 'command' in hook:
                    hook['command'] = hook['command'].replace('${CLAUDE_PLUGIN_ROOT}', repo)
    return hooks


wanted = [load(f) for f in files]
listed = {h.get('command') for hooks in wanted for groups in hooks.values() for g in groups for h in g.get('hooks', [])}


def own(hook):
    command = hook.get('command') or ''
    return mine in command or command in listed


try:
    with open(path, encoding='utf-8') as f:
        settings = json.load(f)
except FileNotFoundError:
    settings = {}
except ValueError as e:
    sys.exit(f'{path}: не JSON ({e}) — не трогаю')
before = json.dumps(settings, ensure_ascii=False, indent=2) + '\n'

old = settings.get('hooks') or {}
hooks = {}
for event, groups in old.items():
    hooks[event] = []
    for group in groups:
        rest = [h for h in group.get('hooks', []) if not own(h)]
        if len(rest) == len(group.get('hooks', [])):
            hooks[event].append(group)
        elif rest:
            hooks[event].append({**group, 'hooks': rest})
if mode == 'install':
    for new in wanted:
        for event, groups in new.items():
            hooks.setdefault(event, []).extend(groups)
hooks = {e: gs for e, gs in hooks.items() if gs or e in old and not old[e]}
if hooks:
    settings['hooks'] = hooks
else:
    settings.pop('hooks', None)
after = json.dumps(settings, ensure_ascii=False, indent=2) + '\n'

if after == before:
    print('хуки: без изменений')
    sys.exit()
print('\n'.join(difflib.unified_diff(before.splitlines(), after.splitlines(), path, 'после', lineterm='', n=1)))
if dry == '1':
    print('  (dry-run) settings.json не изменён')
    sys.exit()
if os.path.exists(path):
    backup = f'{path}.bak-{datetime.datetime.now():%Y%m%d-%H%M%S}'
    shutil.copy2(path, backup)
    print(f'бэкап: {backup}')
os.makedirs(os.path.dirname(path), exist_ok=True)
with open(path, 'w', encoding='utf-8') as f:
    f.write(after)
print(f'хуки: записаны в {path}')
PY
}

# пары «исходник → ярлык»
pairs=()
for src in "$repo"/skills/*/; do
  [[ -d $src ]] || continue
  src=${src%/}
  pairs+=("$src" "$config/skills/$(basename "$src")")
done
for src in "$repo"/agents/*.md; do
  [[ -f $src ]] || continue
  pairs+=("$src" "$config/agents/$(basename "$src")")
done

if [[ $mode == uninstall ]]; then
  # и ярлыки на то, чего в репозитории уже нет
  for link in "$config"/skills/* "$config"/agents/*; do
    if [[ -L $link && $(readlink "$link") == "$repo"/* ]]; then
      echo "снять: $link"
      run rm "$link"
    fi
  done
  hooks uninstall
  exit 0
fi

conflicts=0
for ((i = 0; i < ${#pairs[@]}; i += 2)); do
  src=${pairs[i]} link=${pairs[i + 1]}
  if [[ -L $link && $(readlink "$link") == "$src" ]]; then
    echo "есть:  $link"
  elif [[ -e $link || -L $link ]]; then
    echo "КОНФЛИКТ: $link уже существует и ведёт не сюда — не трогаю" >&2
    conflicts=1
  else
    echo "ярлык: $link → $src"
    run mkdir -p "$(dirname "$link")"
    run ln -s "$src" "$link"
  fi
done

hooks install || conflicts=1
exit $conflicts
