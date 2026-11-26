# Опора на Claude Code

Где обвязка опирается на возможности Claude Code — вход для этапа 2, порта в другие агенты (Codex, Gemini CLI).
«Где» — пути от корня `harness`, личная часть — `harness-personal/…`. Скилл назван коротким именем
(`run-phase` — `skills/run-phase-*/SKILL.md`, `run-phase/references/…` — его папка), `_shared/<файл>` —
`skills/_shared/<файл>`, агент — именем (`harness-ui` — `agents/harness-ui.md`). Сверено с репозиториями
на 2026-11-26; «новое» — опора, которой нет в описи.

## Субагенты

| Опора | Где в обвязке | Заметка |
|---|---|---|
| `Agent` + `subagent_type` (тип — агент `harness-*`) | `_shared/design-fanout.md`, `_shared/research-fanout.md`, `_shared/review-verify-pass.md`, `_shared/delegation.md` и ещё 11 скиллов; `subagent_type` читают `_shared/worklog.py`, `_shared/worklog-metrics.py`, `_shared/worklog-digest.py` | При `--plugin-dir` тип — `harness:<имя>` (README § Папка плагина) |
| Параллельный запуск: несколько вызовов `Agent` в одном сообщении | `_shared/design-fanout.md`, `_shared/research-fanout.md`, `_shared/review-verify-pass.md`, `architecture-review` и ещё 6 | Иначе углы идут последовательно |
| `SendMessage` по id агента | `run-phase`; `harness-impl`, `harness-ui` (примеры в `description`) | Правки — тому же агенту, его контекст сохранён |
| Встроенный `Explore` | `explore-design`, `_shared/research-fanout.md` (нужен поиск в интернете); `architecture-review`, `_shared/review-verify-pass.md` (запрет: ищет, а не аудирует); `_shared/worklog.py` | У `harness-explorer` нет WebSearch/WebFetch |
| Встроенный `Plan` | `_shared/worklog.py` | **новое.** Только этап в отчёте |
| У субагента нет `AskUserQuestion` | `_shared/base-branch.md`, `_shared/design-modes.md` | Агент называет варианты в отчёте и останавливается; вызов из субагента — неинтерактивный режим |
| Запасной путь без `Agent` (скилл вызван из субагента, инструмент не разрешён) | `_shared/design-fanout.md`, `_shared/review-verify-pass.md`, `design-feature/references/output-format.md`, `design-change/references/output-format.md` | Углы — последовательно в своём контексте, строка «⚠ … (Agent недоступен)» в выводе |

## Вопросы с вариантами

| Опора | Где в обвязке | Заметка |
|---|---|---|
| `AskUserQuestion`: один вопрос, 2–4 варианта, поле своего ответа, «(Recommended)» | `_shared/design-modes.md`, `run-phase`, `create-prd`, `harness-personal/CLAUDE.md` § Вопросы и ещё 12 | Открытые вопросы и паузы между фазами — тоже пикером; без него — неинтерактивный режим (`_shared/design-modes.md`) |
| `multiSelect` | `mr-review` | Итог ревью — один выбор из нескольких действий |

## Скиллы

