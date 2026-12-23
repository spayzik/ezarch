"""Upload synthetic sources and score their API proposals against a separate truth file."""

import argparse
import base64
import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse

import httpx

TYPES = {
    "routes": "routes",
    "routes-stale": "routes",
    "openapi": "openapi",
    "prometheus": "prometheus",
    "1c": "1c",
}


def call(client, path, body=None, role="analyst"):
    response = client.request(
        "GET" if body is None else "POST", path, headers={"X-Demo": role}, json=body
    )
    response.raise_for_status()
    return response.json()


def relation(env, src, dst):
    return env, src, dst


def metrics(found, expected):
    tp = len(found & expected)
    fp = len(found - expected)
    fn = len(expected - found)
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
    }


def upload(client, folder, kind, name):
    f = folder / f"{name}.json"
    raw = f.read_bytes()
    body = {
        "name": name,
        "kind": kind,
        "environment": "PROD",
        "observed_at": "2026-03-16T00:00:00Z",
        "content": base64.b64encode(raw).decode(),
    }
    preview = call(client, "feed-files", body)
    body["expected"] = preview["fingerprint"]
    first = call(client, "feed-files", body)
    second = call(client, "feed-files", body)
    assert second["repeated"] and not second["created"]
    return {
        "created": first["created"],
        "repeat_created": second["created"],
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("truth", type=Path)
    parser.add_argument("--url", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    parsed = urlparse(args.url)
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or parsed.port is None:
        parser.error("Use an isolated demo bound to loopback")
    with httpx.Client(
        base_url=args.url.rstrip("/") + "/api/v1/", timeout=40, trust_env=False
    ) as client:
        before = call(client, "state")["org"]
        assert before["name"] == "Синтетический ландшафт R11"
        directory = json.loads((args.input / "directory.json").read_text())
        imported = call(client, "sources/directory?preview=true", directory, role="security")
        call(client, "sources/directory", directory, role="security")
        directory_repeat = call(
            client, "sources/directory?preview=true", directory, role="security"
        )
        copies = {}
        for name, kind in TYPES.items():
            copies[name] = upload(client, args.input, kind, name)
        proposals = call(client, "review")["rows"]
        revision_after = call(client, "state")["org"]["rev"]
        duplicate_csv = (args.input / "duplicates.csv").read_text()
        job = call(
            client,
            "imports",
            {"files": {"systems.csv": duplicate_csv}, "namespace": "legacy-register"},
        )
        import time

        for _ in range(100):
            res = call(client, "jobs/" + str(job["id"]))
            if res["status"] in ("done", "cancelled", "failed"):
                break
            time.sleep(0.15)
        assert res["status"] == "done"
        duplicates = res["result"]
        # The oracle is opened only after all application calls have finished.
        truth = json.loads(args.truth.read_text())
        valid_systems = {s["external_id"] for s in truth["systems"]}
        prod = [f for f in truth["flows"] if f["environment"] == "PROD"]
        route_truth = {
            relation(f["environment"], f["sender"], f["receiver"])
            for f in prod[120:300]
        }
        prom_truth = {
            relation(f["environment"], f["sender"], f["receiver"]) for f in prod[400:]
        }
        all_truth = {
            relation(f["environment"], f["sender"], f["receiver"])
            for f in truth["flows"]
        }
        route_found, prom_found = set(), set()
        unknown = 0
        stale, conflicts = 0, 0
        for row in proposals:
            evidence = row["evidence"]
            name = row["source"]
            if name.endswith("/file:routes") and "route" in evidence:
                route = evidence["route"]
                if {route.get("sender"), route.get("receiver")} <= valid_systems:
                    route_found.add(
                        relation(row["environment"], route["sender"], route["receiver"])
                    )
                else:
                    unknown += 1
            if name.endswith("/file:prometheus") and "participants" in evidence:
                people = evidence["participants"]
                if all(p["reason"] in ("ID", "алиас") for p in people):
                    prom_found.add(
                        relation(row["environment"], people[0]["id"], people[1]["id"])
                    )
                else:
                    unknown += 1
            if name.endswith("/file:routes-stale") and "route" in evidence:
                stale += 1
            if name.endswith("/file:1c") and row.get("owner_conflict"):
                conflicts += 1
        found = route_found | prom_found
        expected = route_truth | prom_truth
        report = {
            "routes": metrics(route_found, route_truth),
            "prometheus": metrics(prom_found, prom_truth),
            "eligible": metrics(found, expected),
            "all_landscape": metrics(found, all_truth),
            "excluded_relations": len(all_truth - expected),
            "all_relations": len(all_truth),
            "unknown_proposals": unknown,
            "stale_proposals": stale,
            "owner_conflicts": conflicts,
            "read_sources": copies,
            "directory_repeat": directory_repeat.get("repeated"),
            "directory_users": imported.get("created"),
            "duplicate_preview_items": len(duplicates["items"]),
            "duplicate_name_candidates": len(duplicates["duplicates"]),
            "duplicate_preview_keys": sorted(duplicates),
            "catalog_revision_changed": revision_after != before["rev"],
            "eligible_nonempty": bool(found),
        }
        args.out.write_text(json.dumps(report, indent=2))
        print(json.dumps(report, ensure_ascii=False))
        assert not report["catalog_revision_changed"]
        assert found, "An empty result does not fulfil the evaluation"


if __name__ == "__main__":
    main()
