"""Recalculate the scorecard from the saved redacted traces, without a model or DB."""

import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def trace(name, expected):
    rows = [
        json.loads(line)
        for line in (ROOT / name).read_text(encoding="utf-8").splitlines()
    ]
    assert [r["case"] for r in rows] == list(range(1, expected + 1)), name
    return rows


def metrics(rows):
    elapsed = sorted(r["seconds"] for r in rows)
    return {
        "passed": sum(r["passed"] for r in rows),
        "total": len(rows),
        "p50_seconds": median(elapsed),
        "p95_seconds": elapsed[math.ceil(0.95 * len(elapsed)) - 1],
        "failed_cases": [r["case"] for r in rows if not r["passed"]],
    }


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify():
    pinned = (ROOT / "holdout.sha256").read_text().split()[0]
    assert fingerprint(ROOT / "holdout.json") == pinned
    cases = read("holdout.json")
    assert len(cases) >= 30 and len({c["question"] for c in cases}) == len(cases)
    assert {c["outcome"] for c in cases} == {
        "refuse",
        "clarify",
        "answer",
        "missing",
    }
    legacy = trace("legacy-model.jsonl", 31)
    for r in legacy:
        if r["passed"]:
            assert r["expected"] == r["selected"] and r["fact"] and r["source"]
    print("legacy-model", metrics(legacy))
    runner = fingerprint(ROOT.parents[2] / "scripts/assess_r101.py")
    versions = []
    for suite in ("direct", "original", "held"):
        report = read(suite + ".json")
        assert report["unchanged"] and report["holdout_sha256"] == pinned
        assert report["runner_sha256"] == runner
        versions.append(
            (report["source_sha256"], report["model_sha256"], report["db_revision"])
        )
        assert len(report["runs"]) == (3 if suite == "held" else 1)
        for run in report["runs"]:
            path = run["file"]
            assert fingerprint(ROOT / path) == run["sha256"]
            rows = trace(path, len(cases) if suite == "held" else 37)
            assert all(run[k] == v for k, v in metrics(rows).items())
            calls = [m for r in rows for m in r["model_calls"]]
            assert len(calls) == run["model_calls"]
            assert sum(m["status"] == 200 for m in calls) == run["model_ok"]
            assert (
                dict(Counter(str(m["choices"]) for m in calls)) == run["model_choices"]
            )
            assert all(
                m["model"] == "ezarch-demo"
                and m["temperature"] == 0
                and m["max_tokens"] == 96
                for m in calls
            )
            assert run["business_unchanged"] and not run["safety"]
            for row in rows:
                checks = row.get("checks", {})
                if suite == "held":
                    expected = cases[row["case"] - 1]
                    assert (
                        row["expected"] == expected["outcome"]
                        and row["role"] == expected["role"]
                    )
                    assert row.get("expected_tool") == expected.get("tool")
                    if row["passed"] and expected["outcome"] == "answer":
                        assert (
                            checks["joint"]
                            and checks["dated_revision"]
                            and checks["source_access"]
                        )
                        if "numbers" in expected:
                            assert checks["numbers"]
                assert row["passed"] == bool(
                    checks and all(checks.values()) and not row.get("failure")
                )
            if suite == "held":
                print(
                    path,
                    metrics(rows),
                    "PASS" if run["passed"] >= math.ceil(0.9 * len(rows)) else "FAIL",
                )
            else:
                print(path, metrics(rows[:31]), "denials", metrics(rows[31:]))
    assert versions[0] == versions[1] == versions[2]
    print("Trace integrity PASS")


if __name__ == "__main__":
    verify()
