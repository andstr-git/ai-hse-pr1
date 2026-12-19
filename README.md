# repo-map

Индекс Python-репозитория на Tree-sitter: определения, imports, вызовы и пять запросов к приближенному call graph. Разработанный CLI-инструмент `repo-map` позволяет агенту спрашивать "где определен символ", "кто вызывает функцию", "есть ли путь вызовов" – вместо чтения всего репозитория.

## Запуск

```bash
uv sync
uv run repo-map --help
```

Для примеров ниже нужен клон FastAPI рядом с решением:

```bash
git clone https://github.com/fastapi/fastapi.git ../fastapi
git -C ../fastapi checkout 95f8322
```

## Запросы

```bash
uv run repo-map definition fastapi.FastAPI --root ../fastapi/fastapi
uv run repo-map references fastapi.FastAPI --root ../fastapi/fastapi
uv run repo-map callers fastapi.openapi.utils.get_openapi --root ../fastapi/fastapi
uv run repo-map callees fastapi.applications.FastAPI.openapi --root ../fastapi/fastapi
uv run repo-map path fastapi.applications.FastAPI.openapi fastapi.openapi.utils.get_openapi_path --root ../fastapi/fastapi
```

`definition fastapi.FastAPI` ищет определение имени `fastapi.FastAPI`. В исходнике в `fastapi/__init__.py` написан только импорт библиотеки `from .applications import FastAPI`, а настоящий класс описан в другом файле (`fastapi/applications.py`), который и позволяет найти команда.

`references fastapi.FastAPI` находит все места, где на символ так или иначе ссылаются (например, импорты, вызовы функций: явные `FastAPI()` или через super-классы и декораторы)

`callers fastapi.openapi.utils.get_openapi` отвечает "кто вызывает функцию": возвращает список символов, внутри которых обнаружен разрешенный вызов. Полезно проверить перед изменением сигнатуры функции.

`callees fastapi.applications.FastAPI.openapi` показывает, из чего состоит функция: внутренние вызовы (здесь – `fastapi.openapi.utils.get_openapi`), внешние (`external`) и неразрешенные (`unresolved`) с причиной, почему разбор не смог определить цель.

`path fastapi.applications.FastAPI.openapi fastapi.openapi.utils.get_openapi_path` ищет кратчайший путь вызовов между двумя символами: `openapi -> get_openapi -> get_openapi_path`; если пути нет, отвечает `path: null`.

## Формат JSON

Выводится один JSON-объект в stdout с полями как в условии. Дополнения: в `references` кроме `import` и `call` может выводиться `other` – использования в списке super-классов и в декораторах. В `callees` причины unresolved те же, что в условии: `local variable`, `dynamic receiver`, `not defined in class`, `unknown name`.

## Отчёты impact

Команды запускаются из корня репозитория при наличии клона FastAPI в `../fastapi`:

```bash
# PR #14463 (исправление генерации схемы OpenAPI измененем определений и вызывающих)
uv run repo-map impact --root ../fastapi/fastapi \
  --base 6ab68c62b86c5d222659a37cb2abbd4a52136a94 \
  --head 08dad5c69fbeac83616226b4d56b6c79b8683767 \
  --html impact.html

# PR #16076 (удаление определения функции get_flat_dependant и её вызывающих из BASE)
uv run repo-map impact --root ../fastapi/fastapi \
  --base 87095aa581bdd0439c68ac0ec8744f1cb6e0b8df \
  --head 7bcb78d10d818b05791a34b41d6e84f0e8871013 \
  --html impact-removed.html

# PR #16739 (кейс для защиты с исправлением очистки зависимостей оператора yield)
uv run repo-map impact --root ../fastapi/fastapi \
  --base 7030191986461b9e5192d29489a05f15f7f79707 \
  --head 5f4f9c197654e22c39456bd9c3928069d54c0c41 \
  --html impact-pr16739.html
```

### Скриншоты HTML, сгенерированных инструментом:

<img width="1252" height="567" alt="изображение" src="https://github.com/user-attachments/assets/9249abff-749b-4858-8a80-5565ecd865c2" />

<img width="1252" height="922" alt="изображение" src="https://github.com/user-attachments/assets/9c56f889-675b-4fc8-8fc8-9da12aca4150" />

<img width="1245" height="883" alt="изображение" src="https://github.com/user-attachments/assets/c813f2e0-b2cc-4c93-93be-49ea27ea3642" />


### Кейс для защиты: PR #16739

[PR #16739](https://github.com/fastapi/fastapi/pull/16739) — «Fix async yield dependency cleanup on cancellation».

- BASE: `7030191986461b9e5192d29489a05f15f7f79707`
- HEAD: `5f4f9c197654e22c39456bd9c3928069d54c0c41`
- Diff затрагивает функции в двух `.py`-файлах пакета `fastapi/`: добавляет `fastapi.concurrency._asynccontextmanager_with_shielded_exit` и меняет `fastapi.dependencies.utils._solve_generator` и `fastapi.dependencies.utils.solve_dependencies`.
- Карта находит вызовы изменённого `solve_dependencies` за пределами diff: `fastapi.routing.get_request_handler.app` и `fastapi.routing.get_websocket_app.app` на глубине 1, а также цепочку `fastapi.routing._FrontendRouteGroup.handle` → `fastapi.routing._FrontendRouteGroup._solve_dependencies` → `solve_dependencies` на глубине 2.

На ревью я бы проверил сохранение очистки async yield-зависимостей при отмене: что `cleanup_scope.shield` включает защиту только на выходе из зависимости, не подавляет отмену снаружи, соблюдает LIFO-порядок очистки и одинаково работает для HTTP, WebSocket и mounted sub-app вызовов, найденных по карте.

## Проверки

```bash
uv run pytest -q
uv run pytest -q -rs checks/test_impact.py -k 'not part1'
uv run ruff check .
uv run ruff format --check .
```
