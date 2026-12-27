# Установка R12

Требуются Docker с Compose v2, Python 3, curl, flock и оболочка Bash. Запуск проверяется в Linux. Astra Linux 6.3 требует отдельного испытания на согласованном образе с версиями Docker, Compose и PostgreSQL. Версию ОС фиксируют командой `cat /etc/os-release`, затем выполняют preflight, чистый запуск, миграцию и восстановление.

## Demo

```bash
./scripts/r12-stand.sh demo doctor
./scripts/r12-stand.sh demo up
./scripts/r12-stand.sh demo status
./scripts/r12-stand.sh demo stop
```

По умолчанию используется изолированный проект `ezarch-r12-demo` на loopback:56711, PostgreSQL на loopback:56551. Синтетический ландшафт Enterprise можно заменить базовым набором через явное `EZ_DATASET=north` на **отдельном чистом проекте**. Для второго стенда задайте другое имя с префиксом `ezarch-r12-` через `R12_PROJECT` и другие локальные порты `EZ_PORT`, `EZ_PG_PORT`. Файл секретов создаётся с правами 0600 в `.cache/r12/<проект>`. Остановка сохраняет том базы. Порты привязаны к loopback.

## Чистый Enterprise

Скопируйте [пример конфигурации](../../examples/r12-enterprise.env.example) в закрытое расположение, права 0600, и задайте проверенные значения OIDC и TLS. Сертификат приложения подписан цепочкой, которую доверяет тестовый браузер. Закрытый ключ TLS читается пользователем контейнера API, UID 65534. В команде ниже CA — сертификат, проверяющий готовность приложения.

```bash
export R12_ENTERPRISE_ENV=/secure/ezarch-r12.env
export R12_TLS_CA=/secure/ezarch-test-ca.pem
export R12_TLS_HOST=ezarch.test
./scripts/r12-stand.sh enterprise doctor
./scripts/r12-stand.sh enterprise up
./scripts/r12-stand.sh enterprise status
```

Миграции выполняются до запуска API и worker. База остаётся без бизнес-данных и демонстрационного входа. Первую роль оператор выдаёт локально по проверенному `sub` через `python -m apps.api.provision analyst` в контейнере API. Источники и модель выключены в стандартном запуске. Для подключения разрешённой локальной модели и мониторинга применяются отдельные файлы Compose. [OIDC](../OIDC.md) · [Модель](../MODEL.md)

## Стенд с малым диском

Используйте только доверенный локальный базовый образ с тем же lockfile и зависимостями. Соберите UI из чистого checkout. Скопируйте `migrations`, `apps/api` и `apps/web/dist` в отдельную папку артефактов. Подготовьте read-only файлы для пользователя контейнера по проверенному методу из [R11](../r11/RUNBOOK.md). Генератор Compose override использует переданную ему папку. Для режима `enterprise` задайте тот же режим в генераторе.

```bash
python3 scripts/r11-artifact-override.py demo /checked/artifacts > /checked/demo-override.yaml
R12_BASE_IMAGE=verified-local-base:tag \
R12_ARTIFACT_OVERRIDE=/checked/demo-override.yaml \
  ./scripts/r12-stand.sh demo up
```

При штатном выпуске используйте сборку кандидата в GitHub Actions. Метод с локальными артефактами сохраняет изоляцию и позволяет проверить ту же версию исходников, когда Docker VFS ограничен диском.
