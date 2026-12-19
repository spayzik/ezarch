from pathlib import Path

from test_core import client, post, publish

from apps.api.worker import work


def preview(files, namespace="demo-register", profile=None):
    j = post(
        "imports",
        data={"files": files, "namespace": namespace, "profile": profile or {}},
    ).json()["id"]
    assert work()
    return j, post(f"imports/{j}/preview").json()["result"]


def test_errors_and_source_history():
    post("setup", data={"name": "Test", "domain": "D"})
    source = "external_id,name,domain,purpose,owner_group,plan_rub_2026\nX,One,D,P,T,999999\nY,Missing,D,,T,999999\nZ,Same,D,P,T,999999\nZ,Same,D,P,T,999999"
    files = {"systems.csv": source, "flows.csv": Path("fixtures/flows.csv").read_text()}
    j, p = preview(files)
    assert p["ignored"] == ["plan_rub_2026"] and "999999" not in str(p)
    assert len(p["items"]) == 1 and len(p["errors"]) == 10
    assert [r["line"] for r in p["errors"] if r["file"] == "systems.csv"] == [3, 4, 5]
    change = post(f"imports/{j}/apply?base=0", data=[0]).json()["id"]
    assert publish(change) == 200
    assert not preview(files)[1]["items"]
    files = {"systems.csv": source.replace("One", "Новое имя").split("\nY")[0]}
    j, p = preview(files)
    assert len(p["items"]) == 1 and p["evidence"][0]["previous"] == {"name": "One"}
    assert p["evidence"][0]["line"] == 2
    assert (
        preview(files, "other")[1]["errors"][0]["message"]
        == "Код уже закреплён за другим источником"
    )
    assert (
        client.get(
            f"/api/v1/changes/{change}/evidence", headers={"X-Demo": "reader"}
        ).status_code
        == 403
    )
    evidence = client.get(
        f"/api/v1/changes/{change}/evidence", headers={"X-Demo": "sender"}
    ).json()
    assert (
        evidence[0]["file_name"] == "systems.csv"
        and evidence[0]["namespace"] == "demo-register"
    )


def test_sensitive_column_cannot_be_remapped():
    post("setup", data={"name": "Test", "domain": "D"})
    _, p = preview(
        {"systems.csv": Path("fixtures/systems.csv").read_text()},
        profile={"systems": {"name": "plan_rub_2026"}},
    )
    assert not p["items"] and len(p["errors"]) == 6 and "8000000" not in str(p)
