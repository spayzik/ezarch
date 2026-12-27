import pytest
from fastapi import HTTPException
from test_core import post

from apps.api.assistant import candidates, run


@pytest.fixture
def catalog():
    assert post("setup", data={"demo": True, "name": "Стенд", "domain": "D"}).is_success


@pytest.mark.parametrize(
    ("role", "items", "question", "expected"),
    [
        (
            "analyst",
            ["FLD-32"],
            "Назови мастер поля FLD-32 и какое преобразование выполняется дальше.",
            "impact_analysis",
        ),
        (
            "sender",
            ["effectiveDate"],
            "При сверке надо отыскать исходное поле для effectiveDate.",
            "trace_field",
        ),
        (
            "ops",
            ["ESB"],
            "Проверь в каталоге ESB, кто владелец маршрутизации.",
            "search_catalog",
        ),
        (
            "analyst",
            ["Price", "DEV"],
            "Какой исходный атрибут у поля Price в DEV?",
            "trace_field",
        ),
    ],
)
def test_routing_depends_on_subject_and_direction(
    catalog, role, items, question, expected
):
    assert candidates(role, items, question) == {expected}


def test_portfolio_overlap_is_available_without_model(catalog, monkeypatch):
    def no_model(*_):
        pytest.fail("A portfolio-wide function-overlap lookup is deterministic")

    monkeypatch.setattr("apps.api.assistant.choose", no_model)
    answer = run("finance", {"tool": "", "query": "У каких ИС совпадает функция?"})
    assert answer["tool"] == "compare_capabilities"
    assert answer["resolved_argument"] == "2026"
    assert answer["snapshot"]
    assert any("CPQ" in text and "CRM" in text for text, _ in answer["facts"])
    with pytest.raises(HTTPException) as denied:
        run("analyst", {"tool": "", "query": "У каких ИС совпадает функция?"})
    assert denied.value.status_code == 403
