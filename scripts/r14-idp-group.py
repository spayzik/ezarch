"""Manage only the disposable local HTTPS Keycloak test user's membership."""

import os
import ssl
import sys
import time
from pathlib import Path
from uuid import UUID

import httpx

if (
    os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
    or os.getenv("OIDC_ISSUER") != "https://localhost:56953/realms/ezarch"
):
    raise RuntimeError("Only the ephemeral test realm is allowed")
directory = Path(sys.argv[1])
method = {"remove": "DELETE", "restore": "PUT"}[sys.argv[2]]
uid = str(UUID(os.environ["USER_UUID"]))
with httpx.Client(
    base_url="https://localhost:56953",
    verify=ssl.create_default_context(cafile=str(directory / "ca.pem")),
    trust_env=False,
    timeout=8,
) as client:
    login = client.post(
        "/realms/master/protocol/openid-connect/token",
        data={
            "username": "r14-runner",
            "password": os.environ["KC_BOOTSTRAP_ADMIN_PASSWORD"],
            "grant_type": "password",
            "client_id": "admin-cli",
        },
    )
    if login.status_code != 200:
        raise RuntimeError("Test IdP did not authorize group management")
    client.headers["Authorization"] = "Bearer " + login.json()["access_token"]
    prefix = "/admin/realms/ezarch"
    groups = client.get(prefix + "/groups").json()
    (group,) = (item for item in groups if item["name"] == "Architecture")
    url = f"{prefix}/users/{uid}/groups"
    if client.request(method, url + "/" + str(UUID(group["id"]))).status_code != 204:
        raise RuntimeError("Test group change failed")
    changed = time.time_ns() // 1_000_000
    present = any(item["id"] == group["id"] for item in client.get(url).json())
    if present != (method == "PUT"):
        raise RuntimeError("Test IdP membership differs")
    marker = directory / "changed.tmp"
    marker.write_text(str(changed))
    marker.replace(directory / (sys.argv[2] + "-complete"))
