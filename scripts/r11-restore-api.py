"""Verify the restored side through normal API roles, then add a controlled draft."""

import argparse
import json
from urllib.parse import urlparse

import httpx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("restored")
    parser.add_argument("--period", type=int, action="append")
    args = parser.parse_args()
    for url in (args.source, args.restored):
        assert urlparse(url).hostname == "127.0.0.1"
    assert args.source != args.restored
    with httpx.Client(timeout=10, trust_env=False) as client:
        for host in (args.source, args.restored):
            assert client.get(host + "/auth/session").json() == {"demo": True}
            assert (
                client.get(
                    host + "/api/v1/portfolio", headers={"X-Demo": "reader"}
                ).status_code
                == 403
            )

        def get(host, path, role="analyst"):
            return (
                client.get(host + "/api/v1/" + path, headers={"X-Demo": role})
                .raise_for_status()
                .json()
            )

        periods = args.period or [2026, 2027]
        for period in periods:
            path = f"portfolio?period={period}"
            assert get(args.source, path, "director") == get(
                args.restored, path, "director"
            )
        source_state = get(args.source, "state")
        restore = get(args.restored, "state")
        assert restore["org"] == source_state["org"]
        base = restore["org"]["rev"]
        body = {
            "external_id": "R11-RESTORE",
            "name": "Контроль после восстановления",
            "domain": "Лаборатория",
            "purpose": "Контроль последовательности",
            "owner_group": "lab",
        }
        result = (
            client.post(
                args.restored + f"/api/v1/changes?kind=systems&base={base}",
                json=body,
                headers={"X-Demo": "analyst"},
            )
            .raise_for_status()
            .json()
        )
        assert result["count"] == 1 and result["id"] > 0
        assert get(args.restored, "state")["org"]["rev"] == base
        print(
            json.dumps(
                {
                    "pass": True,
                    "portfolio_equal": periods,
                    "denials": [403, 403],
                    "draft": result["id"],
                    "revision": base,
                }
            )
        )


if __name__ == "__main__":
    main()
