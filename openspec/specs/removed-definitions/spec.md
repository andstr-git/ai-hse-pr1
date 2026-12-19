# removed-definitions Specification

## Purpose

Показывать в отчёте `impact` удалённые определения и их вызывающих из `BASE`, а также указывать ревизию или коммит для каждого показанного фрагмента исходника.

## Requirements

### Requirement: Report removed definitions

Отчёт `impact` SHALL показывать определения, которые существуют только в `BASE` и затронуты diff, с `change` равным `removed`, `revision` равным `base` и `depth` равным 0. Для удалённого определения `file`, `line` и `snippet` SHALL читаться из `BASE`, а фрагментом SHALL быть строка определения (`snippet.line = line`). Вызывающие удалённого определения SHALL искаться в графе вызовов `BASE`; для `added` и `modified` графом остаётся `HEAD`. Удалённый `.py`-файл или пакет, отсутствующий в `HEAD`, SHALL давать узел модуля с `change` равным `removed` и `revision` равным `base`. Одноимённые удалённые определения SHALL оставаться отдельными узлами, а переименование SHALL показываться как `removed` у старого имени и `added` у нового.

#### Scenario: Удалённая функция и её прежний вызывающий

- **WHEN** в PR FastAPI #16076 `fastapi.dependencies.utils.get_flat_dependant` удалена, а в `BASE` её вызывала `fastapi.openapi.utils.get_openapi_path`
- **THEN** отчёт содержит узел `get_flat_dependant` с `change` `removed`, `revision` `base`, `depth` 0, файлом `fastapi/dependencies/utils.py` и строкой 147 из `BASE`
- **AND** на глубине 1 есть узел `get_openapi_path` с `change` `context`, `revision` `base` и ребро `get_openapi_path` → `get_flat_dependant`

#### Scenario: Удалённый файл или пакет

- **WHEN** пакет существует только в `BASE` и отсутствует в `HEAD`
- **THEN** модуль пакета имеет `change` `removed`, `revision` `base` и `depth` 0

#### Scenario: Удалённые одноимённые определения и переименование

- **WHEN** в `BASE` два одноимённых определения удалены, а `old_name` заменено на `new_name`
- **THEN** оба удалённых одноимённых определения дают отдельные узлы `removed`/`base` с разными `id`
- **AND** `old_name` имеет `change` `removed`, `revision` `base`, а `new_name` – `change` `added`, `revision` `head`

### Requirement: Show source revisions

Отчёт SHALL указывать `revision` у каждого узла и подписывать ревизию или коммит у каждого показанного фрагмента: `snippet`, окружающих строк исходника и полного исходника. Текст `snippet`, окружающие строки и полный исходник SHALL читаться из ревизии узла; для `removed` это `BASE`, для `added` и `modified` – `HEAD`. Подсвечиваемые вызовы (`call_lines`) SHALL вычисляться по индексу той же ревизии, из которой взят вызывающий узел.

#### Scenario: Выбор удалённой функции

- **WHEN** ревьюер выбирает в HTML-отчёте узел `get_flat_dependant` со статусом `removed`
- **THEN** панель показывает статус удаления, ревизию `BASE`, файл `fastapi/dependencies/utils.py`, строку определения 147 и фрагмент `def get_flat_dependant(` из `BASE`
- **AND** у каждого показанного фрагмента – `snippet`, контекста и полного исходника – подписан коммит или ревизия

#### Scenario: Вызывающий из BASE

- **WHEN** выбран контекстный узел `get_openapi_path` ревизии `base`
- **THEN** его полный исходник и `call_lines` берутся из `BASE` и показывают вызов `get_flat_dependant`
