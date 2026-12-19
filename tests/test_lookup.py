from test_core import client, post

from apps.api.assistant import execute
from apps.api.core import tx


def test_question_search():
    post("setup", data={"demo": True, "name": "Север", "domain": "D"})

    def search(q, role):
        return client.get("/api/v1/search", params={"q": q}, headers={"X-Demo": role})

    fields = search("Где используется Price?", "analyst").json()
    assert [r["data"]["flow_id"] for r in fields] == ["F-A3", "F-A4"]
    assert not search("Где используется missing?", "analyst").json()
    assert search("Где используется Price?", "reader").status_code == 403
    q = "Что зависит от ERP?"
    impact = search(q, "ops").json()
    assert {r["data"]["status"] for r in impact} == {"Подтверждено", "Возможно"}
    assert search(q, "sales_reader").status_code == 403
    with tx() as c:
        facts = execute(c, "architect", "service_impact", "ERP")["facts"]
        assert len(facts) == 2 and all("event=" in f[1] for f in facts)
