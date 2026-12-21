# Сравнение интерфейсов R10 и R10.1

Chromium 156, профиль «Север», локальные данные. На двух стендах загружены сопоставимые анкеты ERP. «До» — исходный PR 7, «после» — кандидат из ветки feature/r101-enterprise-readiness. Каждый столбец содержит пару фактических PNG. Кадры отражают разное содержание, когда в исходной версии действия не было. Цель сравнения — доступность задачи и первичных сведений.

| Задача | 1440 × 900 | 1280 × 720 | 768 × 1024 | 390 × 844 |
|---|---|---|---|---|
| Карта A4 | [До](before/map-1440.png) · [После](after/map-1440.png) | [До](before/map-1280.png) · [После](after/map-1280.png) | [До](before/map-768.png) · [После](after/map-768.png) | [До](before/map-390.png) · [После](after/map-390.png) |
| Инцидент PROD | [До](before/incident-1440.png) · [После](after/incident-1440.png) | [До](before/incident-1280.png) · [После](after/incident-1280.png) | [До](before/incident-768.png) · [После](after/incident-768.png) | [До](before/incident-390.png) · [После](after/incident-390.png) |
| Импорт реестра | [До](before/import-1440.png) · [После](after/import-1440.png) | [До](before/import-1280.png) · [После](after/import-1280.png) | [До](before/import-768.png) · [После](after/import-768.png) | [До](before/import-390.png) · [После](after/import-390.png) |
| Расхождение владельцев | [До](before/conflict-1440.png) · [После](after/conflict-1440.png) | [До](before/conflict-1280.png) · [После](after/conflict-1280.png) | [До](before/conflict-768.png) · [После](after/conflict-768.png) | [До](before/conflict-390.png) · [После](after/conflict-390.png) |
| ИТ-портфель | [До](before/portfolio-1440.png) · [После](after/portfolio-1440.png) | [До](before/portfolio-1280.png) · [После](after/portfolio-1280.png) | [До](before/portfolio-768.png) · [После](after/portfolio-768.png) | [До](before/portfolio-390.png) · [После](after/portfolio-390.png) |
| Лицензионный договор | [До](before/licenses-1440.png) · [После](after/licenses-1440.png) | [До](before/licenses-1280.png) · [После](after/licenses-1280.png) | [До](before/licenses-768.png) · [После](after/licenses-768.png) | [До](before/licenses-390.png) · [После](after/licenses-390.png) |
| AI и источник | [До](before/assistant-1440.png) · [После](after/assistant-1440.png) | [До](before/assistant-1280.png) · [После](after/assistant-1280.png) | [До](before/assistant-768.png) · [После](after/assistant-768.png) | [До](before/assistant-390.png) · [После](after/assistant-390.png) |
| Сравнение замены | [До](before/scenario-1440.png) · [После](after/scenario-1440.png) | [До](before/scenario-1280.png) · [После](after/scenario-1280.png) | [До](before/scenario-768.png) · [После](after/scenario-768.png) | [До](before/scenario-390.png) · [После](after/scenario-390.png) |

[Ширина и прокрутка до](before/viewports.json) · [после](after/viewports.json) · [сценарий](../../../scripts/gallery-r101.mjs). На синтетических базах выполнены команды

```bash
TEST_BASE=http://127.0.0.1:8890/ GALLERY_FIXTURES=1 node scripts/gallery-r101.mjs before
TEST_BASE=http://127.0.0.1:8892/ GALLERY_FIXTURES=1 node scripts/gallery-r101.mjs after
```

Переменная GALLERY_FIXTURES разрешает создать две синтетические анкеты. Перед съёмкой запустите соответствующий worker. Для повторного запуска используйте отдельное рабочее дерево. Изображения перезаписываются. Проверены контактные листы всех восьми сценариев для каждого размера. В исходной съёмке история инцидента на телефоне находилась ниже видимой области, при повторе она показана с прокруткой. При переносе широкой камеры на планшет обрезался правый край. После разделения камер на 768 px помещаются все шесть систем. Исправление проверено повторной съёмкой. Дополнительно проверены масштаб открытого предпросмотра, длинные значения, два уровня Escape и ширина main. Отсутствие общей горизонтальной прокрутки не исключает внутренней прокрутки таблиц.

[Открытый инцидент ESB](../map-esb.png) · [ESB на телефоне](../map-esb-phone.png) · [Частичный перенос](../map-partial.png) · [Финансовый снимок](../ai-finance-1440.png) · [Источник Kafka](../feed-import-390.png) · [Состояние черновика](../form-instance-390.png).
