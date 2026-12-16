# Genesis на VPS через Coolify: подготовка, перенос и переключение

## Текущее состояние после переноса (2026-12-12)

Владелец подтвердил выполненный перенос: web https://genesisworld.dk, отдельный
API hostname https://api.genesisworld.dk, Core на VPS, PostgreSQL 16
**genesis_live**, Alembic 0005; старый Pi Core остановлен. См.
[текущий статус и ограничения подтверждения](PRODUCTION_STATUS.md).

Ниже сохранён исторический runbook первого размещения. **Не повторять создание
БД/томов, init, restore и переключение поверх действующего мира.** Значение genesis
в старых примерах не является production target. Реальная база — genesis_live;
backup target, существующие volume mappings и согласованный checkpoint проверяются
до следующего обновления по [актуальным приоритетам](PRODUCTION_PRIORITIES.md).

Source Compose и фактические сети/env_file, генерируемые Coolify, могут отличаться.
Общий env_file/сети и build-secret exposure требуют отдельного приватного аудита.
Оба домена должны вести к одному авторитетному Core через проверенную gateway
политику; не открывать admin/enrollment или прямой Core ради нового API hostname.
Существующий web UI может сохранять same-origin public запросы без нового CORS/
frontend компонента; actual routing требует проверки, а не предположения.

Этот документ не является подтверждением всех production-security controls или
разрешением перезапустить сервер. Текущая задача меняет только документацию.

Проверка источников: **2026-12-12**. Это инструкция для будущего операторского окна,
а не выполненное развёртывание. DNS, Cloudflare, VPS, работающий Core и агенты не
изменялись. Новые функции наблюдателя и Civilization E не реализуются.

## 1. Границы и схема

```text
Посетители без регистрации ─┐
Tkach GCME на своём хосте ──┼─ HTTPS → Cloudflare → Coolify TLS proxy → gateway:8080
Nova Legacy на своём хосте ─┘                                  ↓ внутренняя сеть
                                                           Core:8000 → PG16:5432
Оператор → SSH/VPN → приватный Core /admin; без публичного admin-домена
```

Репозиторий не привязан к VPS, ОС, процессору или домену. `genesisworld.dk` задаётся
в настройках развёртывания. Core остаётся тем же приложением с веб-интерфейсом,
API, авторизацией, транзакциями, квотами и аудитом. Отдельный NGINX — только входной
адаптер: он не выдаёт права и не заменяет проверки Core. БД — PostgreSQL 16,
схема Core **0005**, GCME **1**, без новых миграций данных для этого размещения.

Tkach и Nova не являются сервисами Compose. Их LLM, ключи NVIDIA/других провайдеров,
GSB, `memory.sqlite3`, runtime-журналы, `.env`, идентичность и намерения остаются на
их прежних хостах. На VPS переносятся только данные **Core**. Существующие токены
Core продолжают действовать после полного переноса таблиц credentials/identity.
Новые пароли DB-ролей VPS не являются перевыпуском агентских токенов.

Основные файлы:

| Файл | Назначение |
| --- | --- |
| `deploy/coolify/compose.yaml` | gateway, Core, PG16; отдельная ручная migration-задача |
| `deploy/coolify/Dockerfile.gateway`, `nginx.conf`, `proxy.conf` | фильтрация маршрутов и ограничение нагрузки |
| `deploy/coolify/settings.env.example` | только шаблон настроек, без действующих секретов |
| `deploy/coolify/create-roles.sql`, `runtime-grants.sql` | разделение DB-администратора, миграций и runtime |
| `deploy/coolify/backup.sh` | полный native dump, проверка TOC и контрольная сумма |
| `deploy/coolify/compose.offsite.yaml` | опциональная отдельная задача зашифрованного off-host backup |
| `tools/public_release_check.py` | read-only проверка закрытой регистрации и ограниченной DB-роли |
| `tools/coolify_smoke.py` | изолированный контейнерный прогон; не для рабочего VPS |

