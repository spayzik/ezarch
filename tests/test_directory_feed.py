"""Synthetic AD, read-only export and OIDC are intentionally separate tests."""

import base64
import json
from pathlib import Path
from uuid import UUID

import pytest
from fastapi import HTTPException
from test_core import client, post
from test_identity import login as login  # noqa: PLC0414

from apps.api.core import tx
from apps.api.directory_feed import normalize
from apps.api.feeds import Feed


def export():
    return json.loads(Path("fixtures/directory/ad.json").read_text())


def test_directory_preview_scope_and_identity():
    data = export()
    endpoint = "sources/directory"
    for role in ("reader", "analyst", "architect", "auditor", "director"):
        assert post(endpoint + "?preview=true", role, data).status_code == 403
        assert (
            client.get("/api/v1/directory", headers={"X-Demo": role}).status_code == 403
        )
    result = post(endpoint + "?preview=true", "security", data)
    assert result.status_code == 200, result.text
    summary = result.json()
    assert (
        summary["created"] == 3 and summary["groups"] == 1 and summary["disabled"] == 1
    )
    assert summary["unresolved"] == 2
    with tx() as c:
        assert all(
            not c.execute(f"select 1 from {table}").fetchone()
            for table in (
                "sources",
                "directory",
                "directory_groups",
                "people",
                "principals",
            )
        )
    for _ in range(2):
        post(endpoint, "security", data).raise_for_status()
    assert post(endpoint + "?preview=true", "security", data).json()["repeated"]
    status = client.get("/api/v1/directory", headers={"X-Demo": "security"}).json()[0]
    assert status["directory"] == "synthetic-ad/TEST"
    assert status["accounts"] == 3 and status["linked"] == 0 and status["observed"]
    assert status["groups"][0]["active"] == 2
    assert status["groups"][0]["lead"] == "demo-lead"
    assert status["groups"][0]["deputy"] == "demo-deputy"
    for bad in (
        dict(data, complete=False),
        dict(data, users=[]),
        dict(data, users=data["users"] * 2),
        dict(data, groups=[dict(data["groups"][0], deputy=data["groups"][0]["lead"])]),
        dict(data, users=data["users"][:-1]),
        dict(data, **{"@odata.nextLink": "next"}),
    ):
        assert post(endpoint, "security", bad).status_code == 422
    with tx() as c:
        assert c.execute("select count(*) n from directory").fetchone()["n"] == 3
        assert c.execute("select count(*) n from directory_groups").fetchone()["n"] == 1
        assert not c.execute("select 1 from principals").fetchone()


def test_ldif_ad_and_ldap_stable_keys():
    data = export()
    user = data["users"][0]["objectGUID"]
    raw = base64.b64encode(UUID(user).bytes_le).decode()
    text = f"""version: 1

dn: uid=user,ou=allowed,dc=test
objectClass: user
objectGUID:: {raw}
sAMAccountName: demo-
 lead
userAccountControl: 512

dn: cn=ops,ou=allowed,dc=test
objectClass: groupOfNames
cn: test
entryUUID: {data["groups"][0]["objectGUID"]}
member: uid=user,ou=allowed,dc=test
owner: uid=user,ou=allowed,dc=test
"""
    envelope = {
        "source": data["source"],
        "observed_at": data["observed_at"],
        "ldif": text,
    }
    parsed = normalize(envelope)
    assert normalize(parsed) == parsed
    assert parsed["users"] == [
        {"objectGUID": user, "account": "demo-lead", "enabled": True}
    ]
    assert parsed["groups"][0]["lead"] == user
    for extra in (
        "description:< file:///tmp/unknown",
        "changetype: modify",
        "member: uid=unknown,dc=test",
        "member;range=0-1000: x",
    ):
        with pytest.raises(HTTPException):
            normalize(dict(envelope, ldif=text + extra))
    for url in (
        "ldap://directory.invalid:389",
        "ldaps://user@directory.invalid",
        "ldaps://example.invalid/path",
    ):
        with pytest.raises(ValueError):
            Feed(name="dir", kind="directory", environment="PROD", url=url)