| Опора | Где в обвязке | Заметка |
|---|---|---|
| Frontmatter `allowed-tools` | `run-phase`, `mr-review`, `next`, `design-feature` и ещё 7 | Шаблоны `Bash(git *)`, `Bash(glab:*)`, `Bash(bash *_shared/verify-changed.sh*)`, `mcp__<сервер>__*`; команды проекта разрешает проект (README § Настройки вне обвязки) |
| Frontmatter `model` (`opus`, `sonnet`) | `create-prd`, `run-phase`, `next` и ещё 6 | |
| Frontmatter `user-invocable` | `run-phase`, `mr-review`, `next` и ещё 9 | |
| Frontmatter `argument-hint` | `run-phase`, `mr-review`, `bugfix` и ещё 10 | |
| `$ARGUMENTS` | `run-phase`, `mr-review`, `bugfix`, `_shared/design-fanout.md` и ещё 9 | |
| Вызов скилла из скилла (`Skill`) | `run-phase` (дизайн фазы, ревью фазы), `mr-review` (передача в `mr-feedback`); `_shared/worklog.py`, `_shared/worklog-metrics.py` | |
| Срабатывание по `description` | все скиллы | «Использовать, когда …» и «не для …» — выбор модели по тексту |
| Слэш-команды в выводах | `next`, `create-plan`, `decide-approach`, `gitlab-task` и ещё 5 | Следующий шаг — `/<скилл>`; при `--plugin-dir` — `/harness:<имя>` |
| Имена рядом со встроенными | `mr-review` (`description`: `/code-review` — только если назван со слешем); `docs/journal.md` | Plan mode и фоновые задачи (`create-plan`, а не `plan`; каталог задач — не `task`) — **новое** |
| `${CLAUDE_SKILL_DIR}` | все скиллы; README § Раскладка | **новое.** Общие файлы — `${CLAUDE_SKILL_DIR}/../_shared/…`; у скилла-ярлыка это путь ярлыка, поэтому `_shared` ставится ярлыком рядом |
| `${CLAUDE_PROJECT_DIR}` в тексте скилла | все скиллы | **новое.** Манифест `${CLAUDE_PROJECT_DIR}/.claude/harness/project.md`; сессии во второй рабочей копии нужен ярлык (README § Проектная часть) |

## Агенты

| Опора | Где в обвязке | Заметка |
|---|---|---|
| Frontmatter `tools` | все агенты | Вместе с именами MCP-инструментов |
| Frontmatter `model` (`opus`, `sonnet`) | все агенты | |
| Frontmatter `effort` | `harness-ui-verify` | |
| Frontmatter `color` | все агенты | |
| `<example>` в `description` | `harness-explorer`, `harness-impl`, `harness-ui`, `harness-ui-verify`, `harness-design-spec`, `harness-conventions` | Когда основная сессия вызывает агента и когда нет |
| Агенты не получают подстановок: общие файлы — `~/.claude/skills/_shared/…` | `harness-impl`, `harness-ui`, `harness-ui-verify`, `harness-explorer`, `harness-conventions`; README § Раскладка, § Папка плагина | **новое.** Нужен ярлык `_shared` в `~/.claude/skills`, и при `--plugin-dir` тоже. Тем же путём — `hooks/release-guard.py`, `harness-personal/CLAUDE.md` |
| Рабочая папка агента — корень сессии | `harness-explorer`, `harness-conventions`, `harness-strategy-reviewer`, `harness-design-spec`, `harness-ui-verify` | **новое.** Манифест — `.claude/harness/project.md` «от корня проекта» |

## Правила

| Опора | Где в обвязке | Заметка |
|---|---|---|
| `CLAUDE.md` пользователя (`~/.claude/CLAUDE.md`) | `harness-personal/CLAUDE.md` (ставится ярлыком, `harness-personal/README.md`); «правила пользователя о коммитах» — `create-prd`, `decide-approach`, `mr-feedback`, `bugfix` и ещё 3 | § Приоритет: личные правила сильнее правил команды — держится на том, что грузятся оба файла |
| `CLAUDE.md` проекта | `_shared/agent-executor.md`, `_shared/project-part.md`, `harness-explorer`, `harness-conventions` | Нет проектной части — агент работает по `CLAUDE.md` проекта |
| `.claude/rules/` с `paths:` | `_shared/claude-md-checklist.md`, `_shared/project-part.md`, `harness-conventions`, `design-feature`, `design-change` | Правило с `paths:` грузится, только когда открыт подходящий файл: субагент и сессия дизайна читают правила сами |
| System-reminder об атрибуции | `harness-personal/CLAUDE.md` § Коммиты, § Трекер и ревью; `_shared/worklog.py` | Личные правила его перекрывают; в транскрипте тег `<system-reminder>` — не реплика человека |

## Хуки

