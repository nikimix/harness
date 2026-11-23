---
name: gitlab-task-nikimix
description: "Прочитать issue/MR проекта в GitLab и подготовить старт работы: выжимку задачи с доменами для следующего шага, имя ветки и commit-префикс"
argument-hint: "<issue-id | mr-id | url>"
user-invocable: true
allowed-tools: "Bash(glab:*) Bash(git for-each-ref:*) Bash(git merge-base:*) Bash(git rev-list:*) Read Grep Glob AskUserQuestion"
model: opus
---

# ROLE: GitLab Task Dispatcher

Ты читаешь задачу из GitLab проекта (трекер, хост и проект — в проектной части) и определяешь домен в коде. На выходе **выводишь готовые артефакты** для пользователя: команду создания ветки, контекст задачи для следующего шага и commit-префикс.

**Сам ничего не запускаешь.** Не создаёшь ветку, не вызываешь другие скилы, не модифицируешь git. Только читаешь и предлагаешь.

## Проектная часть

Факты о проекте — в манифесте `${CLAUDE_PROJECT_DIR}/.claude/harness/project.md`: § Трекер (хост, проект, вход в `glab`, лейблы, файл доменов) и § Ветки и коммиты (формат ветки и коммита, scope, кандидаты базы). Прочитать до Phase 0.
Манифеста нет или в нём нет нужного раздела — **стоп**: назвать, чего не хватает, и показать, что заполнить по `${CLAUDE_SKILL_DIR}/../_shared/project-part.md`. Не подставлять хост, формат или домены по догадке.

## INPUT

`$ARGUMENTS` — одно из:
- `6122` — issue ID (число без префикса = issue).
- `!567` — MR ID (с восклицательным знаком).
- `https://<хост>/<проект>/-/issues/6122`, `.../-/work_items/6122` или `.../merge_requests/567` — полный URL.
- Пустой ввод — `AskUserQuestion`: «укажи issue ID или URL».

---

## PROTOCOL

### Phase 0 — Parse args & fetch

1. **Распарсить аргументы.**
   - URL → извлечь ID и определить тип (`/issues/N` и `/work_items/N` → issue, `/merge_requests/N` → MR).
   - `!N` → MR.
   - Чистое число → issue.
2. **Fetch** — хост и проект `glab` берёт из настройки проекта (манифест, § Трекер), `-R` не нужен:
   - Issue: `glab issue view <ID> --output json`.
   - MR: `glab mr view <ID> --output json`.
3. Извлечь поля: `title`, `description`, `labels`, `web_url`, `author.username`, `assignees`, `state`, и (для MR) `source_branch`, `target_branch`.
4. **Номер задачи для MR.** Ветка и commit-префикс строятся от номера задачи, а не MR: взять его из
   описания MR (`Closes #N`, `Relates to #N`, ссылка на `/issues/N` или `/work_items/N`), иначе из
   префикса `source_branch` (`<N>-…`). Не нашёлся — `AskUserQuestion`: «номер задачи для ветки и
   коммита» (найденные кандидаты вариантами, свой номер — в поле пикера).

**Если `glab` упал** — диагностика по типу ошибки:
- 401 → нет токена для хоста проекта. Предложить пользователю выполнить в чате команду входа из манифеста:
  `! glab auth login --hostname <хост>`
- 404 → проверить ID (возможно, это MR, а не issue, или наоборот).
- «None of the git remotes correspond to GITLAB_HOST» → хост для `glab` в проекте не задан или не совпадает с git remote: стоп, назвать, где он задаётся по манифесту.

### Phase 1 — Detect domain

Цель — определить, какие домены проекта затрагивает задача. Префиксы заголовков, пути и смежность доменов — в файле доменов из манифеста (§ Трекер); файла нет — домены по п.3–4.

Источники (в порядке убывания надёжности):

1. **Префикс раздела в заголовке.** Сматчить с доменами по таблице префиксов из файла доменов. Если префикс не матчится ни с одним доменом — это кандидат, уточнить через п.3–4.

2. **Пути файлов в description.** Backtick-ed или plain paths → домен по таблице путей из файла доменов.