def test_oidc_group_is_a_suggestion_and_disable_revokes_session(login, monkeypatch):
    from apps.api import provision

    security = login("security", "security")
    architect = login("architect", "architect")
    analyst = login("analyst", "analyst")
    analyst.post(
        "/api/v1/setup", json={"name": "Test", "domain": "D"}
    ).raise_for_status()
    with tx() as c:
        c.execute(
            """insert into systems(id,data) values('A','{"external_id":"A"}'),('B','{"external_id":"B"}')"""
        )
        c.execute(
            """insert into flows(id,data) values('S','{"interaction_id":"INT","sender":"A","receiver":"B","environment":"PROD","owner_group":"integration"}')"""
        )
    data = dict(export(), environment="PROD")
    api = "/api/v1/sources/directory"
    security.post(api, json=data).raise_for_status()
    path = "/api/v1/assignments?interaction=INT"
    assert not architect.get(path).json()["suggestions"]
    monkeypatch.setenv("EZ_DEMO", "0")
    for role, user in zip(("sender", "receiver"), data["users"][:2], strict=True):
        args = iter(
            [role, data["source"], user["objectGUID"], "Control " + role, "integration"]
        )
        monkeypatch.setattr(
            "sys.argv", ["provision", role, "--bind-directory", "--person"]
        )
        monkeypatch.setattr(provision, "getpass", lambda prompt, args=args: next(args))
        provision.main()
    sender = login("sender", None)
    deputy = login("receiver", None)
    assert not analyst.get(path).json()["suggestions"]
    review = architect.get(path).json()
    assert not review["active"]
    assert {s["duty"] for s in review["suggestions"]} == {"lead", "deputy"}
    for person in review["suggestions"]:
        request = {"interaction": "INT", "person": person["id"], "duty": person["duty"]}
        assert security.post("/api/v1/assignments", json=request).status_code == 403
        architect.post("/api/v1/assignments", json=request).raise_for_status()
    assert len(architect.get(path).json()["active"]) == 2
    data["users"][0]["sAMAccountName"] = "renamed"
    data["users"][0]["userAccountControl"] = 514
    data["observed_at"] = "2026-03-16T00:00:00Z"
    security.post(api, json=dict(data, environment="TEST")).raise_for_status()
    assert sender.get("/api/v1/state").is_success
    assert security.post(api + "?preview=true", json=data).json()["updated"] == 1
    assert sender.get("/api/v1/state").is_success
    security.post(api, json=data).raise_for_status()
    assert sender.get("/api/v1/state").status_code == 401
    assert deputy.get("/api/v1/state").is_success
    after = architect.get(path).json()
    assert [s["duty"] for s in after["active"]] == ["deputy"]
    assert [s["duty"] for s in after["suggestions"]] == ["deputy"]
    assert len(after["history"]) == 2
    login("sender", None, True)


def test_nested_cyclic_groups_resolve_members_without_truncating():
    from apps.api.directory_feed import normalize
    from datetime import UTC, datetime

    person = "00000000-0000-0000-0000-000000000001"
    outer = "00000000-0000-0000-0000-000000000002"
    inner = "00000000-0000-0000-0000-000000000003"
    result = normalize(
        {
            "source": "lab",
            "observed_at": datetime.now(UTC).isoformat(),
            "users": [{"objectGUID": person, "account": "lab", "enabled": True}],
            "groups": [
                {
                    "objectGUID": outer,
                    "team": "Outer",
                    "lead": person,
                    "members": [inner],
                },
                {"objectGUID": inner, "team": "Inner", "members": [outer, person]},
            ],
        }
    )
    assert all(x["members"] == [person] for x in result["groups"])
    assert result["groups"][0]["lead"] == person


def test_ldif_distinguished_names_match_insignificant_spacing():
    from datetime import UTC, datetime

    result = normalize(
        {
            "source": "lab",
            "observed_at": datetime.now(UTC).isoformat(),
            "ldif": (
                "dn: cn=Lab,ou=People,dc=example\nobjectClass: inetOrgPerson\n"
                "entryUUID: 00000000-0000-0000-0000-000000000001\nuid: lab\n\n"
                "dn: cn=Team,ou=Groups,dc=example\nobjectClass: groupOfNames\n"
                "entryUUID: 00000000-0000-0000-0000-000000000002\ncn: Team\n"
                "member: CN=lab, OU=people, DC=example\n"
            ),
        }
    )
    assert result["groups"][0]["members"] == ["00000000-0000-0000-0000-000000000001"]
