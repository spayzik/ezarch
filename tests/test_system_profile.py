from test_core import client, post, publish

from apps.api import identity
from apps.api.core import tx
from apps.api.systems import contacts


def seed_example():
    assert post(
        "setup", data={"name": "Проверка", "domain": "Домен", "demo": True}
    ).is_success


def card(code="ERP", role="analyst"):
    return client.get(f"/api/v1/systems/{code}", headers={"X-Demo": role})


def update(payload, tag, role="analyst"):
    return client.post(
        "/api/v1/systems/ERP/profile",
        headers={"X-Demo": role, "If-Match": tag},
        json=payload,
    )


def test_progressive_profile_requires_publication_and_preserves_existing_fields():
    seed_example()
    initial = card()
    initial_card = initial.json()
    assert initial_card["published_at"]
    assert initial_card["verified_at"] is None
    assert "description" in initial_card["completeness"]["missing"]
    stale = initial.headers["ETag"]
    proposed = {
        "full_name": "Управление ресурсами предприятия",
        "description": "Учёт и расчёт себестоимости",
        "prod_environment": "ERP PROD",
        "data_classification": "internal",
        "rpo_minutes": "0",
    }
    assert update(proposed, stale, "reader").status_code == 403
    assert update({"rpo_minutes": "15 min"}, stale).status_code == 422
    assert update({"owner_group": "не входит в договор"}, stale).status_code == 422
    change = update(proposed, stale)
    assert change.is_success, change.text
    assert card().json()["data"] == initial_card["data"]
    assert publish(change.json()["id"]) == 200
    updated = card()
    result = updated.json()
    for key, value in proposed.items():
        assert result["data"][key] == value
    assert result["data"]["owner_group"] == initial_card["data"]["owner_group"]
    assert (
        result["completeness"]["filled"] == initial_card["completeness"]["filled"] + 3
    )
    assert result["history"][0]["id"] == change.json()["id"]
    assert update({"description": "устарело"}, stale).status_code == 412
    for role, expected in (("reader", "ERP"), ("sales_reader", None)):
        search = client.get(
            "/api/v1/catalog/systems",
            params={"q": "себестоимости"},
            headers={"X-Demo": role},
        )
        assert search.is_success
        assert [x["external_id"] for x in search.json()["rows"]] == (
            [expected] if expected else []
        )

    basics = result["data"]
    changed_legacy = {
        key: basics[key] for key in ("name", "purpose", "domain", "owner_group")
    }
    changed_legacy["purpose"] = "Закупки и учёт"
    legacy_change = client.post(
        "/api/v1/systems/ERP/changes?action=edit",
        json=changed_legacy,
        headers={"X-Demo": "analyst", "If-Match": updated.headers["ETag"]},
    )
    assert publish(legacy_change.json()["id"]) == 200
    assert card().json()["data"]["description"] == proposed["description"]
    clear = update({"description": ""}, card().headers["ETag"])
    assert publish(clear.json()["id"]) == 200
    assert "description" in card().json()["completeness"]["missing"]


def test_directory_assignments_preserve_id_and_revalidate_publication():
    seed_example()
    endpoint = "/api/v1/systems/ERP/owner-candidates"
    assert client.get(endpoint, headers={"X-Demo": "reader"}).status_code == 403
    anchor = client.get(
        endpoint, headers={"X-Demo": "analyst"}, params={"q": "erp"}
    ).json()["people"][0]
    with tx() as c:
        people = c.execute(
            """insert into people(display_name,team,demo_code)
               values('Тестовый сотрудник','Контроль','registry-profile')
               returning id::text"""
        ).fetchone()
    selected, reserve = anchor["id"], people["id"]
    tag = card().headers["ETag"]
    assert (
        update({"business_owner_id": selected, "deputy_id": selected}, tag).status_code
        == 422
    )
    assert (
        update(
            {"business_owner_id": "00000000-0000-0000-0000-000000000001"}, tag
        ).status_code
        == 422
    )
    draft = update({"business_owner_id": selected}, tag)
    assert publish(draft.json()["id"]) == 200
    profile = card().json()["responsibilities"]["business_owner_id"]
    assert profile["active"] is True and profile["id"] == selected
    assert card(role="reader").json()["responsibilities"] == {}
    for path in ("/api/v1/systems/ERP", "/api/v1/catalog/systems", "/api/v1/state"):
        response = client.get(path, headers={"X-Demo": "reader"}).raise_for_status()
        assert "business_owner_id" not in response.text
        assert selected not in response.text
    with tx() as c:
        c.execute(
            "update people set display_name='Обновлённое имя' where id=%s", (selected,)
        )
    profile = card().json()["responsibilities"]["business_owner_id"]
    assert profile["id"] == selected
    assert profile["person"]["display_name"] == "Обновлённое имя"

    draft = update({"deputy_id": reserve}, card().headers["etag"])
    assert draft.is_success
    with tx() as c:
        c.execute("delete from people where id=%s", (reserve,))
    assert publish(draft.json()["id"]) == 409
    assert "deputy_id" not in card().json()["data"]
    with tx() as c:
        c.execute("delete from people where id=%s", (selected,))
    inactive = card().json()["responsibilities"]["business_owner_id"]
    assert inactive == {"id": selected, "active": False, "person": None}
    removal = update({"business_owner_id": None}, card().headers["ETag"])
    assert publish(removal.json()["id"]) == 200
    assert "business_owner_id" not in card().json()["responsibilities"]


def test_protected_directory_excludes_other_issuer_and_disabled_principal(monkeypatch):
    issuer = "https://identity.example.test"
    monkeypatch.setattr(identity, "DEMO", False)
    monkeypatch.setenv("OIDC_ISSUER", issuer)
    with tx() as c:
        for i, member_issuer, enabled in (
            (1, issuer, True),
            (2, issuer, False),
            (3, "https://separate.example.test", True),
        ):
            principal = c.execute(
                """insert into principals(issuer,subject,role,enabled)
                   values(%s,%s,'reader',%s) returning id""",
                (member_issuer, f"subject-{i}", enabled),
            ).fetchone()
            c.execute(
                "insert into people(principal,display_name,team) values(%s,%s,'Контроль')",
                (principal["id"], f"Сотрудник {i}"),
            )
        assert [x["display_name"] for x in contacts(c)] == ["Сотрудник 1"]
