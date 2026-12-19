from test_core import client, post


def test_threads_and_errors():
    assert post("setup", data={"name": "Test", "domain": "D", "demo": True}).is_success

    def thread(rev, role="analyst"):
        return client.get(
            f"/api/v1/comments?kind=contracts&target=F-A4&revision={rev}",
            headers={"X-Demo": role},
        )

    mention = thread(1).json()["people"][0]["id"]
    body = {
        "kind": "contracts",
        "target": "F-A4",
        "revision": 1,
        "text": "Проверить цену",
        "mention": mention,
    }
    i = post("comments", data=body).json()["id"]
    assert post(
        "comments", "sender", {**body, "reply": i, "text": "Проверено"}
    ).is_success
    assert (
        post("comments", "sender", {**body, "reply": i, "target": "F-A3"}).status_code
        == 422
    )
    assert len(thread(1).json()["messages"]) == 2
    assert thread(2).status_code == 404
    assert thread(1, "auditor").status_code == 403
    result = post("comments", data={**body, "mention": "private-value"})
    assert result.status_code == 422 and "private-value" not in result.text
    assert result.json()["request_id"] == result.headers["X-Request-ID"]
    assert "body.mention" in result.json()["fields"]
