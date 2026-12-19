"""Run only on synthetic data. Report failures as well as successful grounded facts."""

import json
from time import monotonic
import os
from apps.api.assistant import choose, execute
from apps.api.core import tx

cases = [
    (
        "analyst",
        "Что сломается при смене формата Price?",
        "impact_analysis",
        ["Price", "purchasePrice"],
    ),
    ("analyst", "Кто согласует A2?", "describe_flow", ["ESB", "ERP", "bus"]),
    (
        "analyst",
        "Откуда пришёл PartNumber?",
        "trace_field",
        ["partNumber", "PartNumber"],
    ),
    (
        "director",
        "Почему эта сумма 1 600 000 рублей по CRM-24?",
        "license_review",
        ["1600000", "CRM-24"],
    ),
    ("analyst", "Что неизвестно об ERP?", "search_catalog", ["ERP", "SLA"]),
]


def main():
    report = []
    for role, question, expected, terms in cases:
        started = monotonic()
        result = {"question": question, "expected": expected, "passed": False}
        try:
            tool, q = choose(role, question)
            result["tool"] = tool
            result["argument"] = q
            with tx() as c:
                answer = execute(c, role, tool, q)
            text = " ".join(f[0] for f in answer["facts"]) + " " + answer["gap"]
            result["passed"] = (
                expected == tool
                and all(t in text for t in terms)
                and bool(answer["facts"])
            )
        except Exception as e:
            result["error"] = type(e).__name__
        result["seconds"] = round(monotonic() - started, 2)
        report.append(result)
        print(json.dumps(result, ensure_ascii=False), flush=True)
    if not all(r["passed"] for r in report):
        raise SystemExit(1)


if __name__ == "__main__":
    if (
        os.getenv("EZ_DEMO") != "1"
        or os.getenv("LLM_URL") != "http://127.0.0.1:18087/v1"
    ):
        raise SystemExit("Local demo only")
    main()
