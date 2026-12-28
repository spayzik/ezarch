"""Measure new, controlled transport evidence on the fixed R11 inventory.

The test driver replays a subset of the input routes into a loopback sink.
The observer sees successful requests, not the manifest, oracle or flow IDs.
Only score() reads truth, after the last application request.
"""

import argparse
import base64
import csv
import hashlib
import http.client
import json
from collections import Counter, defaultdict
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

import httpx

ENVIRONMENTS = ("PROD", "TEST", "DEV")


def play(inputs):
    """Simulated invocation of virtual services. No user-supplied network target."""
    observed = Counter()

    class Receiver(BaseHTTPRequestHandler):
        def do_HEAD(self):
            env, source, target = self.path.strip("/").split("/")
            observed[env, source, target] += 1
            self.send_response(204)
            self.end_headers()

        def log_message(self, *_):
            pass

    workload = []
    for part in json.loads((inputs / "manifest.json").read_text()):
        if part["kind"] != "flows":
            continue
        path = (inputs / part["file"]).resolve()
        assert path.parent == inputs.resolve()
        assert hashlib.sha256(path.read_bytes()).hexdigest() == part["sha256"]
        with path.open(encoding="utf-8-sig") as file:
            for row in csv.DictReader(file):
                # Skip 1/5 of the virtual workload by hash. Selection is blind to
                # ground truth, existing evidence and the expected gaps.
                key = hashlib.sha256(row["external_id"].encode()).hexdigest()
                if int(key, 16) % 5:
                    workload.append(
                        (row["environment"], row["sender"], row["receiver"])
                    )
    assert 0 < len(workload) < 1500
    workload.append(("PROD", "unmapped-client", "unmapped-peer"))
    with HTTPServer(("127.0.0.1", 0), Receiver) as listener:
        thread = Thread(target=listener.serve_forever, daemon=True)
        thread.start()
        try:
            for pair in workload:
                conn = http.client.HTTPConnection(*listener.server_address, timeout=5)
                try:
                    conn.request("HEAD", "/" + "/".join(pair))
                    assert conn.getresponse().status == 204
                finally:
                    conn.close()
        finally:
            listener.shutdown()
            thread.join()
    assert sum(observed.values()) == len(workload)
    return observed


def api(client, path, body=None):
    response = client.request(
        "POST" if body else "GET", path, headers={"X-Demo": "analyst"}, json=body
    )
    response.raise_for_status()
    return response.json()


def export(client, observed):
    stamp = datetime.now(UTC).replace(microsecond=0)
    snapshots = {}
    for env in ENVIRONMENTS:
        samples = [
            {
                "metric": {
                    "__name__": "ezarch_calls_5m",
                    "sender": a,
                    "receiver": b,
                    "environment": e,
                    "status": "ok",
                },
                "value": [int(stamp.timestamp()), str(count)],
            }
            for (e, a, b), count in sorted(observed.items())
            if env == e
        ]
        raw = json.dumps(
            {"status": "success", "data": {"resultType": "vector", "result": samples}}
        ).encode()
        batch = {
            "kind": "prometheus",
            "name": "r13-loopback",
            "environment": env,
            "content": base64.b64encode(raw).decode(),
            "observed_at": stamp.isoformat(),
        }
        preview = api(client, "feed-files", batch)
        assert preview["count"] == len(samples)
        batch["expected"] = preview["fingerprint"]
        saved = api(client, "feed-files", batch)
        replay = api(client, "feed-files", batch)
        assert (
            saved["snapshot"] == replay["snapshot"]
            and replay["repeated"]
            and not replay["created"]
        )
        snapshots[env] = {
            key: saved[key]
            for key in ("snapshot", "count", "created", "fingerprint", "observed")
        }
    return snapshots


