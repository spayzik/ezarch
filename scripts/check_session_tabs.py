"""Opt-in browser checks. Run with PYTHONPATH=tests:. and the isolated ezarch_test."""

import json
import os
import subprocess

import pytest
from conftest import reset  # noqa: F401
from test_identity import login  # noqa: F401

from apps.api import identity, worker
from apps.api.core import advance, draft, tx
from apps.api.main import seed


@pytest.mark.parametrize(
    "role,view",
    [
        ("analyst", "assistant"),
        ("auditor", "assistant"),
        ("sales_reader", "assistant"),
        ("sales_reader", "systems/CPQ"),
    ],
)
@pytest.mark.usefixtures("reset")
def test_return_to_open_tab(login, role, view, monkeypatch):
    # Bind requests from the private browser context to the OIDC fixture's
    # TestClient over stdin/stdout. No test impersonation endpoints are served.
    assert os.environ["DB_NAME"] == "ezarch_test"
    with monkeypatch.context() as demo:
        demo.setattr(identity, "DEMO", True)
        with tx() as c:
            seed(c)
    user = login("qa-user", role)
    admin = login("qa-admin", "security")

    def policy(version, hidden):
        domains = admin.get("/api/v1/access").json()["available"]
        admin.put(
            "/api/v1/access",
            headers={"If-Match": f'"{version}"'},
            json={"domains": domains, "hidden": hidden},
        ).raise_for_status()

    if role == "auditor":
        policy(1, [])

    def revoke():
        nonlocal user
        if role == "analyst":
            with tx() as c:
                c.execute("update principals set role='reader' where subject='qa-user'")
            user = login("qa-user", None)
        elif role == "auditor":
            policy(2, ["FLD-41"])
        else:
            with tx() as c:
                system = c.execute(
                    "select data from systems where id='CPQ'"
                ).fetchone()["data"]
                change = draft(
                    c, "analyst", [["systems", {**system, "domain": "Учёт"}]], 1
                )
                for person, action in (
                    ("analyst", "submit"),
                    ("sender", "review"),
                    ("receiver", "review"),
                    ("architect", "publish"),
                ):
                    advance(c, person, change["id"], action)
            assert user.get("/api/v1/systems/CPQ").status_code == 404

    with subprocess.Popen(
        ["node", "scripts/session-tabs.mjs", role, view],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as proc:
        try:
            for line in proc.stdout:
                req = json.loads(line)
                if req.get("revoke"):
                    revoke()
                    result = {}
                else:
                    path = req["path"]
                    assert path.startswith(("/auth/session", "/api/v1/"))
                    if req["method"] == "POST":
                        assert path == "/api/v1/assistant"
                        response = user.post(path, json=req["data"])
                        assert worker.work()
                    else:
                        response = user.get(path)
                    result = {"status": response.status_code, "json": response.json()}
                print(json.dumps(result), file=proc.stdin, flush=True)
            assert proc.wait(timeout=10) == 0
        finally:
            if proc.poll() is None:
                proc.terminate()