| Опора | Где в обвязке | Заметка |
|---|---|---|
| События `PreToolUse`, `PostToolUse`, `PostToolUseFailure`, `SessionStart` | `hooks/hooks.json`, `hooks/branch-watch.py`, `hooks/other-checkout.py`, `hooks/release-guard.py` | `SessionStart` запоминает ветку сессии; после resume старое состояние остаётся |
| События `Notification`, `PreCompact`, `PostCompact` | `harness-personal/hooks.json` | Уведомление `notify-send`; напоминания — вывод команды в контекст |
| Matcher по именам инструментов | `hooks/hooks.json`, `harness-personal/hooks.json` | `Edit\|Write\|Bash`, `Edit\|Write\|NotebookEdit\|Bash\|Read\|Grep\|Glob`, `Bash`, пустой |
| `timeout` хука | `hooks/hooks.json` | В секундах |
| Поля stdin: `session_id`, `hook_event_name`, `tool_name`, `tool_input.command`, `tool_input.file_path`, `cwd` | `hooks/branch-watch.py`, `hooks/other-checkout.py`, `hooks/release-guard.py` | |
| `hookSpecificOutput.permissionDecision`: `deny` / `ask` + `permissionDecisionReason` | `deny` — `hooks/release-guard.py`; `ask` — `hooks/other-checkout.py`, `hooks/branch-watch.py` | |
| `additionalContext` в ответе Post-хука | `hooks/branch-watch.py` | Строка о смене ветки уходит в контекст сессии |
| Разрешение выводится из факта Post-хука после `ask` | `hooks/other-checkout.py`, `hooks/branch-watch.py`; README § Хуки | Отказ — инструмент не запускается, Post-хука нет; поэтому слушают и `PostToolUseFailure` |
| Состояние по `session_id` во временной папке | `hooks/branch-watch.py`, `hooks/other-checkout.py` | См. «Не проверено» |
| `CLAUDE_PROJECT_DIR` в окружении хука | `hooks/branch-watch.py`, `hooks/other-checkout.py`, `hooks/release-guard.py` | Запасной — `cwd` из stdin |
| `${CLAUDE_PLUGIN_ROOT}` в команде | `hooks/hooks.json`, `install.sh` | **новое.** `install.sh` заменяет его абсолютным путём к репозиторию |
| `hooks.json` формата плагина | `hooks/hooks.json`, `harness-personal/hooks.json` | **новое.** При ярлыках хуки плагина не подключаются — их вписывает `install.sh` |
| `install.sh` | `install.sh`; README § Ярлыки, `harness-personal/README.md` | **новое.** Ярлыки в `~/.claude/skills` и `~/.claude/agents`, ключ `hooks` в `~/.claude/settings.json` (`$CLAUDE_CONFIG_DIR`); хуки — в сессиях, начатых после установки |
| Команды пользователя через `!` идут мимо хуков | `hooks/release-guard.py`, `_shared/release.md`, `run-phase` | На этом держится force-пуш пользователем: скрипт печатает команду, хук её не видит |

## MCP

| Опора | Где в обвязке | Заметка |
|---|---|---|
| playwright: `mcp__playwright__browser_*` | `harness-ui-verify`, `mr-review` (`browser_close`), `mr-feedback`, `_shared/delegation.md`; приставку `mcp__playwright` считают `_shared/worklog*.py` | Профиль общий: `browser_close` — в основной сессии, «Browser is already in use» не обходить; `browser_run_code_unsafe` без `setTimeout`; свои файлы в `.playwright-mcp/` — **новое** |
| figma (плагин): `mcp__plugin_figma_figma__create_session`, `get_screenshot`, `get_metadata`, `get_design_context`, `get_variable_defs`, `download_assets`, `search_design_system` | `harness-design-spec`, `harness-ui`, `harness-ui-verify`, `mr-review`; `_shared/delegation.md`, `_shared/worklog.py`, `_shared/worklog-digest.py` | `create_session` — первым, его `sessionId` — в следующие вызовы |
| code-review-graph: `mcp__code-review-graph__*`, имена `*_tool` | `harness-explorer`, `harness-reviewer`, `_shared/search-recipes.md`, `_shared/design-fanout.md` и ещё 11 | Рецепты сверены с версией сервера; полная пересборка — CLI, не MCP (таймаут) |
| Context7: `mcp__plugin_context7_context7__*` | `decide-approach`, `explore-design`, `_shared/research-fanout.md` | Источник сведений о библиотеке |
| webstorm: `mcp__webstorm__*` | `_shared/worklog.py` | **новое.** Только этап «разведка» в отчёте |

