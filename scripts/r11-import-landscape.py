"""Publish bounded CSV batches through the existing API and report exact totals."""

import argparse
import hashlib
import json
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

ORG = "Синтетический ландшафт R11"


def request(client, path, body=None, role="analyst", key=None):
    headers = {"X-Demo": role}
    if key:
        headers["Idempotency-Key"] = key
    result = client.request(
        "GET" if body is None else "POST", path, headers=headers, json=body
    )
    if not result.is_success:
        raise RuntimeError(
            f"{path} · {result.status_code} · {result.json().get('detail')}"
        )
    return result.json()


def wait(client, job):
    until = time.monotonic() + 120
    while time.monotonic() < until:
        row = request(client, f"jobs/{job}")
        if row["status"] == "done":
            return row["result"]
        if row["status"] in ("failed", "cancelled"):
            raise RuntimeError(row["result"])
        time.sleep(0.10)
    raise TimeoutError(job)


def ingest(client, folder, chunk):
    filename = chunk["file"]
    raw = (folder / filename).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == chunk["sha256"]
    body = {
        "files": {filename: raw.decode()},
        "sheets": {filename: chunk["kind"]},
        "namespace": "r11-control-registry",
    }
    layout = request(client, "imports/layout", body)
    assert layout[0]["headers"][0] == "external_id"
    revision = request(client, "state")["org"]["rev"]
    identifier = f"R11:{chunk['sha256']}:{revision}"
    job = request(client, "imports", body, key=identifier)["id"]
    assert request(client, "imports", body, key=identifier)["id"] == job
    result = wait(client, job)
    if result["errors"]:
        raise RuntimeError({"file": filename, "errors": result["errors"][:3]})
    selection = list(range(len(result["items"])))
    if selection:
        assert len(selection) == chunk["rows"]
        path = f"imports/{job}/apply?base={result['base']}"
        draft = request(client, path, selection, key=identifier)
        assert draft == request(client, path, selection, key=identifier)
        for action, role in (
            ("submit", "analyst"),
            ("review", "sender"),
            ("review", "receiver"),
            ("publish", "architect"),
        ):
            item = request(client, f"changes/{draft['id']}/{action}", {}, role)
        assert item["status"] == "published"
    return len(selection)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--url", required=True)
    parser.add_argument("--stop-after", type=int)
    args = parser.parse_args()
    parsed = urlparse(args.url)
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or parsed.port is None:
        parser.error("Use an isolated demo bound to loopback")
    manifest = json.loads((args.input / "manifest.json").read_text())
    with httpx.Client(
        base_url=args.url.rstrip("/") + "/api/v1/", timeout=40, trust_env=False
    ) as client:
        org = request(client, "state")["org"]
        if not org:
            request(client, "setup", {"name": ORG, "domain": "Контроль"})
        else:
            assert org["name"] == ORG, "Use a separate empty test organization"
        count = 0
        for i, chunk in enumerate(manifest[: args.stop_after], 1):
            t = time.monotonic()
            rows = ingest(client, args.input, chunk)
            count += rows
            print(
                json.dumps(
                    {
                        "chunk": i,
                        "file": chunk["file"],
                        "published": rows,
                        "seconds": round(time.monotonic() - t, 3),
                    }
                ),
                flush=True,
            )
        totals = {
            k: request(client, f"catalog/{k}?limit=1")["total"]
            for k in ("systems", "flows", "fields")
        }
        print(json.dumps({"published": count, "catalog_totals": totals}), flush=True)


if __name__ == "__main__":
    main()
