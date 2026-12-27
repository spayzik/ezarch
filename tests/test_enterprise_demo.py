from test_core import post

from apps.api.core import tx
from apps.api.main import seed


def test_enterprise_demo_keeps_price_contract_and_is_repeatable():
    value = {
        "demo": True,
        "dataset": "enterprise",
        "name": "Лаборатория",
        "domain": "ИТ",
        "include_routes": True,
    }
    post("setup", data=value).raise_for_status()
    assert post("setup", data=value).status_code == 409
    with tx() as c:
        seed(c, "enterprise", include_routes=True)
    assert post("setup", data={**value, "dataset": "north"}).status_code == 409
    with tx() as c:
        assert c.execute("select count(*) n from systems").fetchone()["n"] == 14
        assert c.execute("select count(*) n from flows").fetchone()["n"] == 17
        assert c.execute("select count(*) n from fields").fetchone()["n"] == 20
        assert c.execute("select 1 from mapping where id='M3'").fetchone() is not None
