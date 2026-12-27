"""Generate a Compose override with read-only, prebuilt source files."""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["demo", "enterprise"])
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    root = args.bundle.resolve()
    mounts = {
        "migrations": "/src/migrations",
        "api": "/src/apps/api",
        "dist": "/src/apps/web/dist",
    }
    for path in mounts:
        if not (root / path).is_dir():
            parser.error(f"Missing directory {path}")
    if (root / "fixtures").is_dir():
        mounts["fixtures"] = "/src/fixtures"
    volumes = [
        {
            "type": "bind",
            "source": str(root / path),
            "target": target,
            "read_only": True,
        }
        for path, target in mounts.items()
    ]
    services = ["migrate", "api", "worker"] + (["seed"] if args.mode == "demo" else [])
    print(
        json.dumps(
            {"services": {name: {"volumes": volumes} for name in services}}, indent=2
        )
    )


if __name__ == "__main__":
    main()
