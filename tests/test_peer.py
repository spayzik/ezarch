from test_core import client, post


def test_second_party():
    post("setup", data={"name": "Test", "domain": "D"})
    survey = {
        "name": "First",
        "owner": "bus",
        "domain": "D",
        "purpose": "Demo",
        "external_id": "A",
        "source": "owner",
        "peer": "Unknown",
    }
    assert post("sources/survey", data=survey).json() == 1

    def read(role):
        return client.get("/api/v1/peer-reviews", headers={"X-Demo": role})

    assert read("reader").status_code == 403
    assert not read("receiver").json()["paths"]
    path = read("analyst").json()["paths"][0]
    assert not path["decision"] and path["peer"] == "Unknown"
    url = "peer-reviews/" + str(path["id"])
    assert post(url + "/request?recipient=receiver").is_success
    assert len(read("receiver").json()["paths"]) == 1
    reply = {"decision": "confirm", "note": "Подтверждаю получение"}
    assert post(url + "/answer", "analyst", reply).status_code == 403
    assert post(url + "/answer", "receiver", reply).is_success
    assert post(url + "/answer", "receiver", reply).status_code == 409
    assert read("analyst").json()["paths"][0]["decision"] == "confirm"
    state = client.get("/api/v1/state", headers={"X-Demo": "analyst"}).json()
    assert state["systems"] == state["flows"] == [] and state["org"]["rev"] == 0