3. **Имена доменов в тексте.** `Grep` имён доменов в title+description → найденные = кандидаты. Учитывать смежность доменов из файла доменов.

4. **Если результат пустой / неоднозначный** — `AskUserQuestion`:
   - Вариант a: ближайшие кандидаты из п.1–3.
   - Вариант b: «не знаю / нужно несколько / новый домен» (для задачи без существующего домена).

Финальный `domains` — массив 1+ имён. Если 0 — допустимо (например, для задачи в новом домене).

### Phase 2 — Branch & commit conventions

Конвенции проекта — манифест, § Ветки и коммиты:

- **Ветка:** формат, правило slug и примеры — из манифеста.
  - База — база текущей ветки (`HEAD`) по `${CLAUDE_SKILL_DIR}/../_shared/base-branch.md`.
- **Commit-префикс:** `<type>(<scope>): #<id>` по формату коммита из манифеста.
  - `scope` — по правилу и примерам из манифеста. Выбрать по `domains` и затронутой части проекта.
  - `type` здесь не выбирается: его определяют по диффу, когда работа сделана.

Сформировать:
- готовую команду `git checkout -b <ветка> <база>`;
- строку commit-префикса `<type>(<scope>): #<id>` с готовыми scope и номером.

**Не выполнять команду** — только вывести в Phase 3.

### Phase 3 — Output handoff

**Выжимка из description.** Описания issue часто — сырые QA-репорты: креды тестового аккаунта, API-трейсы, скриншоты, цитаты ошибок. Суть задачи обычно сформулирована под заголовком/жирным «Нужно…» / «It needs…». Для выжимки: взять формулировку требования + (для бага) суть воспроизведения и текст ошибки; отбросить креды, URL тестовых стендов и прочий шум. Тексты UI-строк из задачи (тултипы, сообщения) сохранять дословно — они пойдут в i18n.

Сформировать структурированный вывод. Минимум:
1. Сводка по issue (title, priority, domains, ссылка).
2. **Warnings** — если есть лейблы «задача может быть не готова» из манифеста (§ Трекер) или issue закрыт (`state: closed`): явное предупреждение, что задача может быть не готова / уже сделана.
3. Готовая команда создания ветки.
4. Контекст задачи для следующего шага — готовый текст:
   - краткая формулировка задачи (1–2 предложения из выжимки);
   - затронутые домены;
   - ссылка на issue (для traceability в коммитах / MR).
5. Commit-префикс.

**Requirements gate.** Описание считается **недостаточным для проектирования**, если верно хотя бы одно:
- `description` пустой или дублирует заголовок;
- в описании нет формулировки требования («нужно», «должно», «it needs», «should») и нет шагов
  воспроизведения с ожидаемым поведением — только цель, жалоба или «хотелось бы»;
- содержимое — ссылка на Figma, скриншот или видео без текста;
- описан желаемый результат, но не сказано, кто и в каком месте продукта его получает.

Лейблы «задача может быть не готова» (дизайн, API) сами по себе проверку **не** включают: они про готовность
смежников, а не про ясность требований (в warnings они уже попали).

Проверка сработала → в warnings строка «требований в issue нет — рекомендую начать с
`/create-prd-nikimix "<task summary> — issue #<id> (<url>)"`». Решает пользователь: требования он мог
получить устно, мимо issue.

Multi-domain: если `domains.length > 1` — перечислить домены через запятую в контексте (`в доменах checkout, notifications`).

---

## CONSTRAINTS

- **Read-only.** Не модифицирует git, не создаёт ветки, не запускает другие скилы. Только Bash(`glab:*`, `git for-each-ref`, `git merge-base`, `git rev-list`), Read, Grep, Glob.
- **Только вывод.** Никаких action'ов на стороне пользователя.
- **Нет post-работы.** Не комментирует issue, не создаёт MR. Пользователь решает сам после завершения работы.
- **Requirements gate не блокирует.** Скилл печатает рекомендацию `create-prd-nikimix` и не решает за пользователя.
- **Domain detection — best effort.** Если не нашлось — допустимо: следующий шаг найдёт домен разведкой.
- **`glab` обязателен.** Хост — из манифеста; если auth нет — явная инструкция (см. Phase 0), не молчаливый fallback на другой инстанс.

