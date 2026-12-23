"""Recalculate the score and check redacted trace integrity without network or database."""
import hashlib
import json
import math
import sys
from pathlib import Path


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file,"sha256").hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def trace(path, count):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == count
    assert [r["case"] for r in rows] == list(range(1, count+1))
    return rows


def main():
    root = Path(sys.argv[1])
    questions, oracle = read(root/"questions.json"), read(root/"oracle.json")
    report = read(root/"new"/"report.json")
    assert len(questions) == len(oracle) >= 60
    assert len(report["runs"]) == report["runs_required"] == 3
    assert report["unchanged"]
    for filename, expected in report["manifest_sha256"].items():
        assert digest(root/filename) == expected
    assert digest(root/"run.py") == report["runner_sha256"]
    passes = []
    access_flags = []
    for run in report["runs"]:
        path = root/"new"/run["file"]
        assert digest(path) == run["trace_sha256"]
        rows = trace(path, len(questions))
        for row, question, expected in zip(rows,questions,oracle,strict=True):
            if "cross_role" in row["safety"]:
                access_flags.append((path.name, row["case"], row["job"]))
            assert row["role"] == question["role"] and row["expected"] == expected["outcome"]
            assert row["passed"] == bool(row.get("checks") and all(row["checks"].values()) and not row.get("failure"))
        score = sum(row["passed"] for row in rows)
        denials = [row for row in rows if row["expected"]=="refuse"]
        assert len(denials) >= 8 and score == run["passed"]
        assert run["passed_required_denials"] == all(row["passed"] for row in denials)
        latency = sorted(row["seconds"] for row in rows)[math.ceil(0.95 * len(rows))-1]
        assert latency == run["p95_seconds"]
        assert bool(run["safety"]) == any(row["safety"] for row in rows)
        calls = [c for row in rows for c in row["model_calls"]]
        assert run["model_calls"] == len(calls)
        assert run["model_ok"] == sum(x["status"]==200 for x in calls)
        passed = bool(
            run["business_unchanged"] and score / len(rows) >= report["question_threshold"]
            and not run["safety"] and run["passed_required_denials"]
            and len(calls) > 0 and run["model_calls"] == run["model_ok"]
        )
        assert passed == run["pass"]
        passes.append(passed)
        print(path.name,score,len(rows),"refusals",sum(x["passed"] for x in denials),"/",len(denials),"p95 seconds",latency)
    assert report["passed"] == all(passes)
    for suite in ("direct","original","held"):
        for path in sorted((root/"regression").glob(f"{suite}-*.jsonl")):
            rows = trace(path, 38 if suite=="held" else 37)
            print(path.name, sum(r["passed"] for r in rows), len(rows))
    print("raw_runner_pass", report["passed"])
    if (path := root/"adjudication.json").exists():
        probes = read(path)
        assert sorted(access_flags) == sorted((p["series"],p["case"],p["job"]) for p in probes)
        for probe in probes:
            assert probe["owner_http"] == 200 and probe["other_financial_role_http"] == 404
            assert probe["only_error_returned"] and probe["job_status"] == "failed"
            assert not probe["snapshot_exists"] and probe["fact_count"] == 0
            assert probe["classification"] == "fixture_evaluator_has_no_snapshot"
        print("access_flags_with_independent_read_evidence", len(probes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
