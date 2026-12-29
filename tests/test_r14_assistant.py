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


def test_explicit_model_requires_a_real_choice_even_for_a_collection(monkeypatch):
    from apps.api import assistant
    import httpx

    post(
        "setup",
        data={"name": "Test", "domain": "D", "dataset": "enterprise", "demo": True},
    ).raise_for_status()
    monkeypatch.setenv("LLM_URL", "http://localhost")
    monkeypatch.setenv("LLM_FORMAT", "llama-index")
    monkeypatch.setenv("LLM_MODEL", "controlled")
    calls = []

    def other(url, **kwargs):
        calls.append(kwargs["json"])
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "0"}}]},
        )

    monkeypatch.setattr(assistant, "_complete", other)
    for question in (
        "Где повторяются функции?",
        "Сколько можно сэкономить на лицензиях?",
        "Какие связи сейчас на проверке?",
    ):
        result = run(
            "architect" if "связи" in question else "director",
            {"query": question, "routing": "model", "tool": ""},
        )
        assert result["outcome"] == "clarify" and not result["facts"]
    assert len(calls) == 3


@pytest.mark.parametrize("routing", ["model", "hybrid", "local"])
def test_unresolved_financial_scope_never_falls_back_to_all(routing):
    post(
        "setup",
        data={"name": "Test", "domain": "D", "dataset": "enterprise", "demo": True},
    ).raise_for_status()
    for question in [
        "Нужна стоимость сопровождения одного приложения за 2026",
        "Каковы расходы в бизнес-домене за год?",
        "Итог по поставщику за 2024 год",
        "Сколько денег заложено в бюджет конкретного проекта?",
        "Какой план затрат за квартал?",
        "По одной ИС сколько запланировано на 2026 год?",
        "План затрат по системе без названия",
        "Потенциал экономии по лицензиям одного отдела",
    ]:
        answer = run("director", {"tool": "", "routing": routing, "query": question})
        assert answer.get("outcome") == "clarify" and not answer["facts"], question


def test_budget_coverage_and_contract_identifiers():
    post(
        "setup",
        data={"name": "Test", "domain": "D", "dataset": "enterprise", "demo": True},
    ).raise_for_status()

    def ask(query):
        return run("director", {"query": query, "tool": "", "routing": "local"})

    for text in ["План на 2026 год", "Расходы по всем приложениям в 2026"]:
        assert ask(text)["facts"]
    for query in [
        "Оценка лицензий по договору VENDOR-90",
        "Зависимость от подрядчика из договора B-789",
    ]:
        answer = ask(query)
        assert answer["outcome"] == "no_data"
        assert not answer["facts"] and "Нет доступного договора" in answer["gap"]
    answer = ask("Что известно про зависимость от подрядчика по договору CRM-24?")
    assert not answer["facts"] and "зависимост" in answer["gap"]


def test_data_path_permission_precedes_lookup_and_selection(monkeypatch):
    def no_call(*args, **kwargs):
        pytest.fail("A denied path must not reach model selection")

    monkeypatch.setattr("apps.api.assistant.choose", no_call)
    for role in ["director", "finance", "reader"]:
        for question in [
            "Как проследить путь данных до источника ITEM-5?",
            "Покажи происхождение реквизита MissingAmount",
            "Как узнать первоисточник по цепочке REF-123?",
        ]:
            for mode in ("local", "hybrid", "model"):
                with pytest.raises(HTTPException) as exc:
                    run(role, {"tool": "", "query": question, "routing": mode})
                assert exc.value.status_code == 403


def test_step_is_not_the_name_of_an_unspecified_attribute():
    result = run(
        "analyst",
        {
            "tool": "",
            "routing": "local",
            "query": "Определи происхождение одного из полей потока Z6.",
        },
    )
    assert result["outcome"] == "clarify"
    assert not result["facts"]


