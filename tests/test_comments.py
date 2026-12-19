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


def test_replayed_comment_is_scoped_and_atomic():
    from concurrent.futures import ThreadPoolExecutor

    post("setup", data={"demo": True, "name": "Test", "domain": "D"})
    body = {"kind": "flows", "target": "F-A4", "text": "контроль"}
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(lambda _: post("comments", data=body, key="retry"), range(2))
        )
    assert all(r.is_success for r in results)
    assert results[0].json() == results[1].json()
    assert (
        post("comments", data={**body, "target": "F-A3"}, key="retry").status_code
        == 409
    )
    assert post("comments", "reader", body, key="retry").status_code == 403
    reply = client.get(
        "/api/v1/comments?kind=flows&target=F-A4", headers={"X-Demo": "analyst"}
    ).json()["messages"]
    assert len(reply) == 1 and "request_id" not in reply[0]["detail"]
    assert post("comments", "architect", body, key="retry").json() != results[0].json()
