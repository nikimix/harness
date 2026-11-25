# Черновики замечаний в GitLab

Процедура для `mr-review-nikimix` и `mr-feedback-nikimix`. Черновики создаются только по просьбе пользователя, публикует
их он сам.

## Создание

Текст — из строки «Черновик» замечания, без переписывания. Все запрошенные черновики — одним
запуском: `python3 <папка этого файла>/draft-notes.py --host <хост> --project <проект> <iid> <scratchpad>/notes.json`
(хост и проект — `.claude/harness/project.md` от корня проекта, § Трекер «Хост и проект»), в файле список:

- `{"path", "line", "note"}` — к строке head MR (добавленной или контекстной);
- `{"reply_to": "<discussion_id>", "note"}` — ответ в тред;
- `{"note"}` — общий черновик; вопрос по требованиям — один общий.

Скрипт берёт `diff_refs` и `old_path` из `GET …/merge_requests/<iid>/diffs` (GitLab видит
переименования, `git diff` — нет), сам считает `line_code` и `line_range`, после создания сверяет
привязку через `GET …/draft_notes` и печатает по строке на черновик: `привязан` / `НЕ привязан` /
`НЕ СОЗДАН: <почему>`. `--dry-run` — только показать тела запросов.

Строку вне диффа не привязать: скрипт такой черновик не создаёт — поставить его на ближайшую
изменённую строку, код ссылкой `-/blob/<head_sha>/<path>#L<n>`.

## Вручную (скрипт упал)

`glab api --hostname <хост> -X POST
"projects/<проект, url-encoded>/merge_requests/<iid>/draft_notes" -H 'Content-Type: application/json'
--input <файл в scratchpad>` (с `-f` `position` уходит пустой): текст в `note` (не `body`), строка
диффа — `position` {`position_type: "text"`, `base_sha`, `start_sha`, `head_sha`, `old_path`,
`new_path`, `new_line`, `line_range`}.

Без `line_range` интерфейс к строке не привязывает: `line_range: {start: P, end: P}`,
`P = {line_code, type: "new", old_line: null, new_line}`. `line_code` = `<sha1(new_path)>_<old>_<new_line>`,
где `<old>` у добавленной строки — счётчик старых строк хунка в этой точке (у нового файла `0`), у
контекстной — её `old_line` (тогда `old_line` и в `P`, и в `position`). Не сходится — взять `line_code`
из ответа POST без `line_range`, пересоздать с ним, первый удалить.

## Правка и сверка

Позицию через `PUT` не править (`line_code` остаётся пустым) — пересоздать и удалить старый
(`DELETE …/draft_notes/<id>`); `PUT` с одним `note` обнуляет `position`. Сверка —
`GET …/draft_notes`: есть `line_code` и `line_range`. `draft_notes/bulk_publish` и `discussions`
не вызывать.
