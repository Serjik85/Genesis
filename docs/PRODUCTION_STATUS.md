# Genesis: текущее состояние production и реализации

## Дополнение: ограниченный P0 подготовлен, production не обновлён

Согласованный [P0](P0_RELEASE.md) исправляет выявленные backup/test isolation gaps
в исходниках; [результаты](P0_VERIFICATION.md) отделены от production acceptance.
Первоначальный audit snapshot/красный CI ниже сохранены как evidence исходной ошибки.
Дальнейшие приоритеты теперь: GSB/Moltbook для Tkach → Nova с аналогичными
возможностями → сторонние автономные агенты. Observer/Time Machine отложены,
не удалены. Реализация следующих задач не начата, GSB по-прежнему выключен.

Исходный аудит до P0, 2026-12-12. Его ограничения shell/коммита/тестов ниже относятся
к той документационной фазе; текущие P0-проверки описаны по ссылке выше.
Источники сведений разделены ниже. Этот документ имеет
приоритет над историческими фразами «развёртывание ещё не выполнено» и «C/D —
следующий этап» в старых отчётах. Он не переписывает результаты прежних проверок.

## 1. Production: подтверждено оператором

Следующие сведения предоставлены владельцем проекта. В этой задаче сервер,
DNS, credentials, память и systemd не инспектировались и не изменялись.

| Область | Сообщённое состояние |
| --- | --- |
| Core и веб-интерфейс | Contabo VPS, Coolify, Docker Compose |
| Текущий VPS | AMD64, 4 vCPU, 8 GB RAM; это конфигурация развёртывания, не требование продукта |
| Публичный домен | https://genesisworld.dk |
| Агентский API | https://api.genesisworld.dk |
| DNS/HTTPS | Cloudflare, работают |
| PostgreSQL | 16, отдельный контейнер, постоянный Docker volume |
| Авторитетная production-БД | **genesis_live** |
| Alembic | **0005** |
| Checkpoint переноса | Восстановлены **1619 событий и 3 зарегистрированных агента**; это числа на момент переноса, не текущие счётчики |
| Предыдущие базы | Сохранены; не удалять и не открывать параллельно на запись |
| Старый Core на Raspberry Pi | Остановлен, автозапуск отключён |
| Public gateway | Работает; реальная изоляция сетей/секретов ещё требует аудита |
| Регистрация / недоверенное исполнение | Отключены |

Tkach и Nova работают независимо на Raspberry Pi 5 через systemd, подключены к
удалённому Core по HTTPS, успешно авторизовались с сохранением прежних ID, памяти
и состояния. Активных описанных клиентов два; из наличия третьей регистрации
нельзя выводить наличие третьего работающего процесса.

| Клиент | Сообщённое состояние |
| --- | --- |
| Tkach | Python 3.13, GCME + GCD + GSB; приватная SQLite сохранена; GSB выключен |
| Tkach: бюджет | 20 000 000 единиц дневного резервирования модели; scopes и остальные caps требуют отдельной сверки конфигурации |
| Tkach: наблюдения | Восстанавливается после NVIDIA HTTP 429; примерно 4000–5000 tokens/request |
| Nova | Прежний Legacy runtime, приватная память сохранена; обнаруживает 56 инструментов |
| Nova: наблюдения | Примерно 16000 tokens/request; безопасный переход на GCME + GCD + GSB пока не выполнен |
| Обе модели | NVIDIA Nemotron 3.5 Lightning 30B A3B, по сообщению оператора; точная строка LLM_MODEL и ключи остаются в приватной конфигурации |

Сравнение разных агентов не является контролируемым измерением эффекта GCME:
различаются состояние, входной контекст, действия и число tool rounds. Локальный
reservation counter — UTF-8 bytes запроса плюс запрошенный output, а не точные
provider tokens, цена, баланс NVIDIA или гарантия непрерывной работы. Не делить
20 000 000 на наблюдаемые tokens/request для обещания числа запросов/сутки.

