from pathlib import Path

from test_core import client, post


def test_independent_plan_and_actual_import():
    post("setup", data={"name": "Test", "domain": "D", "demo": True})
    content = Path("fixtures/systems.csv").read_text()
    body = {
        "filename": "systems.csv",
        "content": content,
        "period": 2026,
        "kind": "plan",
    }

    def run(values):
        return post("costs/import", "finance", values)

    for role in ["reader", "analyst", "director", "auditor"]:
        assert post("costs/import", role, body).status_code == 403
    result = run(body).json()
    assert result["changes"] == [] and float(result["sum"]) == 21000000
    changed = {**body, "content": content.replace("8000000", "8100000")}
    draft = run(changed).json()
    assert len(draft["changes"]) == 1
    assert run({**changed, "expected": result["checksum"]}).status_code == 409
    assert run({**changed, "expected": draft["checksum"]}).is_success
    assert run(changed).json()["changes"] == []
    plan = client.get("/api/v1/portfolio", headers={"X-Demo": "director"}).json()
    assert float(plan["total"]) == 21100000
    actual = {
        **body,
        "content": "external_id;actual_rub_2026\nCRM;0.00",
        "delimiter": ";",
        "kind": "actual",
    }
    preview = run(actual).json()
    assert run({**actual, "expected": preview["checksum"]}).is_success
    assert run({**actual, "content": actual["content"] + "\nCRM;1"}).status_code == 422
