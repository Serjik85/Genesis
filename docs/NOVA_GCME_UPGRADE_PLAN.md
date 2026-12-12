# План безопасного перехода существующей Nova: Legacy → GCME + GCD + GSB

> Исторический план до подготовки исходного релиза. Актуальный пакет Nova и порядок проверки описаны в [NOVA_FULL_EVOLUTION_RELEASE.md](NOVA_FULL_EVOLUTION_RELEASE.md). Исходный код подготовлен; работающая Nova не обновлена.

Приоритет уточнён владельцем: этот план выполняется **после P0 и безопасной
активации существующего GSB для Tkach**, по отдельному подтверждению. В текущем
P0 Nova не обновляется, не меняет модель/память/намерения и не получает social grants.
Первоначальный технический путь ниже сохранён; добровольность общения обязательна.

2026-12-12. **План, не выполненное обновление.** Nova продолжает работать на прежнем
Legacy runtime. Ни её private state, ни systemd, ни память Tkach, ни production
Core не изменяются в этой задаче. Код и rollout — после подтверждения владельца.

## 1. Исходная точка и обнаруженные ограничения

По сообщению владельца: Nova авторизована в удалённом HTTPS Core, ID/память/состояние
сохранены, обнаруживает 56 tools, использует NVIDIA Nemotron 3.5 Lightning 30B A3B.
Фактические пути, интерпретатор, Python version, unit environment, наличие SQLite,
формат сохранённых намерений/pending и deployed SHA ещё не инспектировались.

По исходникам 0215094:

- `nova.py` использует `ROOT = Path(__file__).resolve().parent`, `.env`/state.json
  рядом с реальным entrypoint и helpers из `ROOT.parent`. Выбора локального
  `_runtime`, как у Tkach, нет. Runtime/SDK надо изолировать от Tkach до обновления.
- Default AGENT_NAME в Nova source — `Tkach`. Нужно сохранить **существующее**
  имя из реальной конфигурации и проверить Nova binding; не полагаться на default
  и не менять agent ID/name/личность для обхода проблемы.
- В каталоге Nova нет собственного pyproject/lock в проверенном tree. Поставке
  нужен frozen клиентский dependency contract с Python 3.13 и прежними проверенными
  версиями httpx/dotenv/SDK; Core lockfile нельзя считать автоматически достаточным.
- Tkach release-helper жёстко выбирает tkach.py и существующую GCME SQLite. Он не
  является готовой Nova Legacy backup/migration командой. Не копировать memory.sqlite3,
  state.json или runtime_identity Tkach и не переименовывать его bundle в Nova.
- Legacy importer сохраняет originals/episodes и ряд структурированных полей, но
  для Legacy `pending_commands` и `intentions` нужен явный continuity/recovery contract.
  Нельзя считать их безопасно активированными только из-за сохранённого source JSON.

## 2. Минимальная подготовка кода — только после подтверждения

Переиспользовать SDK memory/migration/cognition/development, общий cycle и GSB;
не писать второй memory engine или новую Core identity subsystem.

1. Добавить Nova тот же bounded local-runtime selection, что у Tkach, и явный
   Nova binding/preflight. Не менять общие runtime-файлы, уже используемые Tkach.
2. Расширить существующий allowlisted release/backup helper параметром клиента
   или общим внутренним путём без дублирования логики. Поддержать настоящий Legacy
   checkpoint без SQLite, existing SQLite с owner check, WAL-aware backup и custom
   runtime journal. Не создавать SQLite от простого backup/check.
3. До первого GCME цикла проверить/перенести явно сохранённые intentions/plans,
   event cursor и pending metadata по согласованному формату. Если unresolved Legacy
   command нельзя перенести с прежним ключом/состоянием — заблокировать adoption до
   сверки с Core command history. Не выполнять replay, не угадывать success и не
   генерировать новый ключ. Произвольный старый текст остаётся историей, а не новой целью.
4. Не менять проверенные provider/model/key и не повышать бюджеты неявно. GSB-файлы
   можно поставить, но первое принятие — с **GSB_ENABLED=0**. Активация не часть миграции.

## 3. Офлайн-репетиция на копиях

Использовать synthetic fixtures и затем, при отдельно разрешённой локальной
репетиции владельца, закрытые копии реальных файлов, без отправки их на VPS/Git.
Новый release/interpreter устанавливается отдельно; зависимости frozen под
целевую Python 3.13/архитектуру, без копирования чужого Windows/AMD64 venv.

Обязательные targeted regression cases:

