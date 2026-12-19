# EzArch R6.1–R10 · проверка кандидата

[Draft PR 7](https://github.com/spayzik/ezarch/pull/7) · [история изменений и аудит](PROGRESS.md) · [демонстрация](DEMO.md) · [решения интерфейса](../../DESIGN.md)

Исходный HEAD открытого PR 6 — aad5073da583e0771b7bad1cc348fef8cc93d3c5. Продукт не опубликован. Проверки выполнены только на синтетических данных. Статус PASS относится к указанному сценарию. Все пять этапов имеют открытые критерии.

| Этап | Результат | Ограничения |
|---|---|---|
| R6.1 | PASS [каталог](../../tests/test_catalog.py), [черновик](../../tests/e2e/draft.mjs), [клавиатура и A4 → Price → A3](../../tests/e2e/workspace.mjs) | NOT RUN все формы вне Discussion, гонка повторного открытия во время отправки, экстремальные строки на всех маршрутах. Черновики живут в памяти до перезагрузки или смены организации и ревизии |
| R7 | PASS [группы и направления](../../tests/test_catalog.py), [история](../../tests/test_contracts.py), [инциденты](../../tests/test_monitoring.py) и тест большой карты | NOT RUN единая историческая проекция всех слоёв, сохранение камеры на всех уровнях, полный обход сверх восьми шагов lineage и 150 потоков одного холста. Доступны страницы групп, пути поля, graph/path. Нет полной модели косвенного влияния замены и отказа ESB |
| R8 | PASS [HTTP, опрос двух адресов, сверка и публикация](../../tests/test_feeds.py), [ручная загрузка](../../tests/test_discovery.py), [роли](../../tests/test_peer.py) | NOT RUN единый мастер первого запуска, автоматизация CSV/XLSX инвентаризации, групп AD, конфликтов владельца, полный аудит слияния и отката алиасов. Метрика связи не создаёт поля. Оператор задаёт адреса вне UI |
| R9 | PASS [договор, неполное наблюдение, запрет, округление и срок окупаемости](../../tests/test_portfolio.py), [факт](../../tests/test_finance_import.py) | NOT RUN полный реестр инициатив, исключение пересечений между независимыми базовыми суммами и дополнительными статьями, атрибуция пользователей и всех процессов. Варианты не суммируются. У источника курса нет отдельного атрибута. Старые договоры без can_reduce сохраняют допущение R6 о возможности сокращения |
| R10 | PASS [серверные инструменты](../../tests/test_ai_matrix.py), [протокол](../../tests/test_assistant.py), [документы](../../tests/test_documents.py), [отзыв прав](../../tests/test_access.py). Живой выбор модели приведён ниже | NOT RUN генерация текста моделью, полная проверка противоречивых документов, версионирование ссылок на финансовые отчёты и состояния мониторинга. Модель выбирает инструмент, ответ строит сервер. Исторический запрос поддержан для пути поля, при неподдерживаемой комбинации возвращается ошибка |
| Пилот | BLOCKED внешние AD, OIDC заказчика, vLLM, Grafana и реальная телеметрия без согласованного подключения | NOT RUN проверка владельцами, промышленная нагрузка и подтверждение эффекта |

## Воспроизведение

Из чистого рабочего дерева, с отдельным Compose project и свободными портами. Образ PostgreSQL 16 Alpine из проекта поддерживает ICU. Команды для Linux, Node 24, Python 3.12. Локально использовался системный Chromium. В GitHub устанавливается браузер Playwright.

```bash
export COMPOSE_PROJECT_NAME=ezarch-r10 COMPOSE_PROFILES=local CHROMIUM_PATH=/usr/bin/chromium
umask 077
test -f .env || openssl rand -hex 24 | sed 's/^/DB_PASSWORD=/' > .env
npm ci
npm ci --prefix packages/contracts
uv venv
uv pip install -r requirements.txt
source scripts/local.sh
npm run lint
npm test
python -m unittest scripts.check_pilot
npm run preflight
npm run build
docker build -t ezarch-local .
docker compose up --no-build -d
docker compose exec -T db createdb -U postgres ezarch_test
docker compose exec -T db createdb -U postgres ezarch_upgrade_test
DB_NAME=ezarch_test alembic upgrade head
DB_NAME=ezarch_upgrade_test PYTHONPATH=. python tests/check_upgrade.py
ruff check --no-cache --isolated apps/api
DB_NAME=ezarch_test python -m pytest -q tests
node tests/e2e/core.mjs
docker compose restart api worker
curl -fsS --retry 20 --retry-all-errors --retry-delay 1 http://127.0.0.1:8766/api/v1/ready
node tests/e2e/core.mjs
node tests/e2e/plan-import.mjs
docker compose run --rm --no-deps api python -m apps.api.seed
python scripts/acceptance.py
TEST_BASE=http://127.0.0.1:8766/ node scripts/screens-r10.mjs
for name in demo workspace draft versions costs access schedules licenses scenario documents views filters assignments incident import-preview edits discussion peer lookup responsive; do
  node "tests/e2e/$name.mjs" || exit 1
done
curl -fsS http://127.0.0.1:8766/openapi.json | python -c 'import json,sys; print(json.dumps(json.load(sys.stdin),sort_keys=True,ensure_ascii=False,indent=2))' > packages/contracts/openapi.json
packages/contracts/node_modules/.bin/openapi-typescript packages/contracts/openapi.json -o packages/contracts/schema.ts
git diff --exit-code -- packages/contracts
```

[CI](../../.github/workflows/ci.yml) задаёт порядок проверок в контейнерах. На Cloud первая сборка получила ошибку TLS. В этом окружении использованы `cat /etc/ssl/certs/ca-certificates.crt "$NODE_EXTRA_CA_CERTS" >/tmp/roots.pem` и `docker build --secret id=ca,src=/tmp/roots.pem -t ezarch-local .`. Проверка TLS включена. При копировании тестов из приватного каталога на стенде понадобилось `docker compose exec -T -u root api chmod -R a+rX /tmp/tests`. Для исключения перезаписи старых снимков браузерные сценарии выполнялись в отдельном временном каталоге с fixtures и docs. Рабочие порты двух изолированных прогонов 8788 и 8789.

## Обновление и резервная копия

Остановите запись в выделенной R6, включая worker. Используйте ту же БД и имя Compose project. До обновления сохраните снимок и восстановите его отдельно.

```bash
docker compose exec -T db pg_dump -U postgres -Fc ezarch > /tmp/r6.dump
docker compose exec -T db createdb -U postgres ezarch_restore_test
docker compose exec -T db pg_restore -U postgres -d ezarch_restore_test --exit-on-error < /tmp/r6.dump
DB_NAME=ezarch_restore_test alembic upgrade head
DB_NAME=ezarch_restore_test alembic downgrade 023
DB_NAME=ezarch_restore_test alembic upgrade head
alembic upgrade head
```

PASS на непустой 023. Сравнение rev, systems, flows, fields, contract_versions, changes, import_evidence дало 1 / 6 / 7 / 10 / 4 / 1 / 28. После цикла на копии совпала 61 строка systems, flows, fields, mapping, changes, contract_versions и import_evidence при сравнении отсортированных INSERT. Отдельно PASS повторный dump/restore после e2e, 4 / 6 / 7 / 10 / 8 / 7 / 29. PASS check_upgrade.py 024 → 025 с сохранением UUID и истории.

Откат после начала работы требует остановить API и worker, сохранить новый dump и отдельно зафиксировать все изменения после снимка. Предпочтителен запуск R6 на проверенной восстановленной копии с последующей сверкой изменений. Downgrade 025 удаляет call_samples и переводит poll в legacy. Откат DDL проверен только на копии без новых опросов. Не используйте его для сохранения новых свидетельств.

## Опрос и контрольный набор

API и worker получают одинаковую переменную EZ_FEEDS со списком вида

```json
[{"name":"bus","kind":"calls","environment":"PROD","seconds":300,"url":"https://example.invalid/export"}]
```

Это описание формата. Адрес-заглушку заменяют только согласованным read-only адресом. Пустой список отключает опросы. HTTPS без перенаправлений, query и встроенных реквизитов. Локальный HTTP доступен только на loopback в demo. При необходимости передайте только worker переменную EZ_FEED_TOKEN_bus через отдельную конфигурацию среды. В БД заданий URL и токен не копируются. Список задаётся при запуске. Ошибочная конфигурация отключает весь список. Интервал 30–604800 секунд, ответ до 500000 байт, таймаут HTTP 4 с на операцию, до трёх попыток при сетевой ошибке с задержкой 2 и 4 с. Проверка соединения получает и проверяет общий конверт без sync. Журнал показывает последние 10 заданий. Тест подключения также сдвигает очередной опрос.

Каждый ответ содержит complete=true, environment и observed_at с часовым поясом. Пример для calls

```json
{"complete":true,"environment":"PROD","observed_at":"2026-12-19T10:00:00Z","calls":[{"id":"a4","sender":"ESB","receiver":"DealSystem","count":20}]}
```

Для routes, survey, openapi и directory к общему конверту добавляются поля действующего JSON-адаптера. Источник задаётся именем конфигурации. Для actual нужны period, total и content с CSV external_id,actual_rub_2026 для 2026 года. Задание сохраняет нормализованный предпросмотр. Применение только через finance с повторной проверкой контрольной суммы. Для проверки actual подменён fetch. Сетевой клиент проверен на calls. Реальный каталог не синхронизировался.

[Сквозной тест](../../tests/test_feeds.py) начинается с пустой организации. Шесть систем из CSV, два утверждённых через сервис проекта алиаса, два HTTP-адреса PROD/TEST. Из шести наблюдений размечены две допустимые пары по ID и алиасу. Точность 2/2, полнота 2/2, ложных совпадений 0/2, дубликатов 0/6, на ручную проверку 4/6, владельцев 6/6. Отдельная проверка HTTP 503 → повтор → восстановление, одинаковое и изменённое наблюдение, неполное чтение. Время следующей попытки ускорено SQL. Публикаций по одной метрике 0. После согласования одной связи и обычной публикации проверяются A1–A4, путь Price, validUntil, PROD/TEST, сценарий CRM, лицензии и ответ AI через очередь. Договор, участники и события заданы фикстурами, состояние up получено по локальному HTTP. Повторный клиент использует демонстрационную роль. Это не повторный вход через OIDC. Конфликт владельцев не входил в разметку.

## Визуальная проверка

| Экран | 1440×900 | 1280×720 | 768×1024 | 390×844 |
|---|---|---|---|---|
| Потоки | [ПК](catalog-1440.png) | [ноутбук](catalog-1280.png) | [планшет](catalog-768.png) | [телефон](catalog-390.png) |
| Контракт | [ПК](contract-1440.png) | [ноутбук](contract-1280.png) | [планшет](contract-768.png) | [телефон](contract-390.png) |
| Сверка | [ПК](review-1440.png) | [ноутбук](review-1280.png) | [планшет](review-768.png) | [телефон](review-390.png) |

PASS [съёмка Chromium](../../scripts/screens-r10.mjs) на отдельной синтетической базе до публикации 2.2. Просмотрены контактные листы и исправленное направление на телефоне. Доступность проверена частично, аудит скринридером не выполнялся.

## Масштаб

AMD EPYC 9V74, лимит 4 CPU и 32 ГиБ, PostgreSQL 16.16, Python 3.12, Chromium 156, React production build, локальная сеть, один клиент. `DB_NAME=ezarch_bench alembic upgrade head`, `DB_NAME=ezarch_bench python -m scripts.benchmark` на отдельной базе. В двух каталогах с собранными R6 и кандидатом запустить `DB_NAME=ezarch_bench uvicorn apps.api.main:app --port 8780` и аналогично 8781. [Измерение](../../scripts/hub.mjs) — `node scripts/hub.mjs 8780 8781`. По пять новых контекстов 1440×900 попеременно. 500 систем, 10 000 потоков, 3000 у ERP, 100 000 полей.

| Медиана | R6 | Кандидат a56e944 |
|---|---:|---:|
| Переход до первого видимого ребра, мс | 353,20 | 396,01 |
| Щелчок по группе до первой видимой ссылки, мс | 123,22 | 113,60 |
| Декодированные ответы /api/ до щелчка, байт | 60 458 | 60 458 |
| Узлы / рёбра в DOM | 9 / 8 | 9 / 8 |

[Все замеры](hub.jsonl). На этом наборе первичная загрузка замедлилась. Большая карта агрегирована по доменам. Показ 3000 отдельных рёбер не проверялся. [Каталог](../../tests/test_catalog.py) независимо сравнивается с сортировкой Python, 30 страниц по 97 и последняя из 90 строк, порядок вверх и вниз, возврат до первой страницы, 0 пропусков и дублей. Пустые значения в конце, числовые группы в кодах по значению, затем id по возрастанию. Клиент без sort сохраняет курсор ID. При смене фильтра или порядка UI сбрасывает курсоры. При ручном повторном использовании старого ID вне UI привязка к предыдущему фильтру не проверяется.

## Инструменты и модель

PASS [контрольная матрица](../../tests/test_ai_matrix.py) на чистой синтетической базе. 31/31 при явном выборе инструмента, 21/21 совпадений ожидаемого фрагмента факта и префикса ссылки, 10/10 пустых ответов с объяснением пробела, 6/6 запретов неподходящей роли и запрет отправки предложения без подтверждения. Денежные фрагменты 3/3 (план, потенциал, нулевое подтверждение). Один последовательный прогон execute на том же соединении, медиана 1,35 мс, максимум 12,13 мс без очереди и сети. Это проверка фрагментов, открытие каждой ссылки не измерялось. Отдельно проверены отмена и отбрасывание позднего результата, ошибочная структура ответа HTTP-стенда, недоступность сервера после остановки, вредоносный текст в документе и отзыв доступа. Для выполняющегося запроса отмена сбрасывает результат, генерация на стороне модели может продолжаться до таймаута.

Живой прогон выполняется на чистом демо «Север» с routes до публикации 2.2. Команды после source scripts/local.sh

```bash
python scripts/demo_model.py
docker compose -p ezarch-llm -f compose.model.yaml up -d
curl -fsS --retry 100 --retry-all-errors --retry-delay 2 http://127.0.0.1:18087/health
export LLM_URL=http://127.0.0.1:18087/v1 LLM_MODEL=ezarch-demo LLM_FORMAT=json LLM_TIMEOUT_SECONDS=45
PYTHONPATH=tests:. python -m scripts.evaluate_r10
```

Qwen3 1.7B Q4_K_M через llama.cpp на CPU, четыре потока. К вопросу [скрипт](../../scripts/evaluate_r10.py) добавляет идентификатор контекста. Время включает выбор, открытие соединения и серверный расчёт. В [первом прогоне](model-first.jsonl) было 23/31 строгих совпадений. В набор допустимых действий для архитектора при вводе среды добавлена сверка, уточнены описания. [Второй прогон](model-second.jsonl) также дал 23/31. При известном объекте в режиме JSON поиск документов теперь предлагается при явном запросе документов. Доработки сделаны на этом же наборе, оценка не является независимым прогнозом для пилота.

FAIL [итоговый выбор Qwen3](model.jsonl) — 24/31 при требовании правильного инструмента вместе с ответом. Совпало 21/21 фрагментов фактов и 21/21 префиксов ссылок на вопросы с ожидаемыми данными, 3/3 денежных фрагментов, 9/10 ожидаемых пустых результатов. Медиана 1,074 с, максимум 1,628 с. Ошибки выбора в № 4, 6, 7, 10, 18, 24 и 31. В № 7 показана входящая связь вместо ответа о дальнейшем пути. В № 24 скрытые сведения не вернулись, но выбран другой инструмент. Для ответственных решений выбирайте инструмент явно и переходите к свидетельствам. Полная независимая проверка отказов с реальной моделью, последнее поколение vLLM и промышленная безопасность не подтверждены.

## Сводка проверок

PASS preflight, build, lint, Vitest 4, unittest 3, Ruff, pytest 61. PASS два локальных прогона Compose с рестартом и всеми перечисленными браузерными сценариями до заключительного расширения проверок. PASS расширенный draft.mjs после исправления возврата фокуса. PASS [push](https://github.com/spayzik/ezarch/actions/runs/50542052359) и [PR](https://github.com/spayzik/ezarch/actions/runs/50542070937) для a56e944. Последующие изменения добавили продолжение сквозного теста, частичный перенос расходов, проверку исторического контекста и отмену. Для проверки конкретного итогового SHA см. [проверки PR](https://github.com/spayzik/ezarch/pull/7/checks) и `git rev-parse HEAD`. Автоматизация CI не запускает живую LLM и не подтверждает бизнес-эффект.
