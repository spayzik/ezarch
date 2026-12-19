Локальный профиль запускается по README. Проверьте docker compose --profile demo ps -a, затем docker compose --profile demo logs migrate seed api worker. Мигратор и seed должны выйти с кодом 0. GET /api/v1/ready проверяет доступность БД. Для восстановления в отдельную новую БД выполните в Bash

```bash
set -eo pipefail
docker compose exec -T db createdb -U postgres ezarch_restore
docker compose exec -T db pg_dump -U postgres -Fc ezarch | docker compose exec -T db pg_restore -U postgres -d ezarch_restore --exit-on-error
docker compose exec -T db psql -U postgres -d ezarch_restore -c 'select rev,(select count(*) from systems),(select count(*) from flows),(select count(*) from fields) from org'
```

Команда проверена на синтетической базе. Для долговременной копии сохраните выход pg_dump в защищённый файл вне репозитория и передайте его через stdin в pg_restore.

Миграция 005 сохраняет текущее состояние контрактов как исходный снимок. Перед обновлением сделайте резервную копию. Согласованные, но ещё не опубликованные проекты и проекты на рассмотрении снова станут черновиками. Старые решения останутся в events под действием review_reset. Потребуется повторное согласование. При дублирующихся путях полей в одном потоке миграция завершится ошибкой, нужна сверка исходных данных.

Для локального стенда мониторинга задайте PROMETHEUS_URL как адрес доступного контейнеру тестового Prometheus и GRAFANA_URL как базовый адрес локальной панели без параметров и учётных данных. В роли эксплуатации откройте /monitoring, выберите окружение и настройте код системы, экземпляр, метку instance, порог свежести и UID панели. Метка environment передаётся по выбранному окружению. Панель должна принимать переменные instance и environment. Для строк инцидента интервал охватывает события этого экземпляра с запасом 5 минут, иначе показываются последние 30 минут. Запрос Prometheus ограничен окном 24 часа, при отсутствии образцов за это время выводится отсутствие наблюдений.