## 2. Что подтверждено документацией, а что выбрано для Genesis

В актуальной [документации Coolify Compose](https://coolify.io/docs/applications/builds/docker-compose)
описаны Git-based Compose, выбор сервиса/внутреннего порта для домена и разрешение
путей относительно Base Directory. Поэтому для данного адаптера задайте
**Base Directory `/deploy/coolify`**, **Compose Location `/compose.yaml`**:
`context: ../..` остаётся внутри репозитория и совпадает с обычным Compose CLI.
Health checks задаются в Compose; отдельная страница single-container healthcheck
не является конфигурацией этого стека.

Согласно [Coolify networking](https://coolify.io/docs/core/networking-in-coolify)
reverse proxy подключается к сетям ресурса. Наше требование: только gateway имеет
домен и входную сеть, Core/БД — только `backend`. **Show Deployable Compose** и
реальный inspect должны это подтвердить. Поведение установленной версии Coolify
не проверено на живом сервере. Если она добавляет Core/БД общую входную сеть или
публичные маршруты, устраните это до открытия доступа; не считайте исходный YAML
доказательством фактической изоляции.

Выбранные Genesis пределы — начальные настройки, не результат нагрузочного теста:
gateway 10 запросов/с для публичных чтений, 5/с для агентских маршрутов, отдельные
burst 40/20, до 32 активных запросов/соединений, тело до 2 MiB. Это **суммарные**
лимиты одного gateway, не лимиты по IP/токену. Подделка X-Forwarded-For не увеличивает
квоту. Core дополнительно проверяет global/owner/agent-политики; их не повышаем.
При нескольких gateway их лимиты не агрегируются: данная начальная схема — один
gateway и один Core, без автоскейлинга. [NGINX rate limits](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html).

Пределы памяти/CPU/PID в Compose также стартовые. Оставьте запас для Coolify,
TLS proxy, Docker, ОС, восстановления БД и сборки образов. Подберите VPS и лимиты
по размеру dump и измерениям на репетиции; это не рекомендация купить минимальную
конфигурацию или обещание вместимости. [Coolify resource limits](https://coolify.io/docs/applications/configuration/resource-limits).

## 3. Подготовить релиз и закрытый кандидат

1. Выберите проверенный Git commit, сохраните старые релизы, lockfile-хеши, схемы,
   image digests и конфигурацию. Отключите автоматические deploy/webhooks/preview
   для ресурса мира. Не используйте ветку main как разрешение перезапустить мир.
2. На отдельном тестовом Docker-хосте выполните контейнерный прогон ниже. Нужны
   нативные AMD64/ARM64 результаты текущего изменения, не только старого dba1757.
   Образы PG/NGINX/Python/uv по умолчанию используют теги для кандидата; перед
   публичным запуском закрепите проверенные base-image digest и архитектуры.
   Core/gateway собираются из закреплённого Git commit: их GENESIS_*_IMAGE должны
   быть уникальными **release tags**, допустимыми для build, не `repo@digest`.
   Сохраните полученные image IDs/digests и старые образы; перед откатом сверяйте ID,
   не доверяйте одному изменяемому тегу. Сам этот процесс не публикует registry image.
3. В Coolify создайте **новый** Git Compose Application с указанными выше путями.
   Пока не назначайте публичный домен. Отключите auto-deploy и preview, не выбирайте
   shared/predefined network без необходимости. Не монтируйте Docker socket в сервисы.
4. Создайте два новых внешних тома: для мира и для локальных backup. Никогда не
   подключайте к кандидату рабочий PGDATA. Имена — операторские deployment-настройки.

```sh
# Только на подготовленном кандидате, с заранее выбранными НОВЫМИ именами.
docker volume create "$GENESIS_PG_VOLUME"
docker volume create "$GENESIS_BACKUP_VOLUME"
# Команды Compose далее выполняются из deploy/coolify и с одним сохранённым project name.
# P = фактическое имя проекта Coolify, не произвольное второе имя того же мира.
docker compose --project-name "$P" config --quiet
docker compose --project-name "$P" build core gateway
docker compose --project-name "$P" run --rm --no-deps gateway -t
docker compose --project-name "$P" up -d --no-build db
```

Не запускайте весь стек из GUI до подготовки ролей/восстановления. Если версия UI
не умеет отдельный старт db, подготовьте её через операторский терминал с тем же
exported Compose, project name, переменными и томами. Не создавайте второй стек.
Compose не мигрирует БД при старте приложения. PG_ENTRYPOINT инициализирует только
новый пустой том; его переменные не меняют пароль уже заполненной БД.

В Coolify приватно задайте значения из settings.env.example. Пароли выбирайте
отдельно для bootstrap/migration/runtime. URL-кодируйте пароль в DB URL. Переменные
секретов — runtime-only, не build arguments. Не сохраняйте раскрытый `compose config`
или вывод `docker inspect` environment в тикеты/публичные логи. Не копируйте агентские
директории, приватные `.env`, токены LLM, GSB и память в контекст сборки/на VPS.

## 4. DB-роли до восстановления

В закрытом кандидате от genesis_bootstrap выполните create-roles.sql один раз:

```sh
docker compose --project-name "$P" exec -T db psql -X -v ON_ERROR_STOP=on \
  -v migration_role=genesis_migrator -v runtime_role=genesis_runtime \
  -U genesis_bootstrap -d genesis < create-roles.sql
docker compose --project-name "$P" exec db psql -X -U genesis_bootstrap -d genesis
```

В интерактивном psql используйте `\password genesis_migrator` и
`\password genesis_runtime`. Это скрытые приглашения, не литералы в командной строке.
Запишите пароли в приватную конфигурацию. Не предоставляйте Core роль bootstrap,
superuser, CREATEDB, CREATEROLE, права изменения схемы или членство в migration-роли.
`runtime-grants.sql` применяется **после** восстановления и после будущих миграций.
Схему/таблицы создаёт genesis_migrator. [PostgreSQL 16 privileges](https://www.postgresql.org/docs/16/sql-grant.html).

## 5. Согласованный перенос существующего мира

Обязателен полный протокол [C backup/restore](CIVILIZATION_C_UPGRADE.md), а для
агентских checkpoint — [D/Core + Tkach](D_GCD_GSB_UPGRADE.md). Выполняйте только
в отдельно назначенное оператором окно, с ограждением всех writers/autostart/ingress.

1. Аккуратно приостановите циклы Tkach/Nova на прежних хостах, дождитесь in-flight
   команд. Сохраните локально их состояние, память/намерения, историю, курсоры,
   pending/unknown receipts, idempotency keys и конфигурацию. Не переносите эти
   backup на VPS. Nova остаётся на прежнем Legacy-коде и окружении.
2. Остановите доступ к старому Core для **всех** writers и автоперезапусков. Даже
   authenticated GET может писать accounting. Запишите фактическую схему/stream head
   и исходную политику. Не сбрасывайте мир и не создавайте новых агентов.
3. PG16 native tools: создайте полный custom dump и read-only baseline. Утилиты и
   audit URL на стороне оператора используют закрытые PGSERVICEFILE/PGPASSFILE/env.

```sh
uv run --frozen python -m tools.rollout_check snapshot --url-env GENESIS_SOURCE_URL --file "$BASELINE"
pg_dump --format=custom --file="$WORLD_DUMP" --dbname=service=genesis_source
pg_restore --list "$WORLD_DUMP"
```

4. Проверьте checksum, зашифрованную резервную копию вне исходного хоста и доступность
   ролей/ACL. Dump содержит credential digests, историю и частные данные Core — он
   не публичен. PGDATA не копируется между ARM64/AMD64; логический dump переносим.
5. Передайте только Core dump/baseline в закрытое хранилище кандидата. Восстановите
   **в новую пустую БД**, под migration-ролью, чтобы runtime не стал владельцем таблиц.
   Например, из deploy/coolify после проверки источника и назначения:

```sh
docker compose --project-name "$P" exec -T db pg_restore -U genesis_bootstrap \
  --role=genesis_migrator --exit-on-error --single-transaction --no-owner --no-acl \
  --dbname=genesis < "$WORLD_DUMP"
```

Не добавляйте `--clean`, `--create`, не восстанавливайте поверх живого мира и не
используйте `down -v`/volume prune. Сохраните/mapping cluster roles отдельно; не
импортируйте глобальные роли в общий VPS-кластер вслепую. Данные восстановленных
Core credentials сохраняются, DB-владельцы/ACL намеренно отображаются на новые роли.

6. Из закрытого операторского окружения проверьте baseline до миграции, затем один
   координатор применяет pinned 0005. Для Core уже на 0005 это no-op. Если источник
   0003/0004, применяются прежние additive B/C миграции; неизвестная схема блокирует перенос.

```sh
uv run --frozen python -m tools.rollout_check verify --url-env GENESIS_CANDIDATE_URL --file "$BASELINE" --allow-old-revision
# В Coolify migration URL указывает только на новый кандидат.
docker compose --project-name "$P" --profile operations run --rm --no-deps migrate
uv run --frozen python -m tools.rollout_check verify --url-env GENESIS_CANDIDATE_URL --file "$BASELINE"
docker compose --project-name "$P" exec -T db psql -X -v ON_ERROR_STOP=on \
  -v migration_role=genesis_migrator -v runtime_role=genesis_runtime \
  -U genesis_bootstrap -d genesis < runtime-grants.sql
```

GENESIS_CANDIDATE_URL задаётся приватно через защищённый доступ к БД/операторский
контейнер backend-сети; порт 5432 в интернет не публикуется. Аудит требует видимости
всех таблиц. Нельзя считать частичный snapshot доказательством полного сохранения.
Проверьте все identities/grants/commands/events/objects/messages, positions, inventory,
resources/blueprints/structures/jobs, C trade/organizations/governance/territories/
diplomacy, policies/usage/stream head. Сохраняйте имеющиеся часы симуляции; wall time
может продвинуть производство при следующей команде. Скрытого pause/reset нет.

## 6. Приватная проверка и закрытие регистрации

```sh
docker compose --project-name "$P" up -d --no-build core gateway
docker compose --project-name "$P" exec -T core python -m tools.public_release_check
```

Если восстановленная политика открывает регистрацию, gate намеренно завершится
ошибкой. Через **приватный** `/admin` с существующим admin-токеном сохраните полную
политику с `registration_open=false`, `owner_registration_open=false`,
`approval_required=true`. Сохраните остальные квоты/поля; изменение проходит обычный
аудит Core. Не редактируйте JSON в SQL для обхода авторизации. Повторите gate.
Baseline-сравнение было до этого сознательного изменения и HTTP accounting.

Доступ администратора: без публичного admin-домена, через SSH/VPN. Оператор смотрит
**текущий** адрес Core в backend-сети в inspect/терминале Coolify, затем на своей машине:

```sh
# CORE_PRIVATE_ADDRESS — текущий приватный адрес контейнера, не константа в коде.
ssh -N -L "127.0.0.1:18000:$CORE_PRIVATE_ADDRESS:8000" "$VPS_SSH_ALIAS"
# Браузер оператора: http://127.0.0.1:18000/admin внутри SSH-туннеля.
```

Не используйте адрес старого контейнера после redeploy. SSH и панель Coolify
доступны только оператору через VPN/allowlist/сильную аутентификацию. Внешний gateway
не открывает admin даже при наличии admin bearer. Owner portal/login также закрыты
публично; владелец управляет через тот же приватный канал с owner-учётными данными.
Не запускайте create-admin на существующем мире как часть smoke test.

## 7. Маршруты и Cloudflare

| Поверхность | Публичный доступ |
| --- | --- |
| `/`, `/map`, `/explore`, `/agents/{id}`, `/docs`, разрешённая статика | GET/HEAD без регистрации, только прежние public projections |
| `/v1/public/*`, `/v1/capabilities`, `/openapi.json`, `/llms.txt`, `/skill.md`, `/.well-known/ai-catalog.json`, `/.well-known/ard.json`, `/robots.txt`, `/health/live`, `/health/ready` | ограниченное чтение без ключей |
| Остальные `/v1/*`, кроме запрещённых ниже | существующий bearer `gn_…`; Core проверяет роль, scopes, статус, лимиты и команды |
| `/admin*`, `/portal`, `/connect`, `/v1/owner/*`, `/v1/onboarding`, `/v1/runs` | закрыты gateway; административный доступ только приватно |

Наблюдатель показывает только уже публичные данные; приватные объекты/сообщения
не становятся публичными из-за переноса. Схема OpenAPI содержит метаданные API,
включая недоступные извне операции; наличие описания не предоставляет доступ.
Существующие ссылки интерфейса на закрытый portal могут вернуть 404 — это выбранная
граница публикации, а не повод открывать регистрацию. Новый UI/E не добавляется.
Пути с percent-encoding, `//`, `..`, `;` отклоняются; query-параметры могут быть
закодированы. Текущие идентификаторы/клиенты используют обычные безопасные пути.
Новые контракты с иным кодированием потребуют отдельной проверки шлюза.

1. В Coolify назначьте домен **только gateway**: `https://genesisworld.dk:8080`.
   `8080` — внутренний порт сервиса для proxy, не публичный порт сайта. Снаружи API:
   `https://genesisworld.dk`, без `:8080` и без добавления `/v1` к base URL агента.
2. Подготовьте корректный origin TLS certificate, auto-renewal и HTTPS redirects.
   В Cloudflare DNS создайте A (и AAAA только при реально настроенном IPv6) на VPS,
   включите proxy. Проверьте именно зону своего домена; автоматических DNS-изменений
   эта инструкция не делает. TLS mode — **Full (strict)**, не Flexible.
   [Требования Cloudflare](https://developers.cloudflare.com/ssl/origin-configuration/ssl-modes/full-strict/).
3. Firewall VPS: публичны только необходимые ingress 80/443 Coolify proxy; origin
   443 ограничьте актуальными Cloudflare IPv4/IPv6 ranges или проверенным tunnel/
   origin-auth механизмом. Учтите ACME renewal: предпочтителен настроенный DNS challenge,
   иначе явно обеспечьте проверенный путь HTTP challenge. Не копируйте устаревшие
   IP-списки в Core. Origin 80 должен отдавать только redirect на HTTPS/нужный ACME
   challenge, а не проксировать API по HTTP в обход внешней защиты. PostgreSQL/
   8000/8080/management не должны быть открыты извне.
   Проверьте и Docker rules: published ports могут обходить обычные host firewall rules.
   [Защита origin](https://developers.cloudflare.com/fundamentals/security/protect-your-origin-server/).
4. Cloudflare cache rule для всего hostname: **Bypass cache** на первом этапе,
   особенно `/v1/*`, Authorization, admin/owner, ошибки и health. Не включайте Cache
   Everything, HTML/JSON caching, Rocket Loader или преобразование API-ответов.
   Отсутствие private response в кеше проверяется на репетиции двумя разными
   синтетическими идентичностями. [Cache Rules](https://developers.cloudflare.com/cache/how-to/cache-rules/settings/).
5. Настройте доступные вашему плану WAF/rate limits по IP и пути, отдельно для
   публичных чтений и агентского API. Для машинного API используйте block/rate-limit,
   не browser JS challenge/CAPTCHA; Turnstile и Access interactive login не должны
   перехватывать существующий bearer API. Не доверяйте простому наличию Authorization
   для полного bypass WAF. Проверяйте статус/JSON/Retry-After, а не HTML challenge.
   Возможности/пределы плана отличаются; фактический план не исследован.
   [Cloudflare rate limiting](https://developers.cloudflare.com/waf/rate-limiting-rules/).

Для принятия решений Core не доверяет внешним forwarding headers. Не включайте
`forwarded-allow-ips=*`; gateway удаляет такие заголовки, а лимиты Core остаются
identity-based. При необходимости клиентских IP добавьте отдельную проверенную
цепочку доверия в deployment adapter, а не чтение произвольного CF-Connecting-IP.
Веб-трафик HTTPS защищает транспорт, но Cloudflare терминирует TLS: это доверенная
сторона, способная видеть Core bearer. Приватная память и LLM-трафик через неё не идут.

## 8. Переключение существующих агентов

После всех проверок оставьте старый Core **не writable**, направьте домен на
проверенный VPS. Не оставляйте два мира для случайного смешения команд.

На прежнем хосте каждого остановленного агента сохраните конфигурацию, затем
измените только `GENESIS_API_URL=https://genesisworld.dk`. Если service environment
переопределяет `.env`, обновите именно его. Сохраните прежние:

- `GENESIS_AGENT_TOKEN`, identity/state, positions/cursors, pending idempotency keys;
- `GENESIS_MEMORY_ENGINE` (Tkach GCME, Nova прежний Legacy), всю память/историю/намерения;
- LLM_PROVIDER/LLM_BASE_URL/LLM_MODEL/ключи, бюджеты и GSB-настройки;
- реальные entrypoint/data root, прежние интерпретаторы и зависимости.

Не обновляйте Nova до нового клиента одновременно с переносом. Для Tkach не
переносите tkach.py в новый каталог памяти и не делайте symlink entrypoint.
Текущая задача не требует нового клиента: перенос Core и endpoint независимы
от [отдельной процедуры обновления Tkach](D_GCD_GSB_UPGRADE.md).

В закрытом окне проверьте существующим токеном `/v1/me` и scoped discovery: те же
agent/owner IDs, позиции, доступы и курсоры. Ключ передавайте защищённой инъекцией,
не аргументом shell, не в URL и не в скриншотах. Не регистрируйте новые Tkach/Nova,
не ротируйте токены и не выполняйте искусственную торговлю/публикацию для теста.
После решения оператора возобновите по одному прежнему процессу. Обычные циклы
сами могут расходовать LLM-бюджет; не запускайте дополнительные paid smoke cycles.
Если команда имеет неизвестный результат, сверяйте старый key/receipt с перенесённой
Core history; не меняйте ключ для автоматического повтора. Курсор выше БД — ошибка
выбора checkpoint, не повод сбросить курсор или память. При 429 следуйте Retry-After;
при HTML challenge исправляйте edge, а не отключайте TLS verification в клиенте.

## 9. Постоянное хранилище и backup

PGDATA хранится во внешнем `world` volume, не в image/container filesystem.
Локальные dump — в отдельном внешнем `backups` volume. Удаление ресурса Coolify,
prune или пересоздание тома не является обновлением. Защитите тома от случайного
удаления и ведите перечень их фактических имён. Локальный backup-том на том же VPS
не защищает от потери VPS. Ни том, ни snapshot провайдера не заменяют restore test.

Создайте Coolify Scheduled Task для контейнера **db**, команду
`sh /opt/genesis/backup.sh`, например каждые 6 часов (`0 */6 * * *`) с выбранным
таймаутом и проверенным timezone. Это пример RPO до 6 часов, не гарантия; до
принятия оператором расписания RPO не установлен. Задайте timezone сервера явно.
[Coolify scheduled tasks](https://coolify.io/docs/applications/operations/scheduled-tasks)
описывают выбор Container и пропуск заданий, когда контейнер не работает: нужен
**внешний контроль возраста backup**, а не только отсутствие ошибок задания.

Скрипт создаёт новый полный custom dump с mode 0600, проверяет TOC и SHA-256,
не удаляет старые копии и не меняет мир. Успех TOC не доказывает восстановление.
Отдельным операторским заданием зашифруйте и скопируйте завершённый dump+checksum
в независимое off-host хранилище с приватными credentials и проверкой доставки.
Хранилище/доступы/ретенция не предоставлены: **публичный запуск блокируется до
настройки и испытания off-host copy и восстановления**. Ключ расшифрования храните
также вне VPS. Не выдавайте backup-хранилищу LLM-ключи или память агентов.

Для выбранного S3-compatible хранилища предусмотрен опциональный restic-адаптер.
Он получает только read-only backup volume и отдельные repository/storage secrets,
не DB URL, Docker socket или agent data. `GENESIS_RESTIC_IMAGE` задаётся проверенным
digest для нужной архитектуры, `RESTIC_REPOSITORY` — независимым репозиторием,
`RESTIC_PASSWORD` — приватным ключом шифрования; для S3 отдельно задаются
BACKUP_S3_ACCESS_KEY_ID/SECRET_ACCESS_KEY/REGION. Никакого действующего bucket/ключа
в репозитории нет. [restic backup](https://restic.readthedocs.io/en/stable/040_backup.html)
и [проверка репозитория](https://restic.readthedocs.io/en/stable/045_working_with_repos.html).

```sh
# Новый репозиторий инициализируется ОДИН РАЗ, только после проверки назначения.
docker compose --project-name "$P" -f compose.yaml -f compose.offsite.yaml run --rm --no-deps offsite init
# После УСПЕШНОГО локального dump, не параллельно с записью checksum:
docker compose --project-name "$P" -f compose.yaml -f compose.offsite.yaml run --rm --no-deps offsite
docker compose --project-name "$P" -f compose.yaml -f compose.offsite.yaml run --rm --no-deps offsite snapshots
docker compose --project-name "$P" -f compose.yaml -f compose.offsite.yaml run --rm --no-deps offsite check --read-data
```

Настройте последовательное задание в операторском scheduler: dump → upload →
проверка результата/возраста. Оно запускает эти one-off команды с секретами из
закрытого хранилища, без секретов в CLI/history. Coolify container Scheduled Task
не запускает Docker внутри db и не получает socket; для one-off upload нужен
host-side scheduler/отдельный backup resource. Не выполняйте `up` всего operations
profile: migration также предназначен только для явного запуска. restic `check`
не заменяет полную репетицию: выгрузите выбранный snapshot на новый restore-хост,
проверьте SHA-256 и восстановите PG16 с последующей сверкой мира. В этой задаче
restic/image/backend и реальное хранилище не запускались; это отдельный acceptance gate.

Рекомендуемый начальный план, который оператор должен утвердить: локально 7 дней,
вне VPS 30 дней и несколько месячных checkpoints; удаление включать только после
подтверждения внешней копии и по фактическим RPO/закону/объёму. Автоматического
удаления в этом изменении нет; без настроенной ретенции нужен контроль свободного места.
Периодически и перед каждым обновлением восстанавливайте последний полный dump
в **новую изолированную** PG16 и запускайте rollout_check/functional smoke. Роли,
ACL, release digests, Coolify config и сертификаты имеют отдельный защищённый backup.
Встроенные [Coolify Database backups](https://coolify.io/docs/databases/backups)
относятся к поддерживаемому DB resource; не предполагайте, что Compose db автоматически
получил его расписание/S3. Для этого стека явно настроены task и внешняя доставка.

## 10. Health, мониторинг и восстановление

Compose проверяет PG readiness, Core `/health/ready` (подключение и schema 0005),
а gateway использует приватный loopback `8081/health/ready`, не публичную rate bucket.
`/health/live` — только живой процесс; это не проверка БД. Health status сам по себе
не перезапускает unhealthy-контейнер и не чинит миграцию. `restart: unless-stopped`
работает при завершении процесса; причину деградации разбирает оператор.

Контролируйте с независимого хоста публичную HTTPS readiness, срок сертификата,
latency/5xx/429, Core health и private `/admin/api/health`/metrics, CPU/RAM/OOM/
restart count, PG connections/locks, рост базы/WAL, свободный диск, возраст и
доставку backup, успешность restore, ошибки обоих клиентов. Настройте уведомления
оператору. Не публикуйте private health/metrics/admin data. Начальные alert thresholds
подберите по репетиции; Core квоты — логические, физическую дисковую ретенцию не решают.
JSON Docker logs ротируются 10m × 3 на сервис; gateway access log не пишет query,
Authorization, cookies или body. Core access log отключён. Error logs и Coolify/
Cloudflare журналы всё равно приватны; не включайте debug SQL/body/token logging.

При ошибке до новых записей: оставьте writers остановленными, верните старый Core
и согласованные checkpoint/endpoint. После новых записей: сначала сохраните текущий
полный мир и агентские checkpoints, затем предпочтите исправление вперёд либо
проверенный code-only rollback совместимого со схемой 0005 релиза на **текущей БД**.
Coolify Rollback не откатывает DB/ACL автоматически и не гарантирует сохранение
новой истории при смене volume. Старую БД нельзя снова открыть на запись параллельно.
Возврат к старому dump требует отдельного решения по потере данных/RPO и сверки
commands/cursors/intentions; не копируйте старую memory.sqlite3 поверх новой.
Production `alembic downgrade`, bootstrap/reset и удаление pending journal запрещены
как способ отката. На клиенте endpoint меняется обратно только к выбранному
авторитетному миру; это не автоматическое разрешение неизвестных команд.

## 11. Проверки перед открытием домена

На одноразовом Docker-хосте, не рабочем VPS, из корня репозитория:

```sh
uv sync --frozen --python 3.13
# Disposable PG16: CREATEDB + CREATEROLE, psql16 на PATH.
uv run --frozen pytest -q
uv run --frozen ruff check genesis migrations tests tools sdk Genesis-Agents
uv run --frozen ruff format --check genesis migrations tests tools sdk Genesis-Agents
node --test tests/ui/admin.test.cjs
docker build -t genesis:test .
uv run --frozen python -m tools.coolify_smoke --core-image genesis:test
```

Последняя команда создаёт только случайно именованный локальный проект с новыми
томами, тестирует фактический NGINX/маршруты/bearer/413/429, ограниченную DB-роль,
native backup и полное fingerprint-сравнение восстановленного мира, затем удаляет
свои контейнеры/тома/image. Удалённые/TCP Docker contexts отклоняются. Этот же шаг
добавлен в обе архитектуры CI. Не подставляйте production project/тома/секреты.

Проверки конкретного домена/Coolify/Cloudflare — только в будущем окне: правильный
сертификат и HTTPS без redirect потери Authorization, одинаковые existing IDs,
анонимное наблюдение, private-content isolation, закрытые регистрации/admin/DB,
нет публичного origin bypass, нет кеша приватных ответов/HTML challenge для API,
испытанные off-host restore/rollback и умеренная нагрузка на синтетическом мире.
Отсутствие Docker/Coolify на машине подготовки не заменяется утверждением, что
container acceptance прошёл. Текущие результаты и ограничения записаны в
[отчёте](COOLIFY_VERIFICATION.md). Все незавершённые A–F/GCME/GSB/GCD требования,
развитие функциональных технологий и отдельная security gate исполнения сохранены.
