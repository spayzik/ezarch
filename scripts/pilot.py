"""Calculate paired, anonymous pilot measurements locally. No network or database access."""

import argparse
import csv
import json
from decimal import Decimal
from pathlib import Path
from statistics import median

TIMES = ("consumer_seconds", "owner_seconds", "review_seconds")
COUNTS = ("expected_links", "found_links", "false_links", "cards", "current_cards")


def summarize(rows):
    pairs = {}
    for n, row in enumerate(rows, 2):
        task = row["case"].strip()
        stage = row["stage"]
        if not task or stage not in ("before", "after") or stage in pairs.get(task, {}):
            raise ValueError(f"Строка {n}. Нужны уникальные задание и этап")
        times = {k: Decimal(row[k]) for k in TIMES}
        counts = {k: int(row[k]) for k in COUNTS}
        if (
            any(not x.is_finite() or x < 0 for x in times.values())
            or min(counts.values()) < 0
            or counts["found_links"] > counts["expected_links"]
            or counts["current_cards"] > counts["cards"]
        ):
            raise ValueError(f"Строка {n}. Проверьте числа")
        pairs.setdefault(task, {})[stage] = {**times, **counts}
    if not pairs or any(
        len(p) != 2
        or p["before"]["expected_links"] != p["after"]["expected_links"]
        or p["before"]["cards"] != p["after"]["cards"]
        for p in pairs.values()
    ):
        raise ValueError("Нужны парные замеры на одном наборе связей и карточек")
    result = {"paired_cases": len(pairs)}
    for stage in ("before", "after"):
        sample = [p[stage] for p in pairs.values()]
        total = {k: sum(r[k] for r in sample) for k in COUNTS}

        def percent(a, b):
            return round(a * 100 / b, 2) if b else None

        result[stage] = {
            "median_seconds": {k: float(median(r[k] for r in sample)) for k in TIMES},
            "link_coverage_pct": percent(total["found_links"], total["expected_links"]),
            "false_matches_pct": percent(
                total["false_links"], total["found_links"] + total["false_links"]
            ),
            "current_cards_pct": percent(total["current_cards"], total["cards"]),
            "counts": total,
        }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    with args.file.open(encoding="utf-8-sig", newline="") as stream:
        print(json.dumps(summarize(csv.DictReader(stream)), indent=2, allow_nan=False))