## Инструменты в тексте инструкций

| Опора | Где в обвязке | Заметка |
|---|---|---|
| Read/Edit/Write/Bash/Grep/Glob по именам | `_shared/search-recipes.md`, `_shared/design-fanout.md`, `harness-explorer`, `harness-conventions` и ещё 17 | Запреты «ни Edit, ни Write» у агентов только чтения; `NotebookEdit` — в matcher и отчётах |
| WebSearch/WebFetch по именам | `_shared/research-fanout.md`, `decide-approach`, `explore-design`, `harness-strategy-reviewer` | **новое** |
| Несколько вызовов инструментов в одном сообщении | `_shared/agent-executor.md`, `harness-reviewer`, `harness-ui-verify` | **новое.** Независимые чтения — за один шаг |
| `timeout` у Bash | `run-phase` | 600000 мс для `verify-changed.sh` |
| Bash в фоне | `mr-review` (lint и проверка типов), `_shared/search-recipes.md` (пересборка графа) | |
| Вывод Bash больше ~30 КБ уходит в файл; `Read` с `offset`/`limit` | `_shared/search-recipes.md`, `mr-review` | Сначала список файлов, строки — потом |
| Scratchpad | `mr-review`, `_shared/draft-notes.md` | Пакет диффа, вложения, черновики заметок |
| Команды пользователя через `!` | `create-prd`, `gitlab-task` (`! glab auth login …`), `run-phase`, `_shared/release.md` (force-пуш) | |
| Plan mode | `harness-personal/CLAUDE.md` § Правки; `docs/journal.md` | Выход из plan mode — не разрешение на правки |
| Auto mode и его классификатор | `_shared/delegation.md`; README § Настройки вне обвязки | Публикацию во внешнюю систему агенту классификатор отклоняет («External System Writes») — её делает основная сессия |

## Настройки

| Опора | Где в обвязке | Заметка |
|---|---|---|
| `env` | README § Настройки вне обвязки, `harness-personal/README.md`, `harness-personal/CLAUDE.md` § Коммиты, `_shared/release.py`; `_shared/project-part.md` (`env.GITLAB_HOST` в настройках проекта) | `HARNESS_RELEASE` — личные настройки `release.py`; см. «Не проверено» |
| `permissions` (`allow`, `deny` с шаблонами `Bash(…)`, `Edit(…)`, `defaultMode: auto`), `skipAutoPermissionPrompt` | `harness-personal/settings.json`; README § Настройки вне обвязки (`permissions.allow` проекта) | Фрагмент вписывается руками, `install.sh` его не трогает |
| `autoMode` (`environment`, `allow` с `… in <путь>`) | README § Настройки вне обвязки | Читается только из пользовательских настроек; в репозиториях нет — это факты проекта |
| `statusLine` (stdin `workspace.current_dir`, `cwd`, `context_window.total_input_tokens`) | `harness-personal/settings.json`, `harness-personal/statusline.sh` | |
| `effortLevel` / `modelSettings` | `harness-personal/settings.json` | |

## Транскрипты

