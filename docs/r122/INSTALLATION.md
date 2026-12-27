# Установка и восстановление EzArch R12.2

Собирайте из одного архива. Проверьте SHA-256 по внешнему файлу поставки. Не распаковывайте поверх работающего проекта. Исходная схема 037 обновляется через 038 (решения реестра) и 039 (процессы). До обновления остановите приём изменений и worker, сделайте проверенный снимок.

## Windows 10 и 11

Понадобятся Docker Desktop с движком Linux containers, Compose v2, Windows PowerShell, доступ к реестрам образов и пакетов при сборке. Используйте доверенную локальную папку без чужого файла .env. Лаунчер проверяет локальный именованный канал Docker и свободные порты. Конфигурация создаётся однократно под %LOCALAPPDATA%\EzArch в каталоге проекта. Если политика организации блокирует PowerShell, передайте файлы администратору для проверки и подписи.

| Профиль | Запуск из cmd | Назначение |
|---|---|---|
| Demo | START-EZARCH.bat | Синтетика, http://127.0.0.1:56721, PostgreSQL 56571 |
| Empty | START-EZARCH.bat Empty | Чистая организация, http://127.0.0.1:56722, PostgreSQL 56572 |
| Enterprise | START-EZARCH.bat Enterprise | HTTPS 56723, обязательны согласованные OIDC, сертификат и локальное имя |

Первые два профиля используют учебное переключение ролей. В них запрещены служебные данные. Для последнего задайте EZARCH_ENTERPRISE_ENV с путём к закрытой конфигурации по examples/r12-enterprise.env.example и EZ_ORIGIN с HTTPS-адресом на 56723. Имя должно указывать на loopback, сертификат должен быть доверенным. Значения origin и redirect URI должны совпадать с параметрами клиента IdP. Внешние источники не включайте до проверки прав.

STATUS-EZARCH.bat, BACKUP-EZARCH.bat и STOP-EZARCH.bat принимают такое же имя профиля. Остановка сохраняет том. Скрипт копирования проверяет каталог pg_restore и размер файла. До принятия резервной копии восстановите её в отдельную базу. Реальный Docker Desktop на Windows не проверен. CI исполняет PowerShell с подменёнными Docker и HTTP, а Linux CI запускает настоящий Compose.

## Linux

Из корня архива в Bash с curl, flock, Docker и Python 3 выполните следующие команды. Сохраните переменные для повторных вызовов. Порты и проект отделены от старого R12.

```bash
export R12_PROJECT=ezarch-r12-rc122 EZ_PORT=56731 EZ_PG_PORT=56581
bash scripts/r12-stand.sh demo doctor
bash scripts/r12-stand.sh demo up
curl -fsS http://127.0.0.1:56731/api/v1/ready
bash scripts/r12-stand.sh demo status
bash scripts/r12-stand.sh demo backup "$HOME/ezarch-r122.dump"
bash scripts/r12-stand.sh demo restore "$HOME/ezarch-r122.dump" restore_r122
bash scripts/r12-stand.sh demo stop
```

Исполняемый бит скриптов должен сохраниться. При распаковке с потерей прав выполните `chmod u+x scripts/*.sh`. Установка пустого профиля в новой папке проекта через Compose, без скриптов GNU, применима также в Docker Desktop на macOS. Нужны openssl и Bash. Не меняйте файл секрета после создания.

```bash
umask 077
mkdir -p .cache
test -e .cache/r122-empty.env || (set -C; echo "DB_PASSWORD=$(openssl rand -hex 32)" >.cache/r122-empty.env)
export EZ_PORT=56732 EZ_PG_PORT=56582 EZ_IMAGE=ezarch-empty-122 EZ_FEEDS='[]' LLM_URL='' GRAFANA_URL='' PROMETHEUS_URL=''
unset DB_PASSWORD
docker build -t "$EZ_IMAGE" .
docker compose --env-file .cache/r122-empty.env -p ezarch-empty-122 --profile local up --no-build -d --wait
docker compose --env-file .cache/r122-empty.env -p ezarch-empty-122 --profile local ps
```

Для остановки используйте последнюю команду с stop вместо ps. Корпоративный профиль описан в [инструкции R12](../r12/INSTALLATION.md). Проверка этой сборки на Astra Linux и macOS не выполнена.

## Схема

```text
Браузер ── HTTPS / OIDC ── FastAPI ── PostgreSQL
                             │         ├─ реестр, договоры, доказательства
                             │         ├─ проекты, подписи, ревизии, аудит
                             │         └─ очередь jobs ← worker
                             └─ защищённые инструменты ← выбор без модели
                                                     ← разрешённая LLM
```

Проверяйте readiness, ошибки worker, очередь, лимиты PostgreSQL и свежесть сигналов. При инциденте остановите новые записи и опросы, снимите ещё одну полную копию. Сравните восстановленный экземпляр через scripts/r11-compare-db.py с источником на момент снимка, включая последовательности и ограничения. Отдельно сверьте журнал поздних решений, подписи, права, денежные суммы и печатные формы. Возобновляйте работу только после проверки чтения и пробной записи на изолированной копии. Откат DDL не восстанавливает пользовательские решения.