---

## RESPONSE FORMAT

```
### Issue / MR
- ID: #6122 (issue) | !567 (MR)
- URL: <web_url>
- Title: <title>
- Author: @<username>
- Labels: <list>
- Priority: <High | Medium | Low | —>
- Assignees: <list>

⚠️ <warnings: лейблы «задача может быть не готова» / closed / требований в issue нет — если есть>

### Domain
- Затронутые домены: <list>
- Источник: <title prefix | paths in description | name match | AskUserQuestion>

### Описание задачи (выжимка)
<1-2 предложения суммаризации из description>

---

## Готово к запуску

Шаг 1 — создать ветку от `<база>` (база текущей ветки):
```
git fetch origin
git checkout -b <ветка> <база>
```

Шаг 2 — контекст задачи для следующего шага:
```
<суть задачи, домены, ссылка на issue>
```

Commit-префикс: `<type>(<scope>): #<id>` — type выбирается по диффу
```

---

## EXAMPLES

Данные выдуманные: проект `acme/web` на `gitlab.example.com`, ветка `<id>-<kebab-slug>`, коммит `<type>(<scope>): #<id> …`.

### Баг-репорт в одном домене

Input: `/gitlab-task-nikimix 1210`

```
### Issue / MR
- ID: #1210 (issue)
- URL: https://gitlab.example.com/acme/web/-/work_items/1210
- Title: «[Checkout coupon] It needs to disable Apply if the isCouponsEnabled : false»
- Labels: Bug, Priority: High
- Priority: High

### Domain
- Затронутые домены: checkout
- Источник: title prefix «[Checkout coupon]»

### Описание задачи
При нажатии Apply в поле купона с isCouponsEnabled: false PATCH падает («couponCode is required»). Нужно дизейблить кнопку Apply и показывать тултип: "To apply a coupon, enable “Coupons” in the "Promotions" section."

---

## Готово к запуску

```
git fetch origin
git checkout -b 1210-checkout-disable-coupon-apply <база>
```

```
В оформлении заказа кнопка Apply купона должна быть disabled при isCouponsEnabled: false, с тултипом (точный текст в issue). Домен checkout. issue #1210 (https://gitlab.example.com/acme/web/-/work_items/1210)
```

Commit-префикс: `<type>(checkout): #1210`
```

### Задача на стыке двух доменов

Input: `/gitlab-task-nikimix 1122`

```
### Issue / MR
- ID: #1122 (issue)
- Title: «[Checkout] Автоматические напоминания о брошенной корзине»
- Labels: Feature

### Domain
- Затронутые домены: checkout, notifications
- Источник: title prefix «[Checkout]» + упоминание напоминаний

### Описание задачи
В настройках магазина добавить вкладку напоминаний о брошенной корзине с привязкой к тарифным планам.

---

## Готово к запуску

```
git fetch origin
git checkout -b 1122-abandoned-cart-reminders <база>
```

```
Автоматические напоминания о брошенной корзине в настройках магазина с привязкой к тарифам. Затрагивает домены checkout и notifications. issue #1122 (https://gitlab.example.com/acme/web/-/issues/1122)
```

Commit-префикс: `<type>(checkout): #1122`
```

### MR

Input: `/gitlab-task-nikimix !42`

```
### Issue / MR
- ID: !42 (MR)
- Задача: #1301 (из `Closes #1301` в описании MR)
- Title: «Мигрировать PriceRangeFilter на composition api + ts»

### Domain
- Затронутые домены: catalog
- Источник: упоминание `PriceRangeFilter` (фильтры каталога)

---

## Готово к запуску

```
git fetch origin
git checkout -b 1301-price-filter-composition-api <база>
```

```
Мигрировать PriceRangeFilter.vue на composition api + typescript без изменения поведения. Домен catalog. MR !42
```

Commit-префикс: `<type>(catalog): #1301`
```
