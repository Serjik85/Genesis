# Обновление GCME только для Tkach: Raspberry Pi 5 / Python 3.13

Подготовлено 2026-12-12. Это инструкция для оператора, не выполненное развёртывание.
Nova, общие файлы на Pi и Genesis Core не обновляются. Основной roadmap A–F не меняется;
следующий этап разработки — **Civilization C**. Проверка на физическом Pi ещё нужна.

## Совместимость и состав

Устранены два блокера: требование Tkach `Python >=3.14` снижено до `>=3.13` с обновлением
его lockfile; Python-3.14-синтаксис `except A, B, C:` заменён на `except (A, B, C):`.
Ruff для Tkach закреплён на `py313`. SDK допускает Python >=3.12; GCME использует
стандартную библиотеку, без нативных PyPI-зависимостей, моделей и embeddings.

Frozen runtime-зависимости Tkach: httpx 0.29.0, python-dotenv 1.2.4, anyio 4.16.0,
certifi 2026.11.20, h11 0.16.0, httpcore 1.0.9, idna 3.22, typing-extensions 4.16.0.
Разрешение пакетов с хешами проверено для Linux aarch64 / Python 3.13, только wheels.
Это проверка доступности пакетов, не запуск на ARM. Python на Pi должен иметь sqlite3
и SSL; preflight проверяет их непосредственно на устройстве. Серверные зависимости
FastAPI/PostgreSQL/psycopg на Pi для этого обновления не нужны.

Сборщик включает только:

- `Genesis-Agents/Tkach/{tkach.py,pyproject.toml,uv.lock}` → корень release;
- `Genesis-Agents/{agent_runtime.py,agent_tools.py,gcme_runtime.py}` → `_runtime/`;
- `sdk/src/genesis_sdk/__init__.py` и все `sdk/src/genesis_sdk/memory/*.py`
  (включая `cognition.py`) → `_runtime/genesis_sdk/`;
- `tools/tkach_gcme_release.py` → `maintenance.py`; SHA-256 manifest всех этих файлов.

`.env`, memory.sqlite3, WAL/SHM, state.json, activity.jsonl, gcme-backups, Nova, Core,
миграции и `.venv` в пакет не попадают. Сборка не читает данные агентов.

На машине подготовки, из проверенного checkout с сохранёнными Git-изменениями:

```bash
uv run --frozen python tools/tkach_gcme_release.py build --output .local/tkach-gcme313
tar -czf .local/tkach-gcme313.tar.gz -C .local tkach-gcme313
sha256sum .local/tkach-gcme313.tar.gz
```

Передать архив на Pi вручную, сверить SHA-256 и распаковать в НОВЫЙ каталог releases
вне каталога данных Tkach. Не выполнять `git pull` поверх общей установки Nova/Core.
Не заменять существующую память содержимым release.

## Выполненные локальные проверки

На CPython **3.13.18 / Windows x86-64** выполнены GCME/Tkach-тесты с настоящим
временным PostgreSQL: **50 passed, 10 deselected**, 41.14 секунды. Фильтр исключал
Nova; один packaging-тест также попал под фильтр по прежнему имени, поэтому весь
packaging-набор проверен отдельно: **2 passed** (включая проверку изменённого manifest-файла).
Все 16 файлов release проверены хешами, а 14 Python-файлов — через AST для Python 3.13
и compile; offline-preflight в отдельном frozen Tkach-окружении прошёл
с реальными httpx/dotenv и SQLite 3.53.1, `tkach.py --help` завершился без запуска Agent.
Backup-тест включает committed WAL, историю исправлений, identity и working/intention.
ARM64 wheel-resolution выполнен с `--python-version 3.13`, `--python-platform
aarch64-unknown-linux-gnu`, `--only-binary :all:` и хешами frozen lockfile. Операции
на физическом Pi, его systemd unit и реальной памяти не выполнялись.

## Подготовка на Pi — без запуска агента

Ниже шаблон для системного systemd unit. Подставить реальные абсолютные пути и имя
unit; команды файлов выполнять от владельца Tkach. Пример не предназначен для запуска
без проверки путей. Для user unit использовать `systemctl --user` и соответствующий
каталог user drop-ins. При другом способе запуска сохранить/восстановить именно его
исходную команду и окружение. Не останавливать Nova или Genesis Core.

```bash
set -euo pipefail
umask 077
APP=/home/USER/Genesis-Agents/Tkach
RELEASE=/home/USER/tkach-releases/tkach-gcme313
BACKUP=/home/USER/tkach-backups/before-gcme313-UNIQUE
UNIT=tkach.service
OVERRIDE=/etc/systemd/system/$UNIT.d/90-tkach-gcme313.conf
test "$APP" != "$RELEASE"
test -f "$APP/tkach.py" && test -f "$APP/memory.sqlite3"
test ! -e "$BACKUP" && test ! -e "$OVERRIDE"
python3.13 --version
uv --version
uv sync --project "$RELEASE" --python 3.13 --frozen --no-dev
"$RELEASE/.venv/bin/python" "$RELEASE/maintenance.py" check --release "$RELEASE"
```

Preflight проверяет синтаксис всего комплекта, SHA-256, импорты и GCME на временной
синтетической SQLite. Он не создаёт Agent(), не читает `.env`, не обращается к API/LLM.
SDK берётся из release, а не из старой установки. Не копировать старый бинарный `.venv`
между Windows/ARM. Команды установки зависимостей выполняются только оператором.

## Остановка только Tkach, согласованная резервная копия

Следующие команды меняют состояние Pi: выполнять только при выбранном оператором
окне обновления. Убедиться, что этот unit — единственный процесс, пишущий в APP.