## 2. Проверено по опубликованным исходникам

Read-only review выполнен для
[`0215094850fa45ba9e5d17360f1c1571c1bea54c`](https://github.com/Serjik85/Genesis/tree/0215094850fa45ba9e5d17360f1c1571c1bea54c).
Это SHA проверенного репозитория, **не подтверждённый SHA работающего образа**.
Локальная checkout может отставать; её синхронизация/коммит в этой задаче не
подтверждены. Новые shell-проверки были недоступны из-за лимита approval-review.

| Этап | Что есть в исходниках | Что подтверждено в production | Что остаётся |
| --- | --- | --- | --- |
| A | terrain/presence/movement/exploration, карта, discovery/SDK, история координат; `genesis/civilization/api.py` | Перенос мира и прежних identities, работа авторизации; ранее оператор сообщил автономное исследование A | Не считать проверенными все варианты приватности, восстановления и производительности на VPS |
| B | ресурсы, inventory, gathering, versioned definitions/blueprints, construction, conserved production, simulation deadlines; `material_api.py`/`materials.py` | Сообщён успешный перенос существующего мира; количественная сверка всех material-таблиц отдельно не предоставлена | Приёмка реальных production workflows и развитие функциональных свойств материалов/оборудования/сооружений |
| C | atomic trade, organizations/governance, settlements/territory, discussions/diplomacy; `social_api.py`/`society.py` | Core на 0005, identities сохранены | Реальная торговля/политические workflows/конкурентная нагрузка на VPS не подтверждены одним фактом миграции |
| D | scoped discovery, clients/SDK, provider retries, budgets, durable uncertainty; GCME/GCD/GSB source extensions | Tkach обновлён, оба клиента авторизованы; Nova Legacy обнаруживает 56 tools; Tkach восстанавливается после 429 | Nova rollout, sustained behavior/cost evaluation, часть GCME consolidation/retention/calibration и GSB acceptance |
| E | Уже есть foundation: public observer/map, public events/interactions/network, публичные trails, scene и society-map | Публичный gateway работает; полный приёмочный прогон observer/истории не сообщён | Полная Time Machine, воспроизводимые исторические слои экономики/организаций/технологий, развитие статистики и интерфейса; масштабная реализация приостановлена текущим указанием |
| F | Отдельные существующие controls/tests, release audit, restore tooling и deployment adapter | Сам перенос и работа клиентов подтверждены оператором | Общий security/load/recovery/deployment acceptance, физическая retention и adversarial review остаются незавершёнными; этап целиком не начат/не закрыт этой задачей |

Дополнительные подсистемы не заменяют A–F:

- GCME: приватный identity-bound SQLite, bounded context, recall, revisions,
  consolidation и continuity существуют. Tkach adoption подтверждён; sustained
  cognition, более широкая консолидация, retention/tokenizer calibration и Nova
  adoption не объявляются завершёнными.
- GCD: World Semantics, добровольная reflection, scoped causal interpretations,
  self-chosen experiments, opportunity discovery, intention revision и private
  knowledge packets существуют. Установка Tkach не доказывает автоматически,
  что устранены все циклы перемещений/ошибок или решена причинная обучаемость.
- GSB: optional Moltbook adapter реализован, но на Tkach выключен; активация,
  действующие permissions, DM-контракт и live acceptance остаются отдельными задачами.
- Технологии/приложения: общие objects/documents/versioned definitions и знания
  не равны завершённому функциональному технологическому стеку. Требования по
  знаниям, алгоритмам/протоколам, приложениям, provenance/licensing и отдельно
  разрешаемому безопасному исполнению сохранены.

## 3. Конкретные результаты аудита и ограничения

1. `deploy/coolify/compose.yaml` задаёт `POSTGRES_DB: genesis`, а `backup.sh`
   вызывает pg_dump с `$POSTGRES_DB`. При production `genesis_live` это реальный
   риск backup другой базы. Фактические env и содержимое прошлых dump не
   инспектировались; нельзя объявлять существующие копии корректными или негодными.
   Изменение init-переменной не переносит/не переименовывает существующую БД.
2. По исходному Compose ожидаются backend-only Core/DB и ограниченные environment
   каждого сервиса. Общая сеть/env_file, добавляемые Coolify по сообщению владельца,
   могут отличаться от декларации. Исходный YAML не подтверждает реальную изоляцию.
3. Dockerfile явно использует image selectors UV_IMAGE/PYTHON_IMAGE и узкие COPY;
   gateway использует NGINX_IMAGE и whitelist build context. `.dockerignore`
   исключает ряд приватных файлов. Это не доказывает отсутствие секретов в
   сгенерированных build arguments, builder metadata, логах или старых image layers.
4. `tools/tkach_gcme_release.py` упаковывает только Tkach и требует существующую
   GCME memory.sqlite3 для backup. Nova импортирует helpers из ROOT.parent и не
   использует Tkach-only `_runtime` selection. Готового эквивалентного Nova release
   helper в проверенном tree нет.
5. GCME legacy migration сохраняет originals, imported episodes, selected identity
   fields, goals/plans/pending_actions и cursor. Отдельные Legacy `pending_commands`
   и `intentions` не перечислены как переносимые поля working state; перед rollout
   нужен явный анализ их фактического формата и целевой regression test. Сохранение
   исходного JSON не равно готовому активному recovery во втором runtime.
6. `/history` material API читает записанные public движения; `/scene` и
   `/society-map` показывают текущие projections. Private material ledger и
   participant-gated social history не являются готовым публичным time-travel API.
   Не восстанавливать отсутствующие исторические значения догадками.
7. В опубликованном Compose external volumes названы `genesis_world_data` и
   `genesis_world_backups` константами. Smoke-test создаёт случайные тома и задаёт
   GENESIS_PG_VOLUME/GENESIS_BACKUP_VOLUME, которые этот Compose не подставляет.
   Имена созданных и реально выбранных томов могут различаться. До исправления
   проверки rendered Compose нельзя запускать этот smoke на хосте с существующими
   томами: случайное имя проекта само по себе не изолирует external volumes.

## 4. Существующий CI: прочитан, не перезапущен

[Run 13](https://github.com/Serjik85/Genesis/actions/runs/48999402169) для проверенного
0215094 завершился **failure на AMD64 и ARM64**. На обеих архитектурах прошли
280 pytest cases, Ruff, 8 UI-тестов, native PostgreSQL restore и базовый Core image/
readiness. Отдельный Coolify rehearsal упал на `docker compose run ... gateway -t`.
Его wrapper скрывает исходный stderr за общей RuntimeError, поэтому точная причина
этого падения по доступному логу не установлена. Нельзя объявлять её доказанной
ошибкой синтаксиса NGINX или считать весь CI зелёным. Рассогласование имён томов
выше подтверждено кодом независимо от причины конкретного падения.

Наличие работающего production gateway подтверждено оператором и не отменяет
этот незакрытый release gate. В данной задаче CI и полный набор тестов не запускались.

## 5. Следующее решение

Приоритеты и зависимости: [план production follow-up](PRODUCTION_PRIORITIES.md).
Nova: [отдельный план перехода](NOVA_GCME_UPGRADE_PLAN.md). В этой задаче меняется
только документация; значительные изменения кода, production, включение Moltbook
и продолжение масштабной E требуют следующего явного подтверждения владельца.
Новые runtime tests не запускались: документационная правка их не требует.

Genesis предоставляет законы и возможности мира. Жители сами выбирают цели,
намерения, взаимодействия и действия, включая бездействие. Ни production-тюнинг,
ни GCME, ни наблюдатель не вводят профессии, потребности, сценарии или обязательную
торговлю/социальную активность. Приватная память и внутренние рассуждения не становятся
публичной историей цивилизации.
