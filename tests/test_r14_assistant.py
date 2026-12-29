from fastapi import HTTPException
import pytest
from apps.api.assistant import run
from test_core import post


def test_scope_and_object_class():
    post(
        "setup",
        data={"name": "Test", "domain": "D", "dataset": "enterprise", "demo": True},
    ).raise_for_status()

    def ask(role, query, routing="local"):
        return run(role, {"query": query, "tool": "", "routing": routing})

    for mode in ("local", "model", "hybrid"):
        result = ask(
            "finance", "Каковы расходы по одному подразделению за 2026 год?", mode
        )
        assert not result["facts"] and result["outcome"] == "clarify"
        for text in ["Покажи связи на проверке", "Кто участвует в процессах продаж?"]:
            with pytest.raises(HTTPException) as exc:
                ask("reader", text, mode)
            assert exc.value.status_code == 403
    assert ask("analyst", "С кем интегрирована ERP?")["tool"] == "system_flows"
    assert ask("director", "Экономия на лицензиях за 2026 год")["facts"]
    assert ask("director", "Поиск процессов «Сверка отчётов»")["outcome"] == "no_data"
    assert ask("analyst", "Куда идёт поток INT-142?")["outcome"] == "clarify"