```bash
sudo systemctl stop "$UNIT"
! systemctl is-active --quiet "$UNIT"
test "$(systemctl show "$UNIT" -p MainPID --value)" = 0
"$RELEASE/.venv/bin/python" "$RELEASE/maintenance.py" backup --app "$APP" --output "$BACKUP"
sudo systemctl cat "$UNIT" > "$BACKUP/unit-before.txt"
"$RELEASE/.venv/bin/python" "$RELEASE/maintenance.py" check \
  --release "$RELEASE" --app "$APP" --baseline "$BACKUP"
```

Backup использует SQLite `Connection.backup`, включая committed WAL, а не копирование
одного main-файла. В snapshot входят все таблицы: ID, история/версии, identity/working,
намерения, курсор, pending_commands, import markers и метрики. Также сохраняются
существующие `.env`, state.json, activity.jsonl, gcme-backups, исходники/метаданные Tkach
и прежняя цель `_runtime`, если это symlink. При отсутствии memory.sqlite3 инструмент
отказывается создавать новую память. Snapshot и конфигурация приватные: не отправлять
в Git/чат. Существующий `_runtime` как обычный каталог требует отдельного ручного
архива; инструмент остановится вместо его замены.

Сравнение baseline проверяет ID и логический SHA-256 всех SQLite-таблиц, а также хеши
приватных файлов. Оно выполняется до старта нового клиента, иначе законные новые
воспоминания изменят хеш. Не менять токен, имя, provider/model, пути данных или `.env`.
Существующий Tkach уже должен работать в режиме GCME; старые источники повторно не
импортируются при сохранённом import marker. Не удалять WAL/SHM работающей базы.

## Переключение только Tkach

Убедиться, что пути не содержат пробелов, а `_runtime.next` и `tkach.py.next` свободны.
Рабочий `tkach.py` остаётся настоящим файлом внутри APP, поэтому ROOT и пути памяти
не перемещаются в release. Новая версия предпочитает APP/_runtime; Nova продолжает
использовать прежние общие helpers. Старый `.venv` и прежние releases сохраняются.

```bash
test ! -e "$APP/_runtime.next" && test ! -e "$APP/tkach.py.next"
ln -s "$RELEASE/_runtime" "$APP/_runtime.next"
mv -Tf "$APP/_runtime.next" "$APP/_runtime"
cp "$RELEASE/tkach.py" "$APP/tkach.py.next"
mv -Tf "$APP/tkach.py.next" "$APP/tkach.py"
sudo mkdir -p "$(dirname "$OVERRIDE")"
printf '[Service]\nWorkingDirectory=%s\nExecStart=\nExecStart=%s/.venv/bin/python -u %s/tkach.py --continuous\n' \
  "$APP" "$RELEASE" "$APP" | sudo tee "$OVERRIDE" >/dev/null
sudo systemctl daemon-reload
systemctl show "$UNIT" -p ExecStart --value
```

Проверить effective ExecStart: он должен указывать на новый interpreter и APP/tkach.py.
Если другие drop-ins его перекрывают — не запускать, сначала согласовать конфигурацию.
Environment/EnvironmentFile, User, права и ограничения исходного unit сохраняются.
Не использовать старый `uv run` из APP: старые pyproject/lock в APP не заменяются;
новый frozen env построен по release/pyproject.toml и release/uv.lock.

```bash
"$RELEASE/.venv/bin/python" "$RELEASE/maintenance.py" check \
  --release "$RELEASE" --app "$APP" --baseline "$BACKUP"
"$RELEASE/.venv/bin/python" "$APP/tkach.py" --help >/dev/null
sudo systemctl start "$UNIT"
systemctl is-active "$UNIT"
```

Оператор наблюдает несколько циклов: прежний ID/позиция и provider, сохранённые планы,
работа консолидации и отсутствие новых Traceback. Не публиковать приватные логи. После
старта допустимы новые записи/состояния и признаки обработки старых источников;
это нормальная работа GCME, а не reset. Платные live-запросы заранее не выполняются.

## Откат кода с сохранением новых воспоминаний

Формат SQLite остаётся version 1, семь категорий прежние. По умолчанию откатывается
только код/команда запуска; база и намерения, появившиеся после обновления, сохраняются.

```bash
sudo systemctl stop "$UNIT"
! systemctl is-active --quiet "$UNIT"
cp "$BACKUP/tkach.py" "$APP/tkach.py.next"
mv -Tf "$APP/tkach.py.next" "$APP/tkach.py"
OLD_RUNTIME=$("$RELEASE/.venv/bin/python" -c \
  'import json,sys; print(json.load(open(sys.argv[1]))["old_runtime"] or "")' "$BACKUP/backup.json")
if [ -n "$OLD_RUNTIME" ]; then
  ln -s "$OLD_RUNTIME" "$APP/_runtime.next"
  mv -Tf "$APP/_runtime.next" "$APP/_runtime"
else
  test -L "$APP/_runtime"
  test "$(readlink -f "$APP/_runtime")" = "$RELEASE/_runtime"
  unlink "$APP/_runtime"
fi
sudo rm -- "$OVERRIDE"
sudo systemctl daemon-reload
systemctl show "$UNIT" -p ExecStart --value
# Проверить восстановление исходной команды; затем:
sudo systemctl start "$UNIT"
```

Не восстанавливать snapshot поверх живой базы для обычного отката: это удалит новые
воспоминания и может вернуть устаревшие pending-команды. Snapshot предназначен для
отдельного аварийного восстановления остановленного агента с сохранением текущей базы
в карантин и сверкой уже совершённых действий с Core. Core при этом не откатывается.

Семантика SQLite backup и keyword-параметров сверена с первичным
[Python 3.13 sqlite3](https://docs.python.org/3.13/library/sqlite3.html) 2026-12-12.
