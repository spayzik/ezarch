"""Compensate an isolated copy of the large import, exclusively via application APIs."""

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from apps.api import registry_actions
from apps.api.main import app


def main():
    if (
        os.getenv("DB_NAME") != "ezarch_r122_withdraw"
        or os.getenv("EZ_DEMO") != "1"
        or os.getenv("DB_HOST") != "127.0.0.1"
    ):
        raise RuntimeError("Dedicated disposable demo clone required")
    out = Path(sys.argv[1])
    c = TestClient(app, base_url="http://testserver/api/v1/")

    def call(path, body=None, role="analyst"):
        r = c.request(
            "GET" if body is None else "POST", path, json=body, headers={"X-Demo": role}
        )
        if not r.is_success:
            print(f"::error title=Withdrawal::{path} status {r.status_code}")
        r.raise_for_status()
        return r.json()

    def totals():
        return [
            call(f"catalog/{kind}?limit=1")["total"]
            for kind in ("systems", "flows", "fields")
        ]

    def publish(change):
        for action, actor in [
            ("submit", "analyst"),
            ("review", "sender"),
            ("review", "receiver"),
            ("publish", "architect"),
        ]:
            result = call(f"changes/{change}/{action}", {}, actor)
        assert result["status"] == "published"

    org = call("state")["org"]
    initial = totals()
    assert org["name"] == "Синтетический ландшафт R11" and initial == [150, 1500, 15000]
    batches = call("registry/actions?code=REG-000")["imports"]
    assert sum(x["records"] for x in batches) == sum(initial)
    assert all(x["source"] == "r11-control-registry" for x in batches)
    rev = org["rev"]
    label = "Уточнено после публикации"
    for key in ["REG-000", "REG-001"]:
        card = call("systems/" + key)["data"]
        data = {
            k: card[k]
            for k in ("external_id", "name", "domain", "purpose", "owner_group")
        }
        data["purpose"] = label
        publish(call(f"changes?kind=systems&base={rev}", data)["id"])
        rev += 1
    doc = call(
        "documents",
        {
            "system_id": "REG-002",
            "source": "DEMO-DEPENDENCY",
            "title": "Поздний документ",
            "body": "Сохранить основание",
        },
    )
    start = time.monotonic()
    assert len(batches) == 43
    plan = {"operation": "withdraw", "base": rev, "targets": [b["id"] for b in batches]}
    initial_plan = call("registry/preview", plan)
    assert "systems:REG-003" in initial_plan["withdrawn"]
    plan["keep"] = ["systems:REG-003"]
    preview = call("registry/preview", plan)
    assert preview["fingerprint"] != initial_plan["fingerprint"]
    protected = set(preview["protected"])
    removed = len(preview["withdrawn"])
    assert removed == 16646 and not preview["conflicts"]
    request = {
        "plan": plan,
        "fingerprint": preview["fingerprint"],
        "reason": "Контроль ошибочной выгрузки на отдельной копии",
    }
    proposal = call("registry/propose", request)
    assert call("registry/propose", request) == proposal
    path = f"changes/{proposal['id']}"
    for action, role in (
        ("submit", "analyst"),
        ("review", "sender"),
        ("review", "receiver"),
    ):
        call(f"{path}/{action}", {}, role)
    assert totals() == initial
    move = registry_actions.move_to_archive
    moved = []

    def interrupt(*args):
        move(*args)
        moved.append(args[1])
        if args[1] == "fields":
            raise RuntimeError("controlled interruption")

    with patch.object(registry_actions, "move_to_archive", interrupt):
        try:
            call(path + "/publish", {}, "architect")
        except RuntimeError as err:
            assert str(err) == "controlled interruption"
        else:
            raise AssertionError("Expected rollback of interrupted withdrawal")
    assert (
        "fields" in moved and totals() == initial and call("state")["org"]["rev"] == rev
    )
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(lambda _: call(path + "/publish", {}, "architect"), range(2))
        )
    assert results == [{"status": "published"}] * 2
    assert call("registry/propose", request) == proposal
    assert call("state")["org"]["rev"] == rev + 1
    assert not call("registry/actions?code=REG-000")["imports"]
    report = {
        "initial": initial,
        "batches": batches,
        "after_interruption": initial,
        "proposal": proposal["id"],
        "base": rev,
        "revision": rev + 1,
        "retry": True,
        "concurrent_requests": 2,
        "publications": 1,
    }
    report.update(
        after=totals(),
        protected=sorted(protected),
        removed=removed,
        seconds=round(time.monotonic() - start, 3),
    )
    out.write_text(json.dumps(report, indent=2))
    assert report["after"] == [4, 0, 0] and removed == 16646, report["after"]
    assert protected == {f"systems:REG-00{i}" for i in range(4)}
    for key in ["REG-000", "REG-001"]:
        assert call("systems/" + key)["data"]["purpose"] == label
    assert call("documents/" + str(doc["id"]))["system_id"] == "REG-002"
    print(
        f"::notice title=Withdrawal::{initial} to {report['after']}, {len(batches)} batches, one publication, 2 racing requests, interrupted transaction restored, {removed} removed in {report['seconds']} s"
    )


if __name__ == "__main__":
    main()