def read(client):
    states = {}
    unresolved = []
    for env in ENVIRONMENTS:
        offset = 0
        while True:
            page = api(
                client, f"review/relations?environment={env}&limit=200&offset={offset}"
            )
            for row in page["rows"]:
                edge = (page["environment"], row["sender"], row["receiver"])
                if row["state"] == "unresolved":
                    unresolved.append(edge)
                else:
                    assert edge not in states
                    states[edge] = row["state"]
            if not page["more"]:
                break
            assert len(page["rows"]) == 200
            offset += len(page["rows"])
    return states, unresolved


def baseline(client, known):
    # Reproduce the original frozen eligibility rule, not current freshness.
    supported = set()
    for row in api(client, "review")["rows"]:
        data = row["evidence"]
        if row["source"] == "routes/file:routes" and "route" in data:
            a, b = data["route"].get("sender"), data["route"].get("receiver")
            if {a, b} <= known:
                supported.add((row["environment"], a, b))
        if row["source"] == "calls/file:prometheus" and "participants" in data:
            ends = data["participants"]
            if all(p["reason"] in ("ID", "алиас") for p in ends):
                supported.add((row["environment"], *(p["id"] for p in ends)))
    return supported


def metrics(found, expected):
    tp = len(found & expected)
    return {
        "tp": tp,
        "fp": len(found - expected),
        "fn": len(expected - found),
        "precision": tp / len(found) if found else None,
        "recall": tp / len(expected),
    }


def score(oracle, before, after, old):
    truth = json.loads(oracle.read_text())
    expected = defaultdict(set)
    for flow in truth["flows"]:
        expected[flow["environment"], flow["sender"], flow["receiver"]].add(
            flow["external_id"]
        )
    supported = {k for k, s in after.items() if s == "observed"}
    prior = {k for k, s in before.items() if s == "observed"}
    stale = set(truth["stale"])
    unknown = set(truth["unknown"])
    groups = defaultdict(set)
    for key, ids in expected.items():
        category = (
            "original"
            if key in old
            else "declared_only"
            if before.get(key) == "declared"
            else "stale_only"
            if ids & stale
            else "unknown_party"
            if ids & unknown
            else "no_cross_source_evidence"
        )
        groups[category].add(key)
    all_edges = set(expected)
    return {
        "original_as_scored": metrics(old, all_edges),
        "current_before": metrics(prior, all_edges),
        "current_after": metrics(supported, all_edges),
        "historic_or_current": metrics(old | supported, all_edges),
        "groups": {
            k: {"total": len(v), "observed_now": len(supported & v)}
            for k, v in sorted(groups.items())
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("oracle", type=Path)
    parser.add_argument("--url", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    parsed = urlsplit(args.url)
    if (
        parsed.scheme != "http"
        or parsed.hostname != "127.0.0.1"
        or not parsed.port
        or parsed.username
        or parsed.password
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        parser.error("Use an isolated demo bound to loopback")
    with httpx.Client(
        base_url=args.url.rstrip("/") + "/api/v1/", timeout=90, trust_env=False
    ) as client:
        state = api(client, "state")
        org = state["org"]
        assert org["name"] == "Синтетический ландшафт R11"
        known = {row["external_id"] for row in state["systems"]}
        assert len(known) == 150
        old = baseline(client, known)
        before, unresolved = read(client)
        calls = play(args.inputs)
        snapshots = export(client, calls)
        after, pending = read(client)
        assert api(client, "state")["org"] == org
    report = score(args.oracle, before, after, old)
    report.update(
        snapshots=snapshots,
        requests=sum(calls.values()),
        revision=org["rev"],
        unresolved_before=len(unresolved),
        unresolved_after=len(pending),
        scope="synthetic loopback replay",
    )
    args.out.write_text(json.dumps(report, indent=2))
    print(
        "::notice title=Enrichment::"
        + json.dumps({k: v for k, v in report.items() if k != "snapshots"})
    )
    assert report["original_as_scored"]["tp"] == 279
    assert report["current_after"]["fp"] == 0 and report["current_after"]["tp"] > len(
        old
    )
    assert ("PROD", "unmapped-client", "unmapped-peer") in pending
    assert set(unresolved) <= set(pending)


if __name__ == "__main__":
    main()
