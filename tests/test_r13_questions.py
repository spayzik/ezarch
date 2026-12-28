"""Public R13 questions through the queue, independent of the model evaluator."""

from datetime import timedelta

import httpx
import pytest
from test_assistant_hybrid import ask
from test_core import client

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
