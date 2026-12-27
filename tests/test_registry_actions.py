from pathlib import Path

from test_core import client, columns, post, publish, tx, work


def preview(plan):
    result = post("registry/preview", data=plan)
    assert result.status_code == 200, result.text
    return result.json()


def propose(plan):
    result = post(
        "registry/propose",
        data={
            "plan": plan,
            "fingerprint": preview(plan)["fingerprint"],
            "reason": "Направление подтверждено ответственными",
        },
    )
    assert result.status_code == 200, result.text
    return result.json()["id"]


def load(files, base=0):
    job = post("imports", data={"files": files}).json()["id"]
    assert work()
    result = post(f"imports/{job}/preview").json()["result"]
    change = post(
        f"imports/{job}/apply?base={base}",
        data=list(range(len(result["items"]))),
        key=f"apply-{job}",
    ).json()["id"]
    assert publish(change) == 200
    return change


def test_withdraw_bulk_import_and_preserve_edits():
    post("setup", data={"name": "Стенд", "domain": "D"})
    source = load({k: Path("fixtures", k + ".csv").read_text() for k in columns})
    plan = {"base": 1, "operation": "withdraw", "target": source}
    assert post("registry/preview", "reader", plan).status_code == 403
    original = preview(plan)
    assert len(original["withdrawn"]) == 28
    kept = preview({**plan, "keep": ["flows:F-A4"]})
    assert "flows:F-A4" in kept["protected"] and "systems:CPQ" in kept["protected"]
    change = propose(plan)
    assert post(f"changes/{change}/publish", "architect").status_code == 409
    with tx() as c:
        data = c.execute("select data from systems where id='ERP'").fetchone()["data"]
    data["name"] = "Исправлено владельцем"
    assert publish(post("changes?kind=systems&base=1", data=data).json()["id"]) == 200
    assert publish(change) == 409
    plan["base"] = 2
    assert set(preview(plan)["protected"]) == {"systems:ERP"}
    change = propose(plan)
    assert publish(change) == 200
    with tx() as c:
        assert c.execute("select data from systems").fetchall() == [{"data": data}]
        for kind in ("fields", "mapping", "flows", "contract_versions"):
            assert not c.execute(f"select 1 from {kind}").fetchone()
        archive = c.execute(
            "select registry_archive from changes where id=%s", (change,)
        ).fetchone()["registry_archive"]
        assert archive["contract_versions"] and archive["flows"][0]["uid"]
        assert c.execute("select external_id from source_bindings").fetchall() == [
            {"external_id": "ERP"}
        ]
    assert post("registry/preview", data={**plan, "base": 3}).status_code == 409


def test_merge_many_dependencies_and_restore_after_approval():
    post("setup", data={"name": "Стенд", "domain": "D"})
    files = {
        "systems": columns["systems"].replace(" ", ",")
        + "\nA,Один,D,P,one\nB,Два,D,P,two\nC,Три,D,P,three\nZ,Цель,D,P,end",
        "flows": columns["flows"].replace(" ", ",")
        + "\n"
        + "\n".join(
            f"F-{n},I-{n},Поток,A{n},B,Z,request,,JSON,L,PROD,HTTP,one"
            for n in range(250)
        ),
    }
    load(files)
    plan = {
        "base": 1,
        "operation": "merge",
        "primary": "A",
        "others": ["B", "C"],
        "choices": {"owner_group": "B"},
    }
    assert len(preview(plan)["linked"]["flows"]) == 250
    assert post("registry/preview", data={**plan, "primary": "Z"}).status_code == 409
    token = preview(plan)["fingerprint"]
    assert (
        post(
            "registry/propose",
            data={
                "plan": {**plan, "choices": {}},
                "reason": "Сверено",
                "fingerprint": token,
            },
        ).status_code
        == 409
    )
    change = propose(plan)
    assert (
        client.put(
            f"/api/v1/changes/{change}",
            headers={"X-Demo": "analyst", "If-Match": '"0"'},
            json={"base": 1, "reason": "Повтор"},
        ).status_code
        == 409
    )
    assert publish(change) == 200
    with tx() as c:
        assert (
            c.execute("select count(*) n from flows where sender='A'").fetchone()["n"]
            == 250
        )
        assert (
            c.execute("select data from systems where id='A'").fetchone()["data"][
                "owner_group"
            ]
            == "two"
        )
        assert (
            c.execute(
                "select count(*) n from systems where data->>'lifecycle'='archived'"
            ).fetchone()["n"]
            == 2
        )
    undo = propose({"base": 2, "operation": "undo", "target": change})
    assert publish(undo) == 200
    with tx() as c:
        assert (
            c.execute("select count(*) n from flows where sender='B'").fetchone()["n"]
            == 250
        )
        assert (
            c.execute("select data from systems where id='A'").fetchone()["data"][
                "owner_group"
            ]
            == "one"
        )
        assert not c.execute(
            "select id from systems where data->>'lifecycle'='archived'"
        ).fetchone()
