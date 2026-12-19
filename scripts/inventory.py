"""Inventory of pinned application dependencies, not of base OS packages."""

import json
from pathlib import Path
from importlib.metadata import metadata
from urllib.parse import quote

records = []


def add(kind, name, version, license):
    records.append(
        {
            "type": "library",
            "name": name,
            "version": version,
            "purl": f"pkg:{kind}/{quote(name, safe='/')}@{version}",
            "properties": [{"name": "declared-license", "value": license or "UNKNOWN"}],
        }
    )


for lock in ["package-lock.json", "packages/contracts/package-lock.json"]:
    for path, item in json.loads(Path(lock).read_text())["packages"].items():
        if path:
            add(
                "npm",
                path.split("node_modules/")[-1],
                item["version"],
                item.get("license"),
            )
for line in Path("requirements.txt").read_text().splitlines():
    if "==" not in line or line.startswith("#"):
        continue
    name, version = line.split("==")
    info = metadata(name)
    license = info.get("License-Expression") or info.get("License") or ""
    add("pypi", name, version, license.splitlines()[0][:90] if license else "")
records = list({r["purl"]: r for r in records}.values())
Path("docs/sbom.json").write_text(
    json.dumps(
        {
            "bomFormat": "CycloneDX",
            "specVersion": "1.5",
            "version": 1,
            "components": records,
        },
        indent=2,
    )
    + "\n"
)
Path("THIRD_PARTY_NOTICES.md").write_text(
    "# Компоненты из lock-файлов\n\nЗаявленные лицензии по метаданным пакетов. Тексты и уведомления см. в дистрибутивах соответствующих версий. Системные пакеты образов не включены.\n\n"
    + "".join(
        "- " + r["purl"] + " — " + r["properties"][0]["value"] + "\n" for r in records
    )
)
