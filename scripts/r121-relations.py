"""Audit R12 relation denominators. Evidence is derived before reading the oracle."""

import json
import runpy
from collections import Counter, defaultdict
from pathlib import Path


def infer(systems, sources):
    known = {row["external_id"] for row in systems}
    by_relation = defaultdict(set)
    unresolved = []
    for name in ("routes", "routes-stale"):
        source = sources[name]
        for row in source["routes"]:
            if row["sender"] not in known or row["receiver"] not in known:
                unresolved.append(row["flow"])
                continue
            key = source["environment"], row["sender"], row["receiver"]
            by_relation[key].add(name)
    for result in sources["prometheus"]["data"]["result"]:
        row = result["metric"]
        key = row["environment"], row["sender"], row["receiver"]
        if {key[1], key[2]} <= known and int(result["value"][1]) > 0:
            by_relation[key].add("prometheus")
    # Interface declarations do not establish use. This fixture has no
    # environment on an individual OpenAPI operation. Its upload was PROD.
    for path in sources["openapi"]["paths"].values():
        for op in path.values():
            key = "PROD", op["x-sender"], op["x-receiver"]
            if {key[1], key[2]} <= known:
                by_relation[key].add("specification")
    return by_relation, unresolved


def assess(seed):
    module = runpy.run_path(str(Path(__file__).with_name("r11-landscape.py")))
    generate = module["generate"]
    generate.__globals__["SEED"] = seed
    inputs, _, sources, truth = generate()
    evidence, unresolved = infer(inputs["systems"], sources)
    expected = defaultdict(list)
    for flow in truth["flows"]:
        key = flow["environment"], flow["sender"], flow["receiver"]
        expected[key].append(flow["external_id"])
    supported = {
        key for key, names in evidence.items() if names & {"routes", "prometheus"}
    }
    categories = Counter()
    unknown_ids = set(unresolved)
    for key, ids in expected.items():
        if key in supported:
            categories["eligible"] += 1
        elif "specification" in evidence[key]:
            categories["declared_only"] += 1
        elif "routes-stale" in evidence[key]:
            categories["stale_only"] += 1
        elif unknown_ids.intersection(ids):
            categories["unknown_endpoint"] += 1
        else:
            categories["no_cross_source_evidence"] += 1
    assert sum(categories.values()) == len(expected)
    tp = len(supported & expected.keys())
    assert tp > 0
    return {
        "seed": seed,
        "distinct_relations": len(expected),
        "flows": len(truth["flows"]),
        "classes": categories,
        "all": {
            "tp": tp,
            "fp": len(supported - expected.keys()),
            "fn": len(expected.keys() - supported),
            "precision": tp / len(supported),
            "recall": tp / len(expected),
        },
        "unresolved_input_records": len(unresolved),
        "source_counts": Counter(name for names in evidence.values() for name in names),
    }


if __name__ == "__main__":
    print(json.dumps([assess(seed) for seed in (811034, 1212026)], indent=2))
