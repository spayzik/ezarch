import pytest
from fastapi import HTTPException
from test_core import post

from apps.api.main import seed, tx


def test_independent_publication():
    assert post(
        "setup",
        data={"name": "Test", "domain": "D", "demo": True, "dataset": "publication"},
    ).is_success
    with tx() as c:
        seed(c, "publication")
        assert c.execute("select rev from org").fetchone()["rev"] == 1
        rows = c.execute("select sender,receiver from flows order by id").fetchall()
        assert [x["sender"] for x in rows] + [rows[-1]["receiver"]] == [
            "ERP",
            "ESB",
            "CPQ",
            "CRM",
            "PORTAL",
        ]
        assert not c.execute("select 1 from costs").fetchone()
        assert not c.execute("select 1 from proposals").fetchone()
    with pytest.raises(HTTPException), tx() as c:
        seed(c, "north")


def test_empty_manual_org_protected():
    post("setup", data={"name": "My org", "domain": "D"})
    with pytest.raises(HTTPException), tx() as c:
        seed(c)
    with tx() as c:
        assert c.execute("select count(*) n from systems").fetchone()["n"] == 0
