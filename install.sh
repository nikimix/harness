#!/usr/bin/env bash
# Подключает обвязку ярлыками в каталог Claude Code: skills/* → <config>/skills/, agents/*.md → <config>/agents/.
# Чужое не перезаписывает: на месте ярлыка что-то другое — конфликт, код выхода 1.
#   ./install.sh            поставить ярлыки
#   ./install.sh --dry-run  только показать
#   ./install.sh --uninstall [--dry-run]  снять ярлыки, ведущие в этот репозиторий
set -euo pipefail

repo=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
config=${CLAUDE_CONFIG_DIR:-$HOME/.claude}
dry=0
mode=install
for arg in "$@"; do
  case $arg in
    --dry-run) dry=1 ;;
    --uninstall) mode=uninstall ;;
    *) echo "неизвестный аргумент: $arg" >&2; exit 2 ;;
  esac
done

run() { if ((dry)); then echo "  (dry-run) $*"; else "$@"; fi; }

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

exit $conflicts
