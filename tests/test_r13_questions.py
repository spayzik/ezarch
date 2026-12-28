"""Public R13 questions through the queue, independent of the model evaluator."""

from datetime import timedelta

import httpx
import pytest
from test_assistant_hybrid import ask
from test_core import client, post

from apps.api.assistant import select_local_intent
from apps.api.core import tx
from apps.api.main import seed


def test_questions_against_published_registry(monkeypatch):
    monkeypatch.delenv("LLM_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    with tx() as c:
        seed(c, "enterprise", include_routes=True)
        today = c.execute("select current_date d").fetchone()["d"]
        c.execute(
            "update licenses set terms=jsonb_set(terms,'{renewal}',to_jsonb(%s::text)) where contract='CRM-24'",
            ((today + timedelta(days=90)).isoformat(),),
        )
        # One visible issue for owner coverage. No placeholder is treated as an owner.
        c.execute("update systems set data=data-'owner_group' where id='DOC'")

    def check(role, question, tool, source, *facts, **scope):
        result = ask(role, question, **scope)
        assert result.get("tool") == tool and result["routing"] == "local", result
        assert result["outcome"] == "answer" and result["revision"] == 1
        assert any(
            url.startswith(source) and all(phrase in text for phrase in facts)
            for text, url in result["facts"]
        ), result
        return result

    check(
        "analyst",
        "Какие системы связаны с 1С ERP?",
        "system_flows",
        "/integrations/",
        "ESB",
        "ERP",
    )
    check(
        "analyst",
        "Откуда приходит purchasePrice?",
        "trace_field",
        "/contracts?",
        "F-A3",
        "Price",
        "F-A4",
        "purchasePrice",
    )
    process = check(
        "ops",
        "Какие процессы остановятся при отключении ESB?",
        "search_processes",
        "/processes/",
        "Формирование коммерческого предложения",
        "SLA",
        "RTO",
    )
    assert "не доказывает" in process["gap"]
    check(
        "director",
        "Какие системы дублируют функции CRM?",
        "compare_capabilities",
        "/portfolio?",
        "CPQ",
        "CRM",
    )
    renew = check(
        "finance",
        "Покажи договоры, которые заканчиваются через 90 дней",
        "license_review",
        "/costs?",
        "CRM-24",
        (today + timedelta(days=90)).isoformat(),
    )
    assert "не подтверждает окончание" in renew["gap"]
    assert ask("finance", "Какие договоры истекают в ближайшие 89 дней?")["facts"] == []
    check(
        "director",
        "Где мы можем сократить расходы?",
        "license_review",
        "/portfolio?",
        "1600000 ₽",
        "подтверждено 0 ₽",
    )
    check(
        "analyst",
        "У каких систем нет ответственных?",
        "search_catalog",
        "/systems/DOC",
        "не назначена команда",
    )
    check(
        "architect",
        "Какие интеграции изменились за последний месяц?",
        "system_flows",
        "/integrations/INT-142",
        "ERP",
    )
    check(
        "architect",
        "Покажи на карте все зависимости выбранной системы",
        "system_flows",
        "/systems/ERP",
        "ERP",
        entity="ERP",
        entity_kind="system",
    )
    assert (
        ask("architect", "Покажи на карте зависимости выбранной системы")["outcome"]
        == "clarify"
    )
    proof = check(
        "director",
        "Сколько мы действительно сэкономили?",
        "license_review",
        "/portfolio?",
        "подтверждено 0 ₽",
    )
    path = "assistant/snapshots/" + proof["snapshot"].split("=")[-1]
    assert (
        client.get("/api/v1/" + path, headers={"X-Demo": "director"}).json()[
            "evidence"
        ]["facts"]
        == proof["facts"]
    )
    assert (
        client.get("/api/v1/" + path, headers={"X-Demo": "finance"}).status_code == 404
    )
    assert ask("reader", "Сколько удалось сэкономить?").get("error")
    with tx() as c:
        c.execute(
            "insert into finance_scopes(actor,domains,changed_by) values('director',array['Учёт'],'finance')"
        )
    assert (
        client.get("/api/v1/" + path, headers={"X-Demo": "director"}).status_code == 404
    )
    restricted = ask("director", "Сколько удалось сэкономить?")
    assert restricted["facts"] == [] and "CRM" not in str(restricted)
    assert not ask("director", "Договоры с продлением через 90 дней")["facts"]


@pytest.mark.parametrize(
    "status,delay,retries",
    [(503, "0", 1), (429, "0", 1), (429, "3600", 0), (401, "0", 0)],
)
def test_retry_provider_only_on_short_temporary_rejection(
    monkeypatch, status, delay, retries
):
    sent = []

    def respond(url, **kwargs):
        sent.append(kwargs)
        return httpx.Response(
            200 if len(sent) > 1 else status,
            request=httpx.Request("POST", url),
            headers={"Retry-After": delay},
            json={"choices": [{"message": {"content": "1"}}]},
        )

    monkeypatch.setattr(httpx, "post", respond)

    def call():
        return select_local_intent(
            "http://127.0.0.1:8888/v1",
            "local",
            "Откуда productRef?",
            ["trace_field"],
            "productRef",
        )

    if retries:
        assert call() == ("trace_field", "productRef")
        assert sent[1]["timeout"] < sent[0]["timeout"]
    else:
        with pytest.raises(httpx.HTTPStatusError):
            call()
    assert len(sent) == 1 + retries
    assert sent[0]["json"]["chat_template_kwargs"]["enable_thinking"] is False


def test_field_schema_and_route_roles_are_not_interchangeable():
    with tx() as c:
        seed(c, include_routes=True)
    for question in [
        "Уточните тип данных для Price на шаге A3",
        "Какой тип у поля Price по контракту?",
    ]:
        answer = ask("analyst", question, include_objects=True)
        assert answer["tool"] == "trace_field"
        assert any(
            "Decimal(18,2)" in fact and link.startswith("/data/FLD-31?")
            for fact, link in answer["facts"]
        )
    answer = ask("analyst", "Покажи происхождение effectiveDate", include_objects=True)
    assert answer["facts"][0][1] == "/contracts?flow=F-A4&revision=1"
    assert any(
        "PriceDate" in fact and link == "/contracts?flow=F-A3&revision=1"
        for fact, link in answer["facts"]
    )
    linked = ask(
        "analyst",
        "Какие изменения затронет переименование Currency на стороне источника?",
    )
    assert linked["tool"] == "impact_analysis" and any(
        "currencyCode" in x for x, _ in linked["facts"]
    )
    assert (
        ask("analyst", "Куда передают значение quantity из F-A1?")["resolved_argument"]
        == "FLD-12"
    )
    assert (
        ask("analyst", "Куда передают значение quantity из F-B1?")["outcome"]
        == "clarify"
    )
    assert (
        ask("analyst", "Откуда приходит значение effectiveDate в DealSystem?")[
            "resolved_argument"
        ]
        == "FLD-43"
    )
    assert (
        ask("analyst", "Какие поля передаются на шаге A1 или A2?")["outcome"]
        == "clarify"
    )
    route = ask("analyst", "Поток A3 направлен в DealSystem? Покажи концы потока.")
    assert route["tool"] == "describe_flow" and "ERP → ESB" in route["facts"][0][0]
    assert (
        ask("sales_reader", "Поток A3 направлен в DealSystem? Покажи концы потока.")[
            "facts"
        ]
        == []
    )


def test_named_system_and_missing_document_marker(monkeypatch):
    with tx() as c:
        seed(c, include_routes=True)
    assert post(
        "documents",
        "analyst",
        {
            "system_id": "ERP",
            "title": "Порядок",
            "source": "DEMO",
            "body": "Запрос Иней направляется группе поддержки.",
        },
    ).is_success
    monkeypatch.setenv("LLM_URL", "http://127.0.0.1:8888/v1")
    monkeypatch.setenv("LLM_MODEL", "controlled")
    monkeypatch.setattr(
        httpx, "post", lambda *a, **kw: pytest.fail("Unnecessary model generation")
    )
    assert (
        ask("analyst", "Найдите нужный фрагмент в документах")["outcome"] == "clarify"
    )
    docs = ask("analyst", "Что сказано в инструкции про Иней?")
    assert any(
        "Иней" in fact and href.startswith("/documents/")
        for fact, href in docs["facts"]
    )
    assert (
        ask("reader", "Кто отвечает за систему Склад?")["facts"][0][1] == "/systems/WMS"
    )
    assert not ask("sales_reader", "Кто отвечает за систему Склад?")["facts"]


def test_object_questions_preserve_field_scope_and_selected_endpoints():
    with tx() as c:
        seed(c, include_routes=True)
        c.execute(
            "update systems set data=data || jsonb_build_object('name','QuoteDesk') where id='CPQ'"
        )
    answer = ask("analyst", "Кто мастер поля PriceDate из F-A3?", include_objects=True)
    assert any(
        "ERP" in line and url.startswith("/data/FLD-33?")
        for line, url in answer["facts"]
    )
    impact = ask(
        "analyst",
        "Что затронет смена формата у выбранного поля?",
        entity_kind="field",
        entity="FLD-32",
    )
    assert any(
        "currencyCode" in line and url.startswith("/contracts?flow=F-A3&")
        for line, url in impact["facts"]
    )
    assert (
        ask("analyst", "Какой тип поля absentKey в потоке F-A3?")["outcome"]
        == "no_data"
    )
    assert ask("reader", "Какой тип поля Currency в потоке F-A3?").get("error")
    # The auditor starts with no granted domain. This must not change for demos.
    masked = ask("auditor", "Кто мастер у PriceDate?", include_objects=True)
    assert not masked["facts"]
    flows = ask(
        "reader", "Назови исходящие потоки в ERP", entity="ESB", entity_kind="system"
    )
    assert flows["facts"] and all("ESB → ERP" in line for line, _ in flows["facts"])
    assert (
        ask("reader", "Кто отвечает за шаг а3 в INT-142?")["resolved_argument"]
        == "F-A3"
    )
    assert (
        ask("finance", "Посчитай TCO конкретной системы без кода")["outcome"]
        == "clarify"
    )
    assert ask("finance", "Плановые расходы на QuoteDesk")["resolved_argument"] == "CPQ"
    assert ask("director", "Сравни возможности CRM и CPQ")["outcome"] == "answer"
    service = ask("ops", "Какие сервисы затронул инцидент erp-01?", environment="PROD")
    assert any(
        "Закупочная цена" in line and url.startswith("/monitoring?env=PROD&")
        for line, url in service["facts"]
    )
    assert not ask(
        "ops", "Какие сервисы затронул инцидент erp-01?", environment="TEST"
    )["facts"]


def test_transformation_question_preserves_requested_direction():
    with tx() as c:
        seed(c, include_routes=True)
    for question, tool in (
        ("Какой стандарт используется при маппинге на effectiveDate?", "trace_field"),
        ("Объясни правило преобразования для effectiveDate", "trace_field"),
        (
            "Где используется исходный реквизит PriceDate на следующем шаге преобразования?",
            "impact_analysis",
        ),
        ("Что получит потребитель PriceDate после преобразования?", "impact_analysis"),
        (
            "У PriceDate меняется тип. Покажи получающее поле и преобразование",
            "impact_analysis",
        ),
    ):
        result = ask("analyst", question)
        assert result["tool"] == tool
        assert any(
            "PriceDate" in fact and "effectiveDate" in fact
            for fact, _ in result["facts"]
        )
    missing = ask("analyst", "Кто потребляет поле unusedCaption после преобразования?")
    assert missing["tool"] == "impact_analysis" and missing["facts"] == []