| Опора | Где в обвязке | Заметка |
|---|---|---|
| `~/.claude/projects/<путь>/*.jsonl`, путь — всё, кроме `[a-zA-Z0-9]`, заменено на `-` | `_shared/worklog_common.py`, `_shared/worklog.py`, `_shared/worklog-metrics.py`, `_shared/worklog-digest.py`; `report`, `work-review` | Только папка запуска: сессии из подпапки и второй рабочей копии не видны |
| Поля записи: `type`, `timestamp`, `sessionId`, `gitBranch`, `cwd`, `isMeta`, `message.content` (`text`, `tool_use` с `name`/`input`), `message.usage`, `message.id` | `_shared/worklog.py`, `_shared/worklog-metrics.py`, `_shared/worklog-digest.py` | `usage` повторяется в записях одного сообщения — считать по `message.id` |
| Входы и имена инструментов: `subagent_type`, `skill`, `file_path`, `command`; `Agent`, `Skill`, `Edit`, `Write`, `NotebookEdit`, `Bash`, `ToolSearch`, `AskUserQuestion`, приставки `mcp__…` | те же | |
| Маркеры в тексте: `<command-name>`/`<command-message>`, `<task-notification>`, `<system-reminder>`, `<local-command…>`, «Base directory» (тело скилла), «interrupted by user» | те же | Отличают реплику человека от служебной |
| Имя `<плагин>:<имя>` у скилла и агента | `_shared/worklog_common.py` | **новое.** Приставка плагина отбрасывается |
| `<сессия>/subagents/` | `work-review` | **новое.** Скрипты их не читают: токенов субагентов в метриках нет |

## Атрибуция и плагины

| Опора | Где в обвязке | Заметка |
|---|---|---|
| Формат атрибуции Claude Code (`Co-Authored-By`, «Generated with [Claude», 🤖) | `_shared/release.py`, `harness-personal/CLAUDE.md` | Распознаётся при настройке `no-signature` |
| Плагин Context7 | см. MCP | |
| Плагин `skill-creator` | `_shared/evals-format.md`; `docs/journal.md` § Открытое | Формат evals — по `references/schemas.md` плагина, снапшоты в `*-workspace/` |
| Раскладка плагина и `--plugin-dir` | README § Раскладка, § Папка плагина | **новое.** Скиллы `/harness:<имя>`, агенты `harness:<имя>`, хуки из `hooks/hooks.json`; манифеста `.claude-plugin/plugin.json` нет |

## В описи, в обвязке не используется

| Пункт описи | Причина |
|---|---|
| Memory (`~/.claude/projects/<slug>/memory/`, frontmatter, `[[ссылки]]`) | Не перенесено: правила — в README § Правка обвязки и `harness-personal/CLAUDE.md`, история решений — в `docs/journal.md` |
| `CLAUDE.local.md` | Заменён: личные правила — `harness-personal/CLAUDE.md` (ярлык в `~/.claude/CLAUDE.md`), факты проекта — проектная часть `.claude/harness/project.md` |
| `outputStyle` | Не перенесено: личный стиль ответов в одном проекте |
| `skillOverrides` | Не перенесено: к обвязке не относится (`harness-personal/README.md`) |
| Хуки графа кода: `PostToolUse` с matcher `Edit\|Write` и `SessionStart` для обновления графа | Остаются в проекте: без графа срабатывали бы зря. `PostToolUse` с matcher обвязка использует для своих хуков (§ Хуки) |
| Хук `Stop` | Нет: проверка, которую агент запускает сам, — идея в `docs/journal.md` § Открытое |
| `$CLAUDE_PROJECT_DIR` в команде хука | Заменено `${CLAUDE_PLUGIN_ROOT}` (`install.sh` подставляет путь); в скриптах переменная читается из окружения |
| playwright: local scope в `~/.claude.json`, `--test-id-attribute` | Настройка MCP-сервера у пользователя, в репозиториях нет; атрибут для тестов — в проектной части |

## Не проверено

- `session_id` у вызовов субагента. На нём держится состояние хуков; документация равенство с сессией не описывает, но даёт во входе хука `agent_id` и `agent_type`. Если `session_id` другой, субагент спросит разрешение заново (`other-checkout.py`) и не заметит смену ветки до своего запуска (`branch-watch.py`).
- `env` из `~/.claude/settings.json` в окружении Bash и хуков: по документации доходит. На этом держится `HARNESS_RELEASE`.
- Приоритет одноимённых: по документации скилл пользователя (`~/.claude/skills`) перекрывает проектный, агент проекта — пользовательского (README § Проект со своей версией обвязки).
- `--plugin-dir` без `.claude-plugin/plugin.json` и выбор между одноимёнными скиллами `/<имя>` и `/harness:<имя>` (README § Папка плагина).