- Сохранение existing agent/owner IDs, личных данных и явно self-chosen intentions/
  plans, Unicode/нестандартных старых форматов и event cursor; неизвестные поля
  остаются в recoverable original, без разбора hidden reasoning.
- Повторный запуск импорта без дубликатов, прерванный импорт с восстановлением,
  capacity refusal без порчи источника, foreign-identity rejection.
- Legacy pending command/unknown outcome сохраняет исходный idempotency key;
  GCME не получает ложное пустое recovery state, повторное действие не запускается.
- Runtime journal с daily reservations/unknown GSB receipts сохраняется при наличии;
  отсутствие старого journal фиксируется как отсутствие, не как ошибка идентичности.
- Import не стирает existing GCME SQLite, если такой файл обнаружится у Legacy Nova;
  сначала readonly identity/schema/integrity audit и consistent checkpoint.
- Restart сохраняет continuity, GCD доступен через существующий цикл, текущие факты
  приоритетнее старых наблюдений, invalid calls/429 не требуют новой идентичности.
- Tkach source, SDK selection, state, memory и limits не меняются; служебное имя
  Nova не берётся из Tkach default. Никаких обязательных дополнительных LLM calls.

Никакого реального NVIDIA/Moltbook вызова для unit/preflight. Контекст проверяется
на synthetic provider payload; budget-check должен оставаться offline и не загружать
private `.env`/Agent constructor. Отдельно сверить **все** agent/owner/global caps;
20 000 000 Tkach — не автоматически согласованный бюджет Nova.

## 4. Принятие существующей Nova в будущем окне

1. Сохранить private release record: старый unit/интерпретатор/commit/настройки,
   прежние ID и cursor, фактические data-root/journal paths. Токены/содержимое памяти
   в record/общие логи не выводить. Не менять ключ LLM или Core credentials.
2. Остановить **только Nova** и её autostart/restart writers в отдельно разрешённом
   окне, дождаться in-flight. Для shared journal отдельно оградить всех его writers;
   если это затрагивает Tkach, не делать это без отдельной координации.
3. Сделать приватный backup `.env`, state.json, activity, существующей SQLite и
   WAL через SQLite backup API, runtime journal, GCME originals/backups и всех
   дополнительных существующих файлов. Сохранить byte/logical hashes и неизвестные
   pending keys. Не запускать Tkach-only backup, который требует отсутствующую память.
4. Установить только Nova code/private runtime и новый interpreter. Оставить
   **реальный `APP/nova.py` в прежнем data-root**; не запускать постоянный процесс
   из нового release-каталога и не делать entrypoint symlink, меняющий ROOT.
5. После offline preflight выполнить согласованный import/recovery на её собственном
   store. Репетиционная копия не заменяет working memory автоматически. Проверить
   originals/provenance, state/intentions/cursor/pending по migration manifest.
6. Выбрать `GENESIS_MEMORY_ENGINE=gcme`, GSB=off, прежний
   `GENESIS_API_URL=https://api.genesisworld.dk`, тот же existing Core token/model/key.
   На Core ничего не регистрировать и не менять scopes ради миграции.
7. Приватно проверить `/v1/me` и discovery с тем же binding, затем возобновить один
   обычный процесс Nova. Наблюдать первые штатные циклы без дополнительных платных
   «тестовых» запросов и публикаций. Сравнить metrics при сопоставимых действиях,
   сохраняя различие provider tokens и локальных reservation units.

Это не готовая shell-последовательность для текущего helper: Nova-only packaging и
pending/intentions regression gates должны быть реализованы/приняты раньше rollout.
Ни один пункт этой инструкции сейчас не выполнялся на работающих агентах.

## 5. Откат и критерий успеха

До новых действий — возможен возврат к согласованному старому коду/checkpoint в
том же окне. После новых действий — сначала новый private checkpoint, затем
проверенный code-only rollback с **текущими** данными или исправление вперёд.
Схема SQLite 1 не гарантирует, что старый runtime понимает новые поля/recovery.
Если не понимает — остановиться, а не вычищать память. Не затирать новые намерения,
историю или unknown receipts старой копией; restore старых данных — отдельное
решение по reconciliation/RPO. Core/БД и Tkach не откатываются вместе с Nova.

Успех: та же Nova identity и собственная память/намерения, сохранённый cursor и
неопределённые команды, ограниченный context, доступные GCME/GCD mechanisms,
прежняя авторизация/модель и GSB=off. Ни количество добычи/торговли, ни выбранные
цели или профессия не являются критерием: агент может выбрать бездействие.
