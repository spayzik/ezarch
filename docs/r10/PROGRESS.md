# Журнал кандидата

База PR 6 OPEN aad5073da583e0771b7bad1cc348fef8cc93d3c5, git status чист, AGENTS.md отсутствует. STATUS и ACCEPTANCE описывают R5, REPORT R6 точнее. MODEL не гарантирует выбор инструмента, OIDC отделён от выгрузки AD, PILOT требует независимых пар.

| Уже работает | Пробел | Изменение в плане | Проверка |
|---|---|---|---|
| Каталог с курсорами ID, Tabs | сортировка страницы, потеря ввода | ICU, память сеанса | pytest и Chromium |
| Группы и lineage | рёбра без направления, предел путей | стрелки и продолжение | hub, pytest |
| Ручной sync и очередь | нет опроса HTTP | расписание worker | локальный HTTP |
| Decimal и документы | нет запрета сокращения | условие договора | граничные примеры |
| Реестр tools | нет инструмента сверки | свидетельства и контекст | матрица ролей |

npm ci, npm ci --prefix packages/contracts, uv venv, uv pip install -r requirements.txt, npm run build, CHROMIUM_PATH=/usr/bin/chromium npm run preflight PASS. Первый preflight без пути не нашёл браузер. docker compose up -d db, source scripts/local.sh, alembic upgrade head, python -m apps.api.seed, pg_dump -Fc и pg_restore в ezarch_restore_test выполнены. Chromium на R6 после Обсуждение → Обзор → Обсуждение вернул пустую строку. Далее сортировка и ввод.

R6.1 · alembic upgrade head на заполненной 023 и пустой ezarch_test PASS. DB_NAME=ezarch_test python -m pytest -q tests/test_catalog.py 3 PASS, 3000/3000 в каждом порядке и возврат, 0 дублей. npm run build и node tests/e2e/draft.mjs PASS. Далее направление групп и пути.

R7 · npm run build, DB_NAME=ezarch_test python -m pytest -q tests/test_catalog.py::test_group_direction tests/test_contracts.py 5 PASS. Направление группы проверено на ERP и ограниченной роли. Далее HTTP и worker.

R8 · DB_NAME=ezarch_test python -m pytest -q tests/test_feeds.py tests/test_discovery.py 7 PASS. HTTP 503 → retry → 200, повтор, изменение счётчика, неполное чтение. Время следующей попытки в тесте ускорено SQL. Два образца, одна заявка, количество опубликованных потоков не менялось. Далее условия договора и сценарий.

R9 · npm run build, DB_NAME=ezarch_test python -m pytest -q tests/test_portfolio.py tests/test_finance_import.py 6 PASS. Потенциал 1 600 000 ₽ при разрешённом сокращении, 0 при запрете. Старые записи без флага сохраняют расчёт R6. Далее инструменты и проверки AI.

R10 · npm run build, npm run lint, npm test (4), ruff check --isolated apps/api после исправления порядка импортов, DB_NAME=ezarch_test python -m pytest -q tests (57) PASS. Матрица tests/test_ai_matrix.py 31 запрос и 6 отказов. OpenAPI и schema.ts получены из локального Compose по CI. Далее пересъёмка интерфейса и завершение e2e.

Интеграция · 59 PASS в DB_NAME=ezarch_test python -m pytest -q tests. После первой съёмки исправлены переполнение на 768, перенос направления, высота ячеек и шаги контракта на 390. Вторая съёмка для отчёта выполнена отдельно от изменяющего данные e2e. Восстановление R6 и цикл 023 → 025 → 023 → 025 на копии, diff 61 строки семи таблиц PASS. Предложение связи по двум HTTP-источникам и сверка факта включены в тесты. Далее прогоны Compose и GitHub.

Заключительная проверка · 61 PASS в pytest, 3 PASS unittest, 4 PASS Vitest. Тест пустой организации продолжен до AI и повторного чтения другим демо-клиентом. Исправлен возврат фокуса при Escape, повтор node tests/e2e/draft.mjs PASS. GitHub Actions для a56e944 PASS push и pull_request. Локальная Qwen3 24/31, см. REPORT.md. Следующая незавершённая задача — независимая проверка выбора AI, полная сверка неоднозначных владельцев и сохранение контекста всех слоёв карты. Пилот не запускался.
