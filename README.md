# EzArch

Локальный демостенд. Статус и ограничения см. в docs/STATUS.md.

## Запуск

В чистом каталоге с Docker Compose v2 создайте локальный пароль один раз.

```bash
test -f .env || openssl rand -hex 24 | sed "s/^/DB_PASSWORD=/" > .env
docker compose --profile demo up --build
```

Откройте http://127.0.0.1:8766/map. Выберите A4, откройте интеграцию, затем Price. Для пустого реестра используйте профиль local с отдельным чистым томом. Профили предназначены только для локального стенда. Любой пользователь стенда может сменить роль. Данные хранятся в томе ezdata.

## Проверка на Linux, macOS или в WSL

Нужны Bash, Python 3.12+, Node.js 24 с npm и работающий Docker с Compose v2.
В корне репозитория выполните

```bash
npm ci --cache .cache/npm
npx playwright install chromium
npm run preflight
```

В Cloud уже есть системный Chromium. После npm ci используйте
`CHROMIUM_PATH=/usr/bin/chromium npm run preflight` без загрузки браузера.

Проверка сверяет синтетические данные в fixtures, запускает изолированный
PostgreSQL 16 без сети и публикации портов, проверяет запись и чтение
в транзакции и удаляет контейнер. Playwright проверяет интерактивность
локальной HTML-страницы. Проверки приложения добавляются отдельно.

## Работа с GitHub

Каждая следующая ветка начинается с проверенного коммита предыдущей.

| Этап | Ветка | Основа |
| --- | --- | --- |
| R1 | feature/r1-core | main |
| R2 | feature/r2-discovery | feature/r1-core |
| R3 | feature/r3-portfolio | feature/r2-discovery |
| R4 | feature/r4-monitoring | feature/r3-portfolio |
| R5 | feature/r5-ai-architect | feature/r4-monitoring |

После проверки каждого этапа зафиксируйте результат в Git, отправьте
рабочую ветку обычным push и сверьте SHA на GitHub. Для ревью используйте
Draft PR к основе этапа. Не применяйте force push. Слияние в main требует
отдельного согласования. Используйте только синтетические примеры,
не коммитьте секреты и корпоративные данные. CI не публикует приложение.