@pytest.mark.parametrize("role", ["reader", "security", "ops", "finance", "director"])
def test_value_lineage_is_not_ordinary_route_metadata(role):
    from apps.api.assistant import subjects_for

    for question in [
        "Цепочка преобразований данных внутри контракта Q-9",
        "Как узнать источник значения quantity на шаге C7?",
        "Какие правила преобразования у значения суммы в обмене?",
        "В каком месте меняется тип реквизита заказа?",
        "Покажи маппинг в потоке K7",
        "Trace the field lineage inside flow Z9",
    ]:
        with pytest.raises(HTTPException) as exc:
            subjects_for(role, question)
        assert exc.value.status_code == 403
    assert subjects_for(role, "Получатель потока K7") == {"describe_flow"}


def test_primary_source_needs_lineage_permission_without_an_explicit_noun():
    from apps.api.assistant import subjects_for

    for role in ["ops", "finance", "security", "reader", "director"]:
        for question in [
            "Как найти первоисточник Qty в контракте?",
            "Проследи происхождение ABC",
            "Откуда значение OLD-1?",
        ]:
            with pytest.raises(HTTPException) as e:
                subjects_for(role, question)
            assert e.value.status_code == 403
    assert subjects_for("finance", "Укажи источник расчёта по договору") == {
        "license_review"
    }


def test_lineage_with_step_on_the_other_end_of_the_mapping():
    post(
        "setup",
        data={"name": "Test", "domain": "D", "dataset": "enterprise", "demo": True},
    ).raise_for_status()

    def ask(query):
        return run("analyst", {"query": query, "tool": "", "routing": "local"})

    for query in [
        "Из какого поля шага A3 берётся purchasePrice?",
        "Куда ведёт путь поля purchasePrice в обратном направлении?",
    ]:
        r = ask(query)
        assert r["tool"] == "trace_field" and any("Price" in f[0] for f in r["facts"])
    assert ask("Нужен источник одного из атрибутов в A3")["outcome"] == "clarify"


def test_field_forms_and_value_paths_keep_role_boundary():
    from apps.api.assistant import subjects_for

    for role in ["security", "finance", "ops", "director", "reader"]:
        for noun in (
            "поле",
            "поля",
            "полем",
            "полей",
            "полям",
            "полями",
            "полях",
            "атрибутами",
            "реквизитов",
        ):
            with pytest.raises(HTTPException) as exc:
                subjects_for(role, "Сопоставление в контракте F-Q2: " + noun)
            assert exc.value.status_code == 403
        for query in (
            "Какова цепочка значений в контракте?",
            "Проследи, из какого значения образуется сумма на шаге K5",
            "Какие преобразования у значения веса?",
            "Trace the value used by the next step",
        ):
            with pytest.raises(HTTPException) as denial:
                subjects_for(role, query)
            assert denial.value.status_code == 403
    assert "review_links" not in subjects_for(
        "sender", "Хочу сверить наименование системы в каталоге"
    )
    assert subjects_for("ops", "Какой источник подтверждает отказ сервиса в PROD?") == {
        "incident_timeline"
    }
    assert subjects_for(
        "finance", "Укажи основание и значение стоимости по договору"
    ) == {"license_review"}


def test_process_named_for_a_contract_has_independent_permissions():
    from apps.api.assistant import subjects_for

    for question in (
        "Стадии процесса заключения договоров",
        "Кто владелец бизнес-процесса «Продление лицензий»?",
        "Какой SLA процесса запуска нового договора?",
    ):
        with pytest.raises(HTTPException) as exc:
            subjects_for("finance", question)
        assert exc.value.status_code == 403
        assert subjects_for("ops", question) == {"search_processes"}
    assert "review_links" not in subjects_for(
        "sender", "Покажи происхождение totalCost, не сверил название"
    )
    assert subjects_for("analyst", "Что сверять в TEST?") == {"review_links"}
    assert subjects_for("finance", "Стоимость лицензий по договору") == {
        "license_review"
    }
