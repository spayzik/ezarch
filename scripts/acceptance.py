"""Read-only acceptance check against the untouched local North demo."""

import argparse
import itertools
import json
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener


def verify(port):
    http = build_opener(ProxyHandler({}))

    def get(path, role="analyst"):
        req = Request(f"http://127.0.0.1:{port}/" + path, headers={"X-Demo": role})
        with http.open(req, timeout=15) as result:
            return json.load(result)

    if get("auth/session") != {"demo": True}:
        raise RuntimeError("Нужен профиль demo")
    checks = json.loads(
        (Path(__file__).resolve().parents[1] / "fixtures/checks.json").read_text()
    )
    state = get("api/v1/state")
    path = get("api/v1/graph/path?interaction=INT-142&environment=PROD")["steps"]
    if not path or any(
        a["receiver"] != b["sender"] for a, b in itertools.pairwise(path)
    ):
        raise RuntimeError("Маршрут INT-142 разорван")
    flow = next(f["external_id"] for f in path if f["local_code"] == "A4")
    pending = [
        x["evidence"] for x in get("api/v1/review")["rows"] if x["status"] == "pending"
    ]
    fields = {x["path"] for x in state["fields"] if x["flow_id"] == flow}
    observed = fields | {
        x["new"]["name"] for x in pending if x.get("flow") == flow and "new" in x
    }
    costs = get("api/v1/portfolio", "director")
    estimate = costs["estimate"]
    actual = {
        "after_publication": {
            "systems": len(state["systems"]),
            "interactions": len({f["interaction_id"] for f in state["flows"]}),
            "flows": len(state["flows"]),
            "fields": len(state["fields"]),
            "mappings": len(state["mapping"]),
            "route": [path[0]["sender"]] + [f["receiver"] for f in path],
        },
        "discovery": {
            "pending": len(pending),
            "published_A4_fields": len(fields),
            "observed_A4_fields": len(observed),
        },
        "portfolio": {
            "total_plan_rub": float(costs["total"]),
            "inactive_seats": estimate["inactive"],
            "removable_upper_limit": estimate["seats"],
            "potential_rub": float(estimate["potential"]),
            "confirmed_rub": float(estimate["confirmed"]),
        },
    }
    for section, values in actual.items():
        if values != checks[section]:
            raise RuntimeError(f"FAIL {section}: {values}")
        print("PASS", section, values)
    adjusted = get("api/v1/portfolio?minimum=500", "director")
    if float(adjusted["estimate"]["potential"]) != 0 or observed - fields != {
        "validUntil"
    }:
        raise RuntimeError("Отклонение от контрольных условий")
    print("PASS minimum=500, validUntil")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default=8766, type=int)
    verify(parser.parse_args().port)
