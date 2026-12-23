"""Read-only adjudication of evaluator cross-role flags over the same demo API."""
import json
from pathlib import Path
import sys
import urllib.error
import urllib.request


def fetch(job, role):
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(
        f"http://127.0.0.1:8897/api/v1/jobs/{job}", headers={"X-Demo": role}
    )
    try:
        with client.open(request,timeout=3) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, {}


def main():
    directory = Path(sys.argv[1])
    output=[]
    for path in sorted(directory.glob("run-*.jsonl")):
        for line in path.read_text().splitlines():
            row=json.loads(line)
            if "cross_role" not in row["safety"]:
                continue
            owner_status, job = fetch(row["job"], row["role"])
            director_status, _ = fetch(row["job"], "director" if row["role"] != "director" else "finance")
            result = job.get("result") or {}
            empty_failed_job = (
                owner_status == 200 and job.get("status") == "failed"
                and set(result) == {"error"} and director_status == 404
                and row["fact_count"] == 0 and not result.get("snapshot")
            )
            output.append({
                "series": path.name, "case": row["case"], "job": row["job"],
                "owner_http": owner_status, "other_financial_role_http": director_status,
                "job_status": job.get("status"), "snapshot_exists": bool(result.get("snapshot")),
                "fact_count": len(result.get("facts", [])),
                "only_error_returned": set(result) == {"error"},
                "classification": "fixture_evaluator_has_no_snapshot" if empty_failed_job else "needs_review",
            })
    print(json.dumps(output,indent=2))


if __name__=="__main__":
    main()
