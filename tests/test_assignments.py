from test_core import client, post

from apps.api.assistant import execute
from apps.api.core import tx


def test_lead_and_deputy():
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})

    def get(role):
        return client.get(
            "/api/v1/assignments?interaction=INT-142", headers={"X-Demo": role}
        )

    assert get("reader").status_code == 403
    rows = get("architect").json()
    assert rows["active"][0]["display_name"] == "Илья Волков"
    people = {r["team"]: r["id"] for r in rows["available"]}
    body = {"interaction": "INT-142", "duty": "deputy", "person": people["bus"]}
    assert post("assignments", "architect", body).status_code == 409
    body["person"] = people["erp"]
    assert post("assignments", "analyst", body).status_code == 403
    for _ in range(2):
        assert post("assignments", "architect", body).is_success
    assert len(get("analyst").json()["history"]) == 2
    with tx() as c:
        assert (
            "Илья Волков" in execute(c, "analyst", "describe_flow", "A2")["facts"][0][0]
        )
        assert (
            "Илья Волков"
            not in execute(c, "reader", "describe_flow", "A2")["facts"][0][0]
        )
