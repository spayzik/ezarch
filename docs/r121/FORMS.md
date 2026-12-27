# Охват форм и маршрутов

Инвентаризация JSX учитывает декларации и скрытые панели. Число деклараций не равно числу проверенных состояний. Снимки соответствуют указанным маршрутам и ролям.

| Компонент | Формы | Панели Sheet | Вкладки |
|---|---:|---:|---:|
| [AliasJournal](../../apps/web/AliasJournal.tsx) | 1 | 1 | 0 |
| [Assignments](../../apps/web/Assignments.tsx) | 1 | 0 | 0 |
| [Assistant](../../apps/web/Assistant.tsx) | 1 | 0 | 0 |
| [Catalog](../../apps/web/Catalog.tsx) | 1 | 0 | 0 |
| [ChangeEditor](../../apps/web/ChangeEditor.tsx) | 1 | 2 | 0 |
| [CostEntry](../../apps/web/CostEntry.tsx) | 1 | 1 | 0 |
| [Directory](../../apps/web/Directory.tsx) | 1 | 1 | 0 |
| [Discussion](../../apps/web/Discussion.tsx) | 1 | 0 | 0 |
| [Documents](../../apps/web/Documents.tsx) | 1 | 2 | 0 |
| [Evidence](../../apps/web/Evidence.tsx) | 0 | 2 | 0 |
| [Feeds](../../apps/web/Feeds.tsx) | 1 | 1 | 0 |
| [FieldPreview](../../apps/web/FieldPreview.tsx) | 1 | 1 | 0 |
| [FinanceImport](../../apps/web/FinanceImport.tsx) | 1 | 1 | 0 |
| [Impact](../../apps/web/Impact.tsx) | 2 | 1 | 0 |
| [ImportPreview](../../apps/web/ImportPreview.tsx) | 0 | 1 | 0 |
| [ImportWizard](../../apps/web/ImportWizard.tsx) | 2 | 1 | 0 |
| [IncidentForm](../../apps/web/IncidentForm.tsx) | 1 | 1 | 0 |
| [Initiatives](../../apps/web/Initiatives.tsx) | 3 | 1 | 0 |
| [InvoiceReconciliation](../../apps/web/InvoiceReconciliation.tsx) | 5 | 1 | 0 |
| [JobHistory](../../apps/web/JobHistory.tsx) | 0 | 1 | 0 |
| [Licenses](../../apps/web/Licenses.tsx) | 4 | 4 | 0 |
| [MapContext](../../apps/web/MapContext.tsx) | 0 | 1 | 0 |
| [MapFilters](../../apps/web/MapFilters.tsx) | 1 | 0 | 0 |
| [MapLayers](../../apps/web/MapLayers.tsx) | 1 | 0 | 0 |
| [MapViews](../../apps/web/MapViews.tsx) | 1 | 0 | 0 |
| [Monitoring](../../apps/web/Monitoring.tsx) | 1 | 1 | 0 |
| [Observations](../../apps/web/Observations.tsx) | 3 | 1 | 0 |
| [Onboarding](../../apps/web/Onboarding.tsx) | 1 | 1 | 0 |
| [Portfolio](../../apps/web/Portfolio.tsx) | 0 | 4 | 0 |
| [PrincipalAccess](../../apps/web/PrincipalAccess.tsx) | 1 | 1 | 0 |
| [Review](../../apps/web/Review.tsx) | 3 | 5 | 0 |
| [Scenario](../../apps/web/Scenario.tsx) | 1 | 0 | 0 |
| [Schedules](../../apps/web/Schedules.tsx) | 1 | 1 | 0 |
| [SourceFile](../../apps/web/SourceFile.tsx) | 1 | 0 | 0 |
| [SystemCard](../../apps/web/SystemCard.tsx) | 2 | 2 | 1 |
| [SystemProfile](../../apps/web/SystemProfile.tsx) | 2 | 2 | 0 |
| [Versions](../../apps/web/Versions.tsx) | 0 | 1 | 0 |
| [WorkspaceForm](../../apps/web/WorkspaceForm.tsx) | 1 | 0 | 0 |
| [main](../../apps/web/main.tsx) | 3 | 4 | 2 |

## Фактически открытые маршруты

| Роль и экран | До | После |
|---|---:|---:|
| аналитик · quality | 7 | 7 |
| финансист · costs | 7 | 7 |
| аналитик · imports | 7 | 7 |
| аналитик · systems | 7 | 7 |
| директор · portfolio | 7 | 7 |
| эксплуатация · monitoring | 7 | 7 |
| ИБ · settings | 7 | 0 |
| аналитик · assistant | 7 | 7 |
| аналитик · map | 7 | 7 |
| аналитик · integrations | 7 | 7 |

При первой повторной съёмке settings превысил 45 секунд. Отдельный проход axe по settings выполнен. Покрытие остальных ролей и всех комбинаций полей остаётся частичным. Запуск Chromium с viewport 720 × 450 и DPR 2 проверяет компоновку на узком логическом экране. Полный нативный масштаб браузера 200% и реальный скринридер не проверены.

## Применённые решения

Использованы Design Engineering и опубликованные материалы [UI Research из проекта](../../DESIGN.md). Разделение категорий и очереди следует принципу [Apple Split Views](https://developer.apple.com/design/human-interface-guidelines/split-views). В выделении строки и компактных фильтрах использованы идеи [Linear Display options](https://linear.app/docs/display-options) и [SAP Fiori List Report](https://experience.sap.com/fiori-design-web/list-report/). Группы сумм опираются на [GOV.UK Summary list](https://design-system.service.gov.uk/components/summary-list/). При открытии, Escape и восстановлении фокуса проверялся сценарий [WAI APG Dialog](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/). Наблюдения из предыдущего исследования не считаются новым просмотром закрытых приложений.

Проверено семь размеров на основных маршрутах и отдельный прогон axe-core 4.10.3 при DPR 2, viewport 720 × 450. [Журнал axe](evidence/axe.json) · [геометрия панели](evidence/panels.json) · [парные снимки](gallery/README.md)
