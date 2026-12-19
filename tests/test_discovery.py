import json
from pathlib import Path

from test_core import client, post


def test_observation(reset):
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})
    d = json.loads(Path("fixtures/routes.json").read_text())
    assert post("sources/routes", data=d).json() == 3
    assert post("sources/routes", data=d).json() == 0
    rows = client.get("/api/v1/review", headers={"X-Demo": "analyst"}).json()["rows"]
    assert rows[0]["evidence"]["new"]["name"] == "validUntil"
    assert post(
        f"review/{rows[0]['id']}?action=draft&master=ERP&version=2.2"
    ).is_success
    assert len(client.get("/api/v1/fields", headers={"X-Demo": "analyst"}).json()) == 10
    assert (
        post(
            "sources/openapi", data={"paths": {}, "$ref": "https://invalid.example"}
        ).status_code
        == 422
    )
