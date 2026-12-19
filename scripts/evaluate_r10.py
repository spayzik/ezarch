"""Live tool routing on synthetic questions only. No raw model responses in output."""

import json
import os
from time import perf_counter

from test_ai_matrix import CASES

from apps.api.assistant import choose, execute
from apps.api.core import tx


def main():
    if (
        os.getenv("EZ_DEMO") != "1"
        or os.getenv("LLM_URL") != "http://127.0.0.1:18087/v1"
    ):
        raise SystemExit("Local demo only")
    for number, (question, role, tool, key, expected, link) in enumerate(CASES, 1):
        start = perf_counter()
        row = {"case": number, "expected": tool, "gap": not link, "passed": False}
        try:
            selected, arg = choose(role, f"{question} Контекст · {key}")
            row["selected"] = selected
            with tx() as c:
                answer = execute(c, role, selected, arg)
            facts = answer["facts"]
            row["fact"] = any(expected in f for f, _ in facts) if link else not facts
            row["source"] = (
                any(url.startswith(link) for _, url in facts) if link else not facts
            )
            row["passed"] = (
                selected == tool
                and row["fact"]
                and row["source"]
                and (
                    not link
                    or any(expected in f and url.startswith(link) for f, url in facts)
                )
            )
        except Exception as exc:
            row["error"] = type(exc).__name__
        row["seconds"] = round(perf_counter() - start, 3)
        print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
