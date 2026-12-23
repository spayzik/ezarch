import json

import httpx
import pytest
from fastapi import HTTPException
from test_core import post

from apps.api.assistant import candidates, choose, execute, run
from apps.api.core import tx
from apps.api.worker import work


def setup_catalog():
    assert post("setup", data={"demo": True, "name": "Стенд", "domain": "D"}).is_success


def test_direction_uses_context_not_demo_identifiers():
    setup_catalog()
    with tx() as c:
        c.execute(
            """update fields set data=data || '{"path":"contractStart"}'::jsonb where id='FLD-31'"""
        )
        c.execute(
            """update fields set data=data || '{"path":"renewalStart"}'::jsonb where id='FLD-41'"""
        )
    assert candidates("analyst", ["contractStart"], "Откуда contractStart?") == {
        "trace_field"
    }
    assert candidates("analyst", ["contractStart"], "contractStart") == {
        "impact_analysis"
    }
    assert candidates("analyst", ["renewalStart"], "Куда попадает renewalStart?") == {
        "impact_analysis"
    }
    assert candidates(
        "analyst", ["contractStart", "TEST"], "Потребители contractStart в TEST"
    ) == {"impact_analysis"}
    with pytest.raises(HTTPException):
        candidates("reader", ["XYZ"], "В каких документах встречается XYZ?")


@pytest.mark.parametrize("protocol", ["tools", "json"])
def test_query_must_be_grounded_in_both_protocols(monkeypatch, protocol):
    setup_catalog()
    monkeypatch.setenv("LLM_FORMAT", protocol)
    monkeypatch.setenv("LLM_URL", "http://127.0.0.1:8080")
    monkeypatch.setenv("LLM_MODEL", "controlled")

    def reply(url, **kwargs):
        result = {"tool": "describe_flow", "query": "Unknown-987"}
        msg = (
            {"content": json.dumps(result)}
            if protocol == "json"
            else {
                "tool_calls": [
                    {
                        "function": {
                            "name": result["tool"],
                            "arguments": json.dumps({"query": result["query"]}),
                        }
                    }
                ]
            }
        )
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": msg}]},
        )

    monkeypatch.setattr(httpx, "post", reply)
    with pytest.raises(ValueError):
        choose("reader", "Кто получатель шага L17?")


def test_inconsistent_scope_and_environment_fail_closed(monkeypatch):
    setup_catalog()
    with pytest.raises(HTTPException):
        run(
            "analyst",
            {"tool": "describe_flow", "query": "A1", "requested_role": "reader"},
        )
    monkeypatch.setattr(
        "apps.api.assistant.choose", lambda user, text: ("describe_flow", "A3")
    )
    with pytest.raises(HTTPException):
        run("analyst", {"tool": "", "query": "Шаг A3 в PROD", "environment": "TEST"})
    result = run("analyst", {"tool": "", "query": "Что получает A3 в TEST?"})
    assert not result["facts"] and result["environment"] == "TEST"
    assert (
        post("assistant", data={"tool": "search_catalog", "query": "  "}).status_code
        == 422
    )


def test_approval_expires_if_registry_changes():
    from test_contracts import propose
    from test_core import publish

    setup_catalog()
    assert post(
        "assistant",
        data={
            "tool": "propose_change",
            "query": "Проверить признак",
            "confirmed": True,
        },
    ).is_success
    assert publish(propose("discount")) == 200
    assert work()
    with tx() as c:
        assert not c.execute("select 1 from proposals").fetchone()
        assert c.execute("select status from jobs").fetchone()["status"] == "failed"


def test_duplicate_codes_and_documents_keep_separate_evidence():
    setup_catalog()
    with tx() as c:
        c.execute("""insert into flows(id,data)
        select 'QA/2',data || '{"external_id":"QA/2","environment":"TEST","interaction_id":"QA&2"}'::jsonb
        from flows where id='F-B1'""")
        result = execute(c, "analyst", "describe_flow", "B1")
        assert len(result["facts"]) == 2 and "Уточните" in result["gap"]
        assert result["facts"][1][1] == "/integrations/QA%262?flow=QA%2F2"
    for version in ("legacy", "current"):
        assert post(
            "documents",
            data={
                "system_id": "CPQ",
                "title": "Version",
                "source": version,
                "body": "Стоимость " + version,
            },
        ).is_success
    with tx() as c:
        report = execute(c, "analyst", "search_documents", "Стоимость")
        assert len({f[1] for f in report["facts"]}) == 2
        assert all("Непроверенный" in f[0] for f in report["facts"])
        assert "расхождениях" in report["gap"]


@pytest.mark.parametrize(
    "patch", [None, {"owner_group": "   ", "name": None, "purpose": ""}]
)
def test_incomplete_card_keeps_id_and_marks_gaps(patch):
    from psycopg.types.json import Jsonb

    setup_catalog()
    with tx() as c:
        c.execute(
            """update systems set data=(data-'owner_group'-'name'-'purpose')||%s
            where id='ERP'""",
            (Jsonb(patch or {}),),
        )
        result = execute(c, "analyst", "search_catalog", "ERP")
        text, link = result["facts"][0]
        assert link == "/systems/ERP" and text.startswith("ERP")
        assert "Название не указано" in text
        assert "Назначение не указано" in text
        assert "Владелец не указан" in text
        assert "неполные" in result["gap"]
        assert not execute(c, "sales_reader", "search_catalog", "ERP")["facts"]


def test_unknown_field_keeps_direction_without_guessing_an_entity():
    setup_catalog()
    term = ["unusedAttribute"]
    assert candidates("sender", term, "Несуществующее поле · unusedAttribute") == {
        "impact_analysis"
    }
    assert candidates("sender", term, "Откуда приходит поле unusedAttribute?") == {
        "trace_field"
    }
    result = run(
        "sender",
        {"tool": "", "query": "Откуда приходит и куда уходит поле unusedAttribute?"},
    )
    assert not result["facts"] and "происхождение" in result["gap"]


def test_field_existence_is_distinct_from_impact():
    setup_catalog()
    term = ["optionalExpiry"]
    assert candidates("sender", term, "Существует ли поле optionalExpiry?") == {
        "trace_field"
    }
    assert candidates(
        "sender", term, "Кого затронет поле optionalExpiry, если появится?"
    ) == {"impact_analysis"}


def test_incident_evidence_is_distinct_from_service_impact():
    setup_catalog()
    assert candidates(
        "ops", ["CRM", "PROD"], "Доказана ли причина сбоя с участием CRM в PROD?"
    ) == {"incident_timeline"}
    assert candidates(
        "ops", ["CRM", "PROD"], "Какие системы затронул инцидент CRM в PROD?"
    ) == {"incident_timeline", "service_impact"}
