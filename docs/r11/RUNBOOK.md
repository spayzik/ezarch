# R11 · запуск и восстановление

## Профили стенда

Требуются Docker, Compose v2, Python 3, OpenSSL, curl и flock. Для локальных браузерных тестов добавьте Chromium и зависимости из npm lockfile. Проверки в этом цикле относятся к Linux стенда. Целевая Astra Linux требует отдельной проверки.

```bash
./scripts/r11-stand.sh demo up
./scripts/r11-stand.sh demo status
./scripts/r11-stand.sh demo stop
```

Demo использует синтетический «Север». По умолчанию слушает 127.0.0.1:56611, PostgreSQL слушает 127.0.0.1:56521. Префикс проекта `ezarch-r11-demo`. Для дополнительного стенда задайте другое имя `R11_PROJECT=ezarch-r11-имя` латиницей и свободные `EZ_PORT`, `EZ_PG_PORT`. База `ezarch` принадлежит тому же проекту и выделенному тому.

```bash
R11_ENTERPRISE_ENV=/secure/r11-oidc.env \
R11_TLS_CA=/secure/issuer-ca.pem R11_TLS_HOST=ezarch.test \
./scripts/r11-stand.sh enterprise up
```

Enterprise использует отдельный том, порт 56612 на loopback и PostgreSQL без публикуемого порта. Файл окружения оператора содержит HTTPS `EZ_ORIGIN`, `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` и `TLS_DIR`. Ключ TLS читается только пользователем контейнера API, сертификат должен соответствовать `R11_TLS_HOST`. Сгенерированные значения для БД и сеансов сохраняются в `.cache/r11/<проект>/secrets.env` с правами 0600. Не включайте этот файл в пакет. Сервис готовит схему, оставляет чистую организацию и отвечает `{"ok":1}` по TLS. Сеанс создаётся через назначенный OIDC. Назначение первой роли — локальная команда `python -m apps.api.provision analyst` в контейнере API. Команда интерактивно принимает проверенный `sub`, секреты ей передавать не требуется. Порядок ролей и настройки клиента приведены в [OIDC](../OIDC.md).

Повтор `up` применяет идемпотентную миграцию и использует прежние секреты и тома. Для `stop` и `status` Enterprise передайте тот же `R11_ENTERPRISE_ENV`. Стартовые профили отключают внешние опросы, Grafana, Prometheus и модель. На Enterprise подключение каждого сервиса оформляется отдельной операторской конфигурацией после проверки.

## Контур

```mermaid
flowchart LR
  Browser[Chromium] --> API[FastAPI и React]
  Browser --> OIDC[Разрешённый OIDC]
  API --> PG[(PostgreSQL)]
  Worker[Worker] --> PG
  Worker --> Feeds[Read-only источники]
  Worker --> Model[Локальная модель]
  API --> ACL[Проверка прав Jira и Confluence]
  Worker --> ACL
```

POST /api/v1/assistant ставит задание в очередь. Просмотр, расчёт и выдача выполняются в доступном контексте. Очередь и история сверки находятся в PostgreSQL. По штатным интерфейсам проверяйте `/api/v1/ready`, задержку ответа, число заданий по статусу и возраст последнего успеха источника. Проверяйте здоровье Docker, CPU, RSS, свободное место и открытые транзакции. При аварии сохраняйте ID задания и ID запроса без содержимого комментариев, секретов и исходных документов.

## Резервирование, проверка и переключение

На одноразовой копии остановите запись и worker, оставьте PostgreSQL работающим. Для команд используйте уже настроенный `docker compose -p <проект> ...` с параметрами того же стенда. Пример для локального синтетического Demo

```bash
umask 077
export EZ_IMAGE=ezarch-r11-demo:local
dc=(docker compose --env-file .cache/r11/ezarch-r11-demo/secrets.env -p ezarch-r11-demo --profile demo)
"${dc[@]}" stop api worker
"${dc[@]}" exec -T db pg_dump -U postgres -Fc ezarch > ./r11-snapshot.dump
"${dc[@]}" exec -T db createdb -U postgres ezarch_restore_test
time "${dc[@]}" exec -T db pg_restore -U postgres --exit-on-error -d ezarch_restore_test < ./r11-snapshot.dump
"${dc[@]}" run --rm --no-deps -T api python - ezarch ezarch_restore_test < scripts/r11-compare-db.py
```

Проверка перечисляет таблицы автоматически и сравнивает значения, последовательности, колонки, ограничения, индексы, функции и триггеры в public. Содержимое строк не выводится. Дамп храните отдельно с ограниченным сроком доступа. Перед переключением поднимите API и worker на восстановленной копии со своим секретом и адресом. Повторите отрицательные проверки прав, сверку финансов и открытие источника в браузере. Выполните одну контролируемую новую запись и убедитесь, что последовательность заняла свободный ID. Затем проверьте очередь после повторного запуска worker.

Для отката после записи остановите ввод и опросы, снимите новый дамп, восстановите базу прежней версии отдельно, сверьте поздние оплаты, роли и решения с журналом новой базы. Переключите приложение только по результатам сверки. Команда `alembic downgrade 033` удаляет таблицу сверок. Её проверяют на одноразовой базе, отдельно от восстановления.

### Повтор на стенде с ограниченным диском

На этом стенде Docker VFS исчерпал место при повторной сборке. Чистый checkout прошёл сборку на хосте. С теми же зафиксированными зависимостями профиль поднят на существующем базовом образе через read-only монтирование миграций, API и собранного UI. Данные и конфигурация проекта отделены от этих файлов. Скрипт предназначен для воспроизведения стенда. При штатном выпуске используется свежий Docker-образ из CI.

```bash
bundle=/path/to/r11-checked-artifacts
mkdir -p "$bundle"
cp -R migrations apps/api apps/web/dist "$bundle/"
chmod -R a+rX "$bundle"
python3 scripts/r11-artifact-override.py demo "$bundle" > /path/to/demo-artifacts.yaml
EZ_IMAGE=ezarch-r11-demo:local EZ_PORT=56611 EZ_PG_PORT=56521 \
  docker compose -p ezarch-r11-demo --profile demo \
  --env-file .cache/r11/ezarch-r11-demo/secrets.env \
  -f compose.yaml -f /path/to/demo-artifacts.yaml up --no-build -d --wait
```

Для Enterprise используйте `enterprise` в генераторе, прежний файл конфигурации OIDC, файл локальных секретов Enterprise и `compose.oidc.yaml`. Проверьте TLS и готовность теми же командами из профиля Enterprise. При остановке worker принимает SIGTERM, завершает взятую работу и прекращает забирать новые задания. Compose даёт до 75 секунд на завершение. При аварийном завершении следующий worker использует прежнюю политику аренды и повтора.
