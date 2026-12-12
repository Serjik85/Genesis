# P0: backup, изоляция тестов и диагностика production

2026-12-12. Реализован ограниченный пакет P0. Production, PGDATA, старые базы,
существующие тома и клиенты не изменялись. Core API/схема остаются **0005**;
миграция, обновление Nova/Tkach, включение GSB и E/F не входят в пакет.

## Изменения

- `deploy/coolify/backup.sh`: обязательные GENESIS_BACKUP_DATABASE и
  GENESIS_BACKUP_EXPECTED_DATABASE, проверка literal name/совпадения и
  `SELECT current_database()` **до** создания временного dump. Нет fallback на
  POSTGRES_DB/PGDATABASE/service. Явные host/port, по умолчанию локальный сокет
  DB-контейнера `/var/run/postgresql:5432`; PGSERVICE/PGHOSTADDR/PGOPTIONS не меняют
  назначение. Сохраняются native custom dump, TOC, checksum и очистка partial.
- `compose.yaml`: production external names по умолчанию остаются
  **genesis_world_data / genesis_world_backups**, при этом возможен явный override.
  POSTGRES_DB=genesis остаётся init setting, не переименовывает genesis_live.
  Выбор backup задаётся отдельными обязательными переменными.
- `tools/container_checks.py`, `coolify_smoke.py`: test-only overrides, проверка
  rendered volume/network/mount/port/environment bindings до контейнеров, frozen
  private config без повторного чтения operator env_file. Проверяются generated
  volume names/labels; cleanup удаляет только созданные этим запуском тома с
  сохранённым owner label, без force, prune и удаления external production volumes.
  При failed validation контейнеры не запускаются и compose down не вызывается.
- Ошибка Docker теперь показывает redacted stderr/stdout, а не только общий текст.
  DSN, известные секреты, bearer/gn_ credentials и quoted password literals скрыты.
- `tools/production_inspect.py`: отдельный standalone Python 3 read-only inventory
  одного явно заданного Compose project, без новых зависимостей/сервисов.

## Причина CI и проверки

В отдельном временном Linux/Docker Engine воспроизведён **исходный** gateway check
из 0215094. Он завершился до запуска NGINX с:

```text
external volume "genesis_world_data" not found
```

Compose выбирал фиксированный production volume вместо случайного созданного
тестом. Это была причина проверенного падения; не ошибка синтаксиса NGINX. Старые
upstream исправления writable NGINX temp paths сохранены. При переходе на frozen
config также потребовалось включить operations profile на стадии render, чтобы
не потерять одноразовый migrate service; это не автоматический запуск миграции.

Целевые regressions проверяют отказ при wrong/missing/injected backup target,
native backup/restore всех таблиц с непустыми identities/events/material inventory/
structures/organization history, rollback-safe cleanup и отсутствие секретов в
diagnostic output. Контейнерный rehearsal использует **genesis_live** как активную
test-БД при существующей default genesis, сверяет полный восстановленный fingerprint,
проверяет NGINX, public/agent/admin routes, 413/429 и runtime DB privileges.
Финальные результаты записываются в [verification](P0_VERIFICATION.md).

## Что показывает read-only inventory

Только фактические networks/driver/internal flag каждого сервиса, **имена** env
variables, опубликованные host ports, Host/Path labels, image IDs/доступный OCI
revision и volume mappings. Не выводятся raw labels/middleware secrets, env values,
Cmd/Args, логи, image history или содержимое файлов. Неподдержанные routing conditions
опускаются; отсутствие parsed route не доказывает отсутствие внешнего доступа.
Это не аудит содержимого image layers, Cloudflare/firewall или фактических прав БД.
Сам inventory остаётся приватной операционной информацией, не публичным артефактом.

## Точные действия оператора: без обновления Core/DB-контейнеров

Следующие команды **не выполнялись на Contabo**. Подготовьте отдельно проверенный
P0 release/ops bundle и сохраните его checksum/commit. Не делайте git pull в каталоге,
который автоматически развёртывает production. До будущего push подтвердите, что
Coolify auto-deploy/webhooks/preview не инициируют обновление; отсутствие deploy
workflow в GitHub не доказывает отсутствие внешнего Coolify webhook.

### 1. Приватный inventory

На VPS задайте REVIEWED_RELEASE (распакованный проверенный bundle), PROJECT
(точное текущее Compose project name из Coolify) и PRIVATE_REPORT (новый приватный
файл вне public web root). Python 3 нужен только операторскому инструменту.

```sh
umask 077
python3 "$REVIEWED_RELEASE/tools/production_inspect.py" --project "$PROJECT" > "$PRIVATE_REPORT"
```

Если services пусты — остановиться, проверить project name; не подставлять другой
проект автоматически. Приватно проверьте:

- один ожидаемый `db`, его image ID и прежние mappings к PGDATA/backups;
- имена **genesis_world_data / genesis_world_backups** либо заранее записанные
  фактические overrides; никаких новых томов/переименований;
