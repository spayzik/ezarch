from test_core import client, post

from apps.api.core import tx


def test_personal_and_shared():
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})

    def listing(role):
        return client.get("/api/v1/views", headers={"X-Demo": role}).json()

    view = {
        "title": "Проверка",
        "viewport": {"zoom": 1, "x": 1, "y": 0},
        "flow": "F-B1",
        "layout": {"CRM": {"x": 1, "y": 1}, "CPQ": {"x": 20, "y": 30}},
    }
    personal = post("views", "analyst", view).json()
    assert listing("analyst")[0]["id"] == personal["id"]
    assert listing("reader") == []
    view["shared"] = True
    assert post("views", "analyst", view).status_code == 403
    shared = post("views", "architect", view).json()
    assert len(listing("sales_reader")) == 1
    view["layout"]["ERP"] = {"x": 50, "y": 50}
    assert post("views", "architect", view).json() == shared
    assert listing("sales_reader") == []
    assert (
        client.delete(
            "/api/v1/views/" + shared["id"], headers={"X-Demo": "analyst"}
        ).status_code
        == 404
    )
    assert client.delete(
        "/api/v1/views/" + shared["id"], headers={"X-Demo": "architect"}
    ).is_success
    assert listing("reader") == []
    with tx() as c:
        assert c.execute("select rev from org").fetchone()["rev"] == 1
