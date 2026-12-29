"""Registry compensation must behave like one approved architecture revision."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from test_core import client, columns, post, publish, tx
from test_registry_actions import load, preview, propose

from apps.api.core import advance, draft
from apps.api.identity import Principal


def systems(rows):
    return {"systems": columns["systems"].replace(" ", ",") + "\n" + rows}


def chain():
    post("setup", data={"name": "Стенд", "domain": "D"}).raise_for_status()
    first = load(systems("A,Один,D,P,one\nB,Два,D,P,two\nC,Три,D,P,three"))
    second = load(
        {
            "flows": columns["flows"].replace(" ", ",")
            + "\nS,I,Поток,A1,A,B,event,,JSON,Тест,PROD,HTTP,team"
        },
        1,
    )
    return {"base": 2, "operation": "withdraw", "targets": [first, second]}


def approve(i):
    for action, role in [
        ("submit", "analyst"),
        ("review", "sender"),
        ("review", "receiver"),
    ]:
        post(f"changes/{i}/{action}", role).raise_for_status()


def test_chain_atomic_failure_replay_and_race(monkeypatch):
    plan = chain()
    assert post("registry/preview", "reader", plan).status_code == 403
    for invalid in [[], [1, 1], [1, 2, 999]]:
        assert (
            post("registry/preview", data={**plan, "targets": invalid}).status_code
            >= 400
        )
    original = preview(plan)
    assert len(original["withdrawn"]) == 4
    keep = preview({**plan, "keep": ["flows:S"]})
    assert keep["withdrawn"] == ["systems:C"]
    assert set(keep["protected"]) == {"flows:S", "systems:A", "systems:B"}
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(propose, [plan, plan])
    assert a == b
    approve(a)
    from apps.api import registry_actions

    move = registry_actions.move_to_archive

    def fail_after_one(*args):
        move(*args)
        raise RuntimeError("controlled failure")

    with monkeypatch.context() as m:
        m.setattr(registry_actions, "move_to_archive", fail_after_one)
        with pytest.raises(RuntimeError, match="controlled failure"):
            post(f"changes/{a}/publish", "architect")
    with tx() as c:
        assert c.execute("select rev from org").fetchone()["rev"] == 2
        assert c.execute("select count(*) n from flows").fetchone()["n"] == 1
        assert c.execute("select count(*) n from source_bindings").fetchone()["n"] == 4
        assert (
            c.execute(
                "select registry_archive from changes where id=%s", (a,)
            ).fetchone()["registry_archive"]
            is None
        )
    with ThreadPoolExecutor(2) as pool:
        responses = list(
            pool.map(lambda _: post(f"changes/{a}/publish", "architect"), range(2))
        )
        assert [x.status_code for x in responses] == [200, 200]
    assert post(f"changes/{a}/publish", "reader").status_code == 403
    with tx() as c:
        assert c.execute("select rev from org").fetchone()["rev"] == 3
        assert not c.execute("select id from systems").fetchone()
        from apps.api.map_layers import published
        assert published(c, "flows", ["S"], 2)
        assert not published(c, "flows", ["S"], 3)
        assert c.execute("select count(*) n from outbox").fetchone()["n"] == 3
        assert (
            c.execute(
                "select count(*) n from events where action='publish'"
            ).fetchone()["n"]
            == 3
        )
    assert (
        client.get(
            "/api/v1/registry/actions?code=A", headers={"X-Demo": "analyst"}
        ).json()["imports"]
        == []
    )
    assert (
        post(
            "registry/preview",
            data={"base": 3, "operation": "withdraw", "target": plan["targets"][0]},
        ).status_code
        == 409
    )


def test_chain_signature_locked_against_later_dependencies():
    plan = chain()
    i = propose(plan)
    approve(i)
    post(
        "documents",
        data={
            "system_id": "C",
            "title": "Договор",
            "body": "Уточнить",
            "source": "Тест",
        },
    ).raise_for_status()
    assert post(f"changes/{i}/publish", "architect").status_code == 409
    updated = preview(plan)
    assert set(updated["protected"]) == {"systems:C"}
    assert "Договор" not in str(updated)
    assert publish(propose(plan)) == 200
    with tx() as c:
        assert c.execute("select id from systems").fetchall() == [{"id": "C"}]


def test_repeated_replacement_restores_oldest_baseline_and_binding():
    post("setup", data={"name": "Стенд", "domain": "D"}).raise_for_status()
    load(systems("A,Один,D,P,one"))
    b = load(systems("A,Два,D,P,one"), 1)
    c = load(systems("A,Три,D,P,one"), 2)
    plan = {"operation": "withdraw", "targets": [c, b], "base": 3}
    assert preview(plan)["updates"] == ["systems:A"]
    assert publish(propose(plan)) == 200
    with tx() as cur:
        assert (
            cur.execute("select data->>'name' n from systems").fetchone()["n"] == "Один"
        )
        assert (
            cur.execute("select revision from source_bindings").fetchone()["revision"]
            == 1
        )


def test_undo_preserves_later_edits_and_rejects_overlapping_ones(monkeypatch):
    monkeypatch.setenv("OIDC_ISSUER", "urn:review")
    post("setup", data={"name": "Стенд", "domain": "D"}).raise_for_status()
    load(systems("A,Один,D,P,one\nB,Два,D,P,two"))
    plan = {
        "base": 1,
        "operation": "merge",
        "primary": "A",
        "others": ["B"],
        "choices": {"owner_group": "B"},
    }
    merged = propose(plan)
    assert publish(merged) == 200
    undo = {"operation": "undo", "base": 2, "target": merged}
    stale = propose(undo)
    with tx() as c:
        actor = Principal(
            "analyst",
            c.execute(
                "insert into principals(issuer,subject,role) values('urn:review','third','analyst') returning id"
            ).fetchone()["id"],
        )
        card = c.execute("select data from systems where id='A'").fetchone()["data"]
        card["purpose"] = "Поздняя правка"
        change = draft(c, actor, [["systems", card]], 2)["id"]
        advance(c, actor, change, "submit")
    for step, role in [
        ("review", "sender"),
        ("review", "receiver"),
        ("publish", "architect"),
    ]:
        post(f"changes/{change}/{step}", role).raise_for_status()
    assert publish(stale) == 409
    undo["base"] = 3
    assert "systems:A" in preview(undo)["preserved_edits"]
    assert publish(propose(undo)) == 200
    with tx() as c:
        card = c.execute("select data from systems where id='A'").fetchone()["data"]
        assert card["purpose"] == "Поздняя правка" and card["owner_group"] == "one"
    merged = propose({**plan, "base": 4})
    assert publish(merged) == 200
    card["owner_group"] = "third"
    assert publish(post("changes?kind=systems&base=5", data=card).json()["id"]) == 200
    assert (
        post(
            "registry/preview", data={"base": 6, "operation": "undo", "target": merged}
        ).status_code
        == 409
    )


def test_preserve_layout_only_member_and_do_not_disclose_view_owner():
    plan = chain()
    post(
        "views",
        "architect",
        {
            "title": "Закрытая раскладка",
            "flow": "S",
            "layout": {k: {"x": x, "y": 0} for x, k in enumerate("ABC")},
            "viewport": {"x": 0, "y": 0, "zoom": 1},
        },
    ).raise_for_status()
    r = preview(plan)
    assert r["withdrawn"] == []
    assert "systems:C" in r["protected"] and "Закрытая раскладка" not in str(r)
