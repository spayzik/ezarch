from test_core import client, post, publish
from apps.api.core import tx


def test_reversal_requires_new_approval_and_rechecks_conflicts():
    post("setup", data={"demo": True, "name": "D", "domain": "D"})
    source = {
        "environment": "PROD",
        "source": "a",
        "routes": [{"sender": "ESB", "receiver_alias": "External", "label": "A"}],
    }
    assert post("sources/routes", data=source).json() == 1
    assert publish(post("review/1?action=draft&target=ERP").json()) == 200

    def read(role="analyst"):
        return client.get("/api/v1/alias-decisions", headers={"X-Demo": role})

    def live():
        with tx() as c:
            return c.execute(
                "select system_id from aliases where alias='External'"
            ).fetchall()

    def reverse(i, revision, role="analyst"):
        return post(
            f"alias-decisions/{i}/reverse",
            role,
            {"revision": revision, "reason": "Проверка сопоставления"},
        )

    assert (
        read("reader").status_code == 403
        and reverse(1, 2, "architect").status_code == 403
    )
    assert read().json()["rows"][0]["proposal"] == 1
    assert reverse(1, 1).status_code == 409
    change = reverse(1, 2).json()["id"]
    assert reverse(1, 2).status_code == 409
    assert live() == [{"system_id": "ERP"}]
    assert post(f"changes/{change}/publish", "architect").status_code == 409
    assert publish(change) == 200 and not live()
    assert reverse(1, 3).status_code == 409
    assert publish(reverse(2, 3).json()["id"]) == 200
    assert live() == [{"system_id": "ERP"}]
    log = read("architect").json()["rows"]
    assert [r["operation"] for r in log] == ["restore", "remove", "bind"]
    assert [r["latest"] for r in log] == [True, False, False]
    assert publish(reverse(3, 4).json()["id"]) == 200
    with tx() as c:
        c.execute(
            "update systems set data=data || '{\"lifecycle\":\"archived\"}'::jsonb where id='ERP'"
        )
    assert reverse(4, 5).status_code == 409


def test_changed_endpoints_block_draft_and_publication():
    from apps.api.discovery import sync

    post("setup", data={"demo": True, "name": "D", "domain": "D"})

    def observe(receiver, date):
        with tx() as c:
            sync(
                c,
                "calls",
                dict(
                    source="gateway",
                    environment="PROD",
                    observed_at=date,
                    calls=[dict(id="step", sender="ESB", receiver=receiver, count=2)],
                ),
            )

    observe("ERP", "2026-01-01T10:00:00Z")
    url = "peer-reviews/1"
    assert post(url + "/request?recipient=receiver").is_success
    assert post(
        url + "/answer", "receiver", dict(decision="confirm", note="Control")
    ).is_success
    msg = dict(
        external_id="observed",
        interaction_id="new-interaction",
        interaction_name="Flow",
        local_code="S1",
        label="Demo",
        owner_group="bus",
        role="event",
        transport="HTTP",
        format="JSON",
    )
    i = post(url + "/draft", data=msg).json()["id"]
    observe("CPQ", "2026-01-02T10:00:00Z")
    assert publish(i) == 409
    with tx() as c:
        assert not c.execute("select 1 from flows where id='observed'").fetchone()
        assert c.execute("select rev from org").fetchone()["rev"] == 1
    url = "peer-reviews/2"
    assert post(url + "/request?recipient=receiver").is_success
    assert post(
        url + "/answer", "receiver", dict(decision="confirm", note="Control")
    ).is_success
    observe("ERP", "2026-01-03T10:00:00Z")
    assert post(url + "/draft", data=msg).status_code == 409


def test_rebind_after_reversal_preserves_old_decision():
    post("setup", data={"demo": True, "name": "D", "domain": "D"})
    source = {
        "environment": "PROD",
        "source": "a",
        "routes": [{"sender": "ESB", "receiver_alias": "External", "label": "A"}],
    }
    assert post("sources/routes", data=source).json() == 1
    assert publish(post("review/1?action=draft&target=ERP").json()) == 200
    assert (
        publish(
            post(
                "alias-decisions/1/reverse", data={"revision": 2, "reason": "Отзыв"}
            ).json()["id"]
        )
        == 200
    )
    assert (
        publish(
            post(
                "alias-decisions/2/reverse",
                data={"revision": 3, "reason": "Сверено", "target": "CPQ"},
            ).json()["id"]
        )
        == 200
    )
    with tx() as c:
        assert (
            c.execute("select system_id from aliases").fetchone()["system_id"] == "CPQ"
        )
        assert [
            x["record"]["system_id"]
            for x in c.execute("select record from alias_decisions order by id")
        ] == ["ERP", "ERP", "CPQ"]
