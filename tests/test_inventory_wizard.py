import base64
from io import BytesIO

from openpyxl import Workbook

from apps.api.worker import work
from apps.api.core import tx
from test_core import post, client, publish


def test_arbitrary_workbook_layout_corrections_and_resumption():
    post("setup", data={"name": "Test", "domain": "D"})
    book = Workbook()
    tab = book.active
    tab.title = "Реестр"
    tab.append(["Код", "ИС", "Функция", "Раздел", "password"])
    tab.append(["X", "Склад", "Учёт", "D", "not-in-results"])
    tab.append(["Y", "Склад", "Поставки", "D", "not-in-results"])
    book.create_sheet("Примечания").append(["Не импортировать"])
    stream = BytesIO()
    book.save(stream)
    files = {"Данные.xlsx": base64.b64encode(stream.getvalue()).decode()}
    assert post("imports/layout", "reader", {"files": files}).status_code == 403
    result = post("imports/layout", data={"files": files}).json()
    assert result[0] == {
        "sheet": "Данные.xlsx / Реестр",
        "kind": "",
        "headers": ["Код", "ИС", "Функция", "Раздел"],
    }
    body = {
        "files": files,
        "sheets": {result[0]["sheet"]: "systems", result[1]["sheet"]: "ignore"},
        "profile": {
            "systems": {
                "external_id": "Код",
                "name": "ИС",
                "purpose": "Функция",
                "domain": "Раздел",
            }
        },
    }

    def inspect():
        job = post("imports", data=body).json()["id"]
        assert work()
        response = post(f"imports/{job}/preview")
        assert "not-in-results" not in response.text
        return job, response.json()["result"]

    _, missing = inspect()
    assert (
        not missing["items"]
        and len(missing["unassigned"]) == 2
        and missing["errors"][0]["line"] == 2
    )
    body["owners"] = {"systems:X": "supply", "systems:Y": "ops"}
    job, preview = inspect()
    assert preview["duplicates"] == [{"name": "склад", "ids": ["X", "Y"]}]
    assert len(preview["items"]) == 2 and not preview["errors"]
    url = f"/api/v1/imports/{job}/selection"
    for role, indices, status in [
        ("reader", [0], 403),
        ("analyst", [2], 422),
        ("analyst", [0], 200),
    ]:
        assert (
            client.put(url, json=indices, headers={"X-Demo": role}).status_code
            == status
        )
    assert post(f"imports/{job}/preview").json()["result"]["selection"] == [0]
    change = post(f"imports/{job}/apply?base=0", data=[0]).json()["id"]
    assert publish(change) == 200
    assert len(inspect()[1]["items"]) == 1
    with tx() as c:
        row = c.execute("select data from systems where id='X'").fetchone()["data"]
    updated = {**row, "owner_group": "manual"}
    assert (
        publish(post("changes?kind=systems&base=1", data=updated).json()["id"]) == 200
    )
    body["owners"]["systems:X"] = "feed"
    assert "ручные правки" in inspect()[1]["errors"][0]["message"]


def test_layout_samples_are_opt_in_and_skip_protected_columns():
    files = {"systems.csv": "name,token,plan_rub_2026\nЛаборатория,omitted,4000\n"}
    payload = {"files": files}
    assert "samples" not in post("imports/layout", data=payload).json()[0]
    assert post("imports/layout?examples=true", "reader", payload).status_code == 403
    row = (
        post("imports/layout?examples=true", data=payload).raise_for_status().json()[0]
    )
    assert row["samples"] == {"name": "Лаборатория"}
    assert row["headers"] == ["name"]
