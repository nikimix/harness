#!/usr/bin/env bash
# lint изменённых файлов + новые ошибки typecheck против HEAD.
# Результат typecheck кешируется по хэшу дерева файлов в <git-common-dir>/typecheck-cache.
# Команды и форматы — проектная часть § Команды: «Lint файлов», «Файлы для lint», «Проверка типов»,
# «Ошибка типов», «Каталоги зависимостей» (через project_part.py в этой же папке).
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
root=$(git rev-parse --show-toplevel) && cd "$root" || exit 1
part() { python3 "$here/project_part.py" Команды "$@"; }
lint=$(part 'Lint файлов') && check=$(part 'Проверка типов') && errors=$(part 'Ошибка типов' --all) \
  && deps=$(part 'Каталоги зависимостей' --all) || exit 1
exts=$(part 'Файлы для lint' --all 2>/dev/null)  # ключа нет — все изменённые
read -r -a lint <<<"$lint"
read -r -a check <<<"$check"
mark=$(sed -n 1p <<<"$errors") pos=$(sed -n 2p <<<"$errors")
cache="$(cd "$(git rev-parse --git-common-dir)" && pwd)/typecheck-cache"
mkdir -p "$cache"

mapfile -t changed < <( { git diff --name-only --diff-filter=ACMR HEAD; git ls-files -o --exclude-standard; } \
  | grep -E "${exts:+\.($(sed 's/^\.//' <<<"$exts" | paste -sd'|'))\$}" | LC_ALL=C sort -u)

lint_files() {  # слова «Lint файлов», <файлы> — список файлов (нет — в конец)
  local word argv=() put=0
  for word in "${lint[@]}"; do
    if [[ $word == '<файлы>' ]]; then argv+=("$@"); put=1; else argv+=("$word"); fi
  done
  ((put)) || argv+=("$@")
  "${argv[@]}"
}

echo "## lint (${#changed[@]} files)"
if ((${#changed[@]})); then
  lint_files "${changed[@]}" && echo clean
fi

tc() {
  local raw code
  raw=$(mktemp)
  (cd "$1" && "${check[@]}") > "$raw" 2>&1
  code=$?
  if ((code)) && ! grep -qF -- "$mark" "$raw"; then
    echo "typecheck crashed in $1:"; tail -20 "$raw"; rm -f "$raw"; return 1
  fi
  grep -F -- "$mark" "$raw" | sed -E "${pos:+s/$pos//}" | LC_ALL=C sort > "$raw.out"
  mv "$raw.out" "$2"; rm -f "$raw"
}

base=$(git rev-parse 'HEAD^{tree}')
idx=$(mktemp)
cp "$(git rev-parse --git-path index)" "$idx"
now=$(GIT_INDEX_FILE=$idx git add -A && GIT_INDEX_FILE=$idx git write-tree)
rm -f "$idx"

tmp=
trap '[ -n "$tmp" ] && git worktree remove --force "$tmp"' EXIT

if [ ! -f "$cache/$base" ]; then
  tmp=$(mktemp -d "${root%/*}/.${root##*/}-verify-base.XXXXXX")  # тот же диск, что проект: cp -al не ходит между дисками
  git worktree add -q --detach "$tmp" HEAD || exit 1
  for nm in $deps; do
    [ -d "$nm" ] && cp -al "$nm" "$tmp/$nm"
  done
  tc "$tmp" "$cache/$base" &
fi
if [ "$now" != "$base" ] && [ ! -f "$cache/$now" ]; then
  tc "$root" "$cache/$now" &
fi
wait

if [ ! -f "$cache/$base" ] || [ ! -f "$cache/$now" ]; then
  echo "## typecheck: failed"; exit 1
fi
new=$(LC_ALL=C comm -13 "$cache/$base" "$cache/$now")
echo "## typecheck: $(grep -c . <<<"$new") new (baseline: $(wc -l < "$cache/$base"))"
[ -n "$new" ] && head -50 <<<"$new"
exit 0
