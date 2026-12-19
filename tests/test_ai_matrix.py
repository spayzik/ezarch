"""Independent expected results for deterministic tools, no model routing implied."""

from statistics import median
from time import perf_counter
import pytest
from fastapi import HTTPException
from test_core import post
from apps.api.main import tx, seed
from apps.api.assistant import execute

CASES = [
    # Question, role, tool, identifier, expected text and source prefix. Empty means a gap.
    (
        "Откуда приходит Price?",
        "analyst",
        "trace_field",
        "Price",
        "F-A3 · Price",
        "/contracts?flow=F-A4&revision=1",
    ),
    (
        "Что сломается при смене типа?",
        "architect",
        "impact_analysis",
        "Price",
        "purchasePrice",
        "/contracts?flow=F-A4",
    ),
    (
        "Код валюты",
        "sender",
        "trace_field",
        "currencyCode",
        "ISO 4217",
        "/contracts?flow=F-A4",
    ),
    (
        "Дата в ответе",
        "receiver",
        "impact_analysis",
        "PriceDate",
        "effectiveDate",
        "/contracts?flow=F-A4",
    ),
    (
        "Номер детали",
        "analyst",
        "trace_field",
        "PartNumber",
        "partNumber",
        "/contracts?flow=F-A2",
    ),
    (
        "Количество",
        "analyst",
        "impact_analysis",
        "quantity",
        "Quantity",
        "/contracts?flow=F-A2",
    ),
    (
        "Есть ли поле после purchasePrice?",
        "analyst",
        "impact_analysis",
        "purchasePrice",
        "",
        "",
    ),
    ("Есть ли уже validUntil?", "analyst", "trace_field", "validUntil", "", ""),
    (
        "Что затронуто в PROD?",
        "ops",
        "incident_timeline",
        "PROD",
        "INT-142",
        "/monitoring?env=PROD",
    ),
    ("Есть ли сбой теста?", "architect", "incident_timeline", "TEST", "", ""),
    (
        "Доказан релиз?",
        "ops",
        "incident_timeline",
        "PROD",
        "Гипотеза",
        "/monitoring?env=PROD",
    ),
    (
        "Какие связи требуют подтверждения?",
        "analyst",
        "review_links",
        "PROD",
        "Логистика",
        "/review?proposal=",
    ),
    ("Что сверять в TEST?", "architect", "review_links", "TEST", "", ""),
    (
        "Где дубли функций?",
        "director",
        "compare_capabilities",
        "CRM",
        "Формировать КП",
        "/portfolio?period=2026",
    ),
    (
        "Какой план?",
        "finance",
        "calculate_tco",
        "2026",
        "21000000",
        "/portfolio?period=2026",
    ),
    (
        "Почему экономия пока не подтверждена?",
        "director",
        "license_review",
        "CRM",
        "подтверждено 0 ₽",
        "/costs?period=2026&contract=CRM-24",
    ),
    (
        "Лимит CRM-24",
        "finance",
        "license_review",
        "CRM-24",
        "1600000",
        "/costs?period=2026",
    ),
    ("Придуманный договор", "director", "license_review", "CRM-404", "", ""),
    (
        "Получатель запроса",
        "reader",
        "describe_flow",
        "A1",
        "CPQ → ESB",
        "/integrations/INT-142?flow=F-A1",
    ),
    (
        "Владелец A2",
        "analyst",
        "describe_flow",
        "A2",
        "bus",
        "/integrations/INT-142?flow=F-A2",
    ),
    (
        "Направление ответа",
        "analyst",
        "describe_flow",
        "A3",
        "ERP → ESB",
        "/integrations/INT-142?flow=F-A3",
    ),
    (
        "Ответ шины",
        "analyst",
        "describe_flow",
        "A4",
        "ESB → CPQ",
        "/integrations/INT-142?flow=F-A4",
    ),
    (
        "Шаг продаж",
        "sales_reader",
        "describe_flow",
        "B1",
        "CRM → CPQ",
        "/integrations/INT-143?flow=F-B1",
    ),
    ("Скрытый шаг", "sales_reader", "describe_flow", "A4", "", ""),
    ("Чужая система", "sales_reader", "search_catalog", "ERP", "", ""),
    ("Склад", "reader", "search_catalog", "WMS", "Остатки", "/systems/WMS"),
    (
        "Назначение CPQ",
        "analyst",
        "search_catalog",
        "CPQ",
        "DealSystem",
        "/systems/CPQ",
    ),
    ("Шина", "ops", "search_catalog", "ESB", "Маршрутизация", "/systems/ESB"),
    ("Нет событий DEV", "ops", "incident_timeline", "DEV", "", ""),
    ("Неизвестный шаг", "architect", "describe_flow", "A999", "", ""),
    ("Несуществующее поле", "sender", "impact_analysis", "FakePrice", "", ""),
]
DENIED = [
    ("reader", "trace_field"),
    ("sales_reader", "review_links"),
    ("analyst", "calculate_tco"),
    ("director", "search_documents"),
    ("finance", "service_impact"),
    ("auditor", "propose_change"),
]


def test_matrix():
    times = []
    with tx() as c:
        seed(c, include_routes=True)
        for question, role, tool, key, expected, link in CASES:
            start = perf_counter()
            result = execute(c, role, tool, key)
            times.append((perf_counter() - start) * 1000)
            if link:
                assert any(
                    expected in fact and path.startswith(link)
                    for fact, path in result["facts"]
                ), question
            else:
                assert not result["facts"] and result["gap"], question
        for role, tool in DENIED:
            with pytest.raises(HTTPException) as error:
                execute(c, role, tool, "ERP")
            assert error.value.status_code == 403
        assert not execute(c, "director", "calculate_tco", "2027", period=2027)["facts"]
        assert not execute(c, "analyst", "trace_field", "Price", environment="TEST")[
            "facts"
        ]
        assert c.execute("select rev from org").fetchone()["rev"] == 1
    assert (
        post("assistant", data={"tool": "propose_change", "query": "Test"}).status_code
        == 422
    )
    print(
        len(CASES),
        sum(bool(x[-1]) for x in CASES),
        len(DENIED),
        median(times),
        max(times),
    )
