# R12.9 · реальный локальный контур телеметрии

Проверены официальные Prometheus 3.5.0 и Grafana 12.3.0-ubuntu. Это раздельные нативные процессы на loopback, с синтетическим self-scrape и собственной временной SQLite Grafana. Версии совпадают с Compose. Штатный набор настроек и dashboard взяты из `infra/telemetry`, изменены только локальные порты и пути. Подключение рабочих корпоративных источников не выполнялось.

## Доказательства

- `prometheus-up.json` · Prometheus самостоятельно собрал `up=1` с `telemetry-demo` в TEST.
- `prometheus-adapter-result.json` · функция EzArch `observe()` подтвердила доступность, отсутствие данных PROD, отказ сбора TEST и восстановление TEST. Для отказа локальный Prometheus перечитал свой конфиг с неверным scrape path. После него восстановлен прежний конфиг.
- `grafana-adapter-result.json` и `grafana-datasource-query.json` · реальная Grafana провела запрос через установленный datasource к реальному Prometheus, получен `up=1`. Dashboard `ezarch-local` автоматически загружен из файла проекта.
- `ezarch-dashboard-link.txt` · ссылка сформирована функцией EzArch `grafana()` из двух синтетических событий TEST. Событие PROD не попало в диапазон. Проверены UID, границы интервала и параметры окружения.
- `grafana-layer-extract.txt`, `grafana-frontend-extract.json` · проверены SHA-256 слоёв OCI; 220 676 670 байт браузерных файлов установлены полностью, без пропусков.

Локальные параметры выключают репортинг, обновления, автоматическую установку плагинов и создание административной учётки. Native-процессы прослушивают только `127.0.0.1:19091` и `127.0.0.1:13331`. Первый запуск Grafana с неполным набором файлов потребовал добавить официальные шаблоны `public/emails`. Запрос публичного ключа для проверки подписи, предпринятый штатно на успешном запуске, был отвергнут сетевым контуром 403 и не повлиял на health, dashboard или запрос. Для изолированного воспроизведения в скрипте также запрещено скачивание ключа. Разрешение неподписанных плагинов не включалось.

## Воспроизведение

Вычислительная среда Linux amd64. Используйте отдельную рабочую папку. Исходники EzArch расположены в `/workspace/ezarch-r12`.

```bash
origin=https://github.com/prometheus/prometheus/releases/download/v3.5.0
curl -fsSL "$origin/sha256sums.txt" | grep ' prometheus-3.5.0.linux-amd64.tar.gz$' > prometheus.sha256
curl -fsSL "$origin/prometheus-3.5.0.linux-amd64.tar.gz" -o prometheus-3.5.0.linux-amd64.tar.gz
sha256sum -c prometheus.sha256
mkdir -p prometheus
tar -xzf prometheus-3.5.0.linux-amd64.tar.gz -C prometheus --strip-components=1 prometheus-3.5.0.linux-amd64/prometheus
sed 's/localhost:9090/127.0.0.1:19091/g' /workspace/ezarch-r12/infra/telemetry/prometheus.yml > prometheus-native.yml
prometheus/prometheus --config.file=prometheus-native.yml --storage.tsdb.path=./prometheus-data --storage.tsdb.retention.time=1h --web.listen-address=127.0.0.1:19091 &
prometheus_pid=$!
PYTHONPATH=/workspace/ezarch-r12 DB_PASSWORD=telemetry-test-unused /workspace/ezarch/.venv/bin/python check_prometheus_adapter.py "$prometheus_pid"
```

Получите анонимный pull-токен публичного репозитория Grafana и передавайте только в заголовке HTTPS запроса к реестру. Извлечение потоковое, проверка SHA-256 производится до запуска. В списке указаны проверенные слои linux/amd64 образа `grafana/grafana:12.3.0-ubuntu`.

```bash
set -o pipefail
token=$(curl -fsS 'https://auth.docker.io/token?service=registry.docker.io&scope=repository:grafana/grafana:pull' | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
fetch_layer() {
    curl -fsSL -H "Authorization: Bearer $token" "https://registry-1.docker.io/v2/grafana/grafana/blobs/sha256:$1"
}
bin=9bea4f9077d642ce91be441fd54eadb0fd20b1b1644784b65198e3fd2ed11747
conf=cb9da0aec57835357f73d1528bb483e128d6dac68a47329e730843d69ff126b2
assets=a7f42e62cfe8b94454a42935294454e1273f82450ae526845700de2e9d1dd30e
for digest in "$bin" "$conf" "$assets"; do fetch_layer "$digest" | python3 extract_grafana.py "$digest"; done
fetch_layer "$assets" | python3 extract_grafana_frontend.py "$assets"
unset token
mkdir -p grafana-provisioning/{datasources,dashboards} dashboards grafana-data grafana-plugins grafana-logs
sed 's|http://prometheus:9090|http://127.0.0.1:19091|' /workspace/ezarch-r12/infra/telemetry/source.yaml > grafana-provisioning/datasources/source.yaml
sed "s|/etc/ezarch|$PWD/dashboards|" /workspace/ezarch-r12/infra/telemetry/provider.yaml > grafana-provisioning/dashboards/provider.yaml
cp /workspace/ezarch-r12/infra/telemetry/dashboard.json dashboards/dashboard.json
./launch-grafana.sh &
grafana_pid=$!
./check-grafana.sh
PYTHONPATH=/workspace/ezarch-r12 DB_PASSWORD=telemetry-test-unused GRAFANA_URL=http://127.0.0.1:13331 /workspace/ezarch/.venv/bin/python check-grafana-link.py
node check-grafana-browser.mjs
```

По окончании собственной проверки завершите только процессы `$prometheus_pid` и `$grafana_pid`. Проверка не требует корпоративных данных, OIDC или Docker volumes.

В браузере подтверждены HTTP 200 и открытие нужного dashboard по ссылке EzArch с параметрами среды, экземпляра и интервала. Первый строгий браузерный тест не дождался запроса панели за 75 секунд. Тот же запрос панели по штатному `/api/ds/query` отдельно вернул HTTP 200, один кадр и 128 синтетических точек с `up=1`. Доказательства: `grafana-browser-diagnostic.json/png` и `grafana-panel-query-summary.json`. Отрисовка графика засчитывается только при наличии успешного `grafana-browser-result.json`.

Повторная строгая проверка Chromium **PASS** с таймаутом ожидания 130 секунд. Браузер открыл ссылку EzArch, получил успешный `/api/ds/query` с точкой `up=1`, показал панель «Доступность источника» и снял видимый график. Не было заблокированных внешних браузерных запросов. См. `grafana-browser-result.json`, `grafana-browser-api-requests.json`, `grafana-dashboard.png`. Снимок открыт и проверен вручную. Ранее неудавшиеся попытки сохраняются отдельно, текущий удачный прогон их не заменяет.