- доступность Core/DB через лишние сети/порты и лишние env names у gateway/Core;
- routing обоих доменов и отсутствие административного origin bypass.

Скрипт не исправляет эти настройки. При отклонениях не запускайте deploy ради
«исправления наугад»: сохраните report приватно и согласуйте конкретное изменение.
Секреты/build args/layers проверяются оператором отдельно без публикации их значений.

### 2. Однократный backup именно genesis_live

Выберите DB_CONTAINER по **полному container_id сервиса db из report**. Не используйте
автовыбор первого PostgreSQL на сервере. Сохраните прежний backup job/script/config.
Для выполнения нового script не требуется пересоздавать DB или менять его env_file:

```sh
docker exec -i \
  --env GENESIS_BACKUP_DATABASE=genesis_live \
  --env GENESIS_BACKUP_EXPECTED_DATABASE=genesis_live \
  "$DB_CONTAINER" sh -s < "$REVIEWED_RELEASE/deploy/coolify/backup.sh"
```

Команда использует существующего POSTGRES_USER внутри DB-контейнера и локальный
socket. При нестандартном сокете/порте задаются явные GENESIS_BACKUP_HOST/PORT;
никогда не берите случайный PGSERVICE/PGDATABASE из общего env_file. Если требуется
пароль, настройте существующий закрытый libpq credential mechanism; не вставляйте
его в CLI. При ошибке проверки dump не создаётся; нет автоматического fallback.
Скрипт пишет только в backup mount, не меняет schema/world/PGDATA.

### 3. Проверка нового завершённого dump

В приватном DB terminal выберите **конкретное новое имя** с `world-genesis_live-`:

```sh
docker exec "$DB_CONTAINER" ls -lt /backups
# Затем установите BACKUP_FILE в basename нового завершённого dump.
docker exec "$DB_CONTAINER" sha256sum -c "/backups/$BACKUP_FILE.sha256"
docker exec "$DB_CONTAINER" pg_restore --list "/backups/$BACKUP_FILE"
```

BACKUP_FILE — basename выбранного dump, не произвольный путь/старый glob. TOC может
содержать приватные имена объектов; вывод храните приватно. Это ещё не доказательство
восстановления. Перед принятием schedule зашифруйте и вынесите backup вне VPS и
восстановите его на отдельном disposable PG16, не в существующие production базы.
Используйте прежний [полный restore/fingerprint protocol](CIVILIZATION_C_UPGRADE.md).
Для полного согласованного checkpoint назначается отдельное writer-fenced окно;
online pg_dump согласован внутри БД, но не синхронизирует локальную память агентов.

### 4. Сохранение расписания без рестарта БД

После успешного восстановления оператор может заменить **существующее host-side
backup задание** той же командой `docker exec -i ... sh -s < reviewed backup.sh`,
с фиксированными проверенным release path и правильным DB container selection.
Не запускайте старое задание с POSTGRES_DB=genesis параллельно как будто оно
подтверждённо сохраняет production. При пересоздании контейнера его ID меняется —
привязка job проверяется и обновляется оператором, а не выбирается по первому совпадению.

Если используется только Coolify container Scheduled Task, сперва согласуйте
доставку проверенного script в его **существующий** read-only bind и передачу обеих
backup variables. Замена source inode одиночного bind не гарантирует обновления
файла внутри контейнера. До этого можно пользоваться явным host-side запуском;
не пересоздавать DB/volume только ради замены script и не считать env changes
сохранёнными в UI уже применёнными внутри работающего контейнера.

При следующем отдельно согласованном deployment задайте обе backup variables
`genesis_live` и подтвердите прежние volume names в итоговом Compose. Не выполняйте
`compose up`/migrate из этого runbook: P0 не требует нового Core или DB schema.

## Откат и оставшиеся границы

P0 script не меняет данные мира: отказ не требует DB restore. Сохраните предыдущие
операторские scripts/settings; при проблеме отключите неисправное задание, сообщите
об отсутствии свежего проверенного backup и используйте согласованный явный target.
Не возвращайте скрыто старый wrong-target backup и не удаляйте завершённые dump.
Никаких downgrade, volume prune, пересоздания PGDATA или сброса памяти агентов.

Production secret/network/build isolation и off-host retention/delivery ещё требуют
приватной проверки оператора. ARM64 для нового commit проверяется существующим CI
после безопасно разрешённого push; локальные AMD64 результаты не выдаются за ARM64.
Так как отсутствие Coolify auto-deploy не подтверждено, пакет сохраняется **локальным
коммитом без push**. Следующий приоритет после P0 — GSB/Moltbook для Tkach, затем
Nova с аналогичными возможностями, затем сторонние автономные агенты. Observer/
Time Machine отложены, но не удалены из roadmap. Сейчас эти следующие задачи не
реализуются; социальная активность добровольная, без обязательных публикаций/целей/
дополнительных LLM-запросов.
