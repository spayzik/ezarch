"""Read-only connector test against a private, disposable OpenLDAP server on loopback."""

import argparse
import json
import os
import secrets
import subprocess
import time
from pathlib import Path

from apps.api.directory_feed import read_ldap
from apps.api.feeds import Feed

IMAGE = "osixia/openldap:1.5.0@sha256:18742e9c449c9c1afe129d3f2f3ee15fb34cc43e5f940a20f3399728f41d7c28"


def docker(*args, body=None, env=None):
    return subprocess.run(
        ["docker", *args],
        check=True,
        capture_output=True,
        text=True,
        input=body,
        env=env,
        timeout=120,
    ).stdout.strip()


def check_jobs(feed):
    from fastapi.testclient import TestClient

    from apps.api.main import app
    from apps.api.worker import work

    if os.getenv("DB_NAME") != "ezarch_test":
        raise RuntimeError("Only a dedicated ezarch_test database is supported")
    os.environ["EZ_FEEDS"] = json.dumps([feed.model_dump()])
    headers = {"X-Demo": "security"}

    def fetch(path):
        result = client.get("/api/v1/" + path, headers=headers)
        result.raise_for_status()
        return result.json()

    with TestClient(app) as client:
        if not client.get("/api/v1/state", headers={"X-Demo": "analyst"}).json()["org"]:
            client.post(
                "/api/v1/setup",
                json={"name": "Control", "domain": "D"},
                headers={"X-Demo": "analyst"},
            ).raise_for_status()
        assert (
            client.post(
                "/api/v1/feeds/local", headers={"X-Demo": "analyst"}
            ).status_code
            == 403
        )
        before = fetch("directory")
        for query in ("?check=true", "?preview=true", "", ""):
            answer = client.post("/api/v1/feeds/local" + query, headers=headers)
            answer.raise_for_status()
            assert work()
            job = fetch("feeds")[0]["history"][0]
            assert job["status"] == "done" and job["id"] == answer.json()["id"]
            if query:
                assert fetch("directory") == before
        assert job["result"]["directory"]["repeated"] and job["result"]["repeated"]
        saved = next(
            row for row in fetch("directory") if row["directory"] == "local/TEST"
        )
        assert saved["groups"][0]["active"] == 2
        assert saved["groups"][0]["lead"] == "owner"
        assert saved["groups"][0]["deputy"] == "deputy"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--jobs",
        action="store_true",
        help="Also use the isolated demo API, worker and ezarch_test",
    )
    args = parser.parse_args()
    if os.getenv("EZ_DEMO") != "1":
        raise SystemExit("Synthetic local profile only")
    tmp = {
        k: secrets.token_urlsafe(24)
        for k in (
            "LDAP_ADMIN_PASSWORD",
            "LDAP_CONFIG_PASSWORD",
            "LDAP_READONLY_USER_PASSWORD",
        )
    }
    container = docker(
        "run",
        "--rm",
        "-d",
        "-p",
        "127.0.0.1::389",
        "-e",
        "LDAP_TLS=false",
        "-e",
        "LDAP_READONLY_USER=true",
        *[a for k in tmp for a in ("-e", k)],
        IMAGE,
        "--copy-service",
        env={**os.environ, **tmp},
    )
    try:
        for _ in range(60):
            try:
                docker(
                    "exec",
                    container,
                    "ldapsearch",
                    "-x",
                    "-H",
                    "ldap://localhost",
                    "-b",
                    "",
                    "-s",
                    "base",
                    "namingContexts",
                )
                break
            except subprocess.CalledProcessError:
                time.sleep(1)
        else:
            raise TimeoutError("OpenLDAP unavailable")
        # Populate only this temporary fixture. The adapter receives separate read-only credentials.
        extra = {f"test-{n:03}" for n in range(100)}
        ldif = Path("fixtures/directory/test.ldif").read_text()
        for uid in sorted(extra):
            ldif += f"\ndn: uid={uid},ou=allowed,dc=example,dc=org\nobjectClass: inetOrgPerson\nuid: {uid}\ncn: Synthetic {uid}\nsn: Test\n"
        docker(
            "exec",
            "-i",
            container,
            "sh",
            "-ec",
            'umask 077; printf %s "$LDAP_ADMIN_PASSWORD" >/tmp/seed-pw; ldapadd -x -H ldap://localhost -D cn=admin,dc=example,dc=org -y /tmp/seed-pw',
            body=ldif,
        )
        port = int(docker("port", container, "389/tcp").rsplit(":", 1)[1])
        os.environ["EZ_LDAP_BASE_local"] = "ou=allowed,dc=example,dc=org"
        os.environ["EZ_LDAP_BIND_local"] = "cn=readonly,dc=example,dc=org"
        os.environ["EZ_LDAP_PASSWORD_local"] = tmp["LDAP_READONLY_USER_PASSWORD"]
        feed = Feed(
            kind="directory",
            name="local",
            environment="TEST",
            url=f"ldap://127.0.0.1:{port}",
        )
        first = read_ldap(feed)
        second = read_ldap(feed)
        assert all(first[k] == second[k] for k in ("users", "groups"))
        users = {x["account"]: x["objectGUID"] for x in first["users"]}
        assert set(users) == {"owner", "deputy"} | extra
        assert len(first["groups"]) == 1
        team = first["groups"][0]
        assert set(team["members"]) == {users["owner"], users["deputy"]}
        assert team["lead"] == users["owner"] and team["deputy"] == users["deputy"]
        if args.jobs:
            check_jobs(feed)
        print(
            json.dumps(
                {
                    "mode": feed.mode,
                    "users": len(users),
                    "groups": 1,
                    "outside_returned": False,
                    "stable_ids": True,
                    "assignable_roles": ["lead", "deputy"],
                    "runs": 2,
                    "via_worker": args.jobs,
                }
            )
        )
    finally:
        docker("stop", container)


if __name__ == "__main__":
    main()
