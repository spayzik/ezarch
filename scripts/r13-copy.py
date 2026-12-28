"""Lint owner-provided language requirements in UI, API messages and fixtures."""
from pathlib import Path
import re
import sys
import json

TERMS = (
    "техническая проверка", "проверка готовности контура", "покрытие годовой базы",
    "сохранить свидетельство", "подтвержденное свидетельство", "ревизия",
    "детерминированный инструмент", "снимок ai", "маршрутизация модели",
    "управляемый контур", "источник истины", "артефакт проверки",
    "запустить верификацию", "сформировать доказательство",
    "обогащение сущности", "контекстный периметр", "валидация согласованности",
    "операционная готовность", "интеллектуальный помощник нового поколения",
    "раскройте потенциал", "трансформируйте вашу it-архитектуру",
    "ошибка валидации", "верифицировать владельца", "проверить периметр влияния",
)
# The upstream Kubernetes resource revision identifies a different snapshot.
EXCEPTIONS = {("apps/api/feed_transport.py","ревизия"):"Изменилась ревизия Kubernetes"}


def audit():
    bad=[]
    inventory={}
    for root in ("apps/web","apps/api","fixtures"):
        for path in sorted(Path(root).rglob("*")):
            if "dist" in path.parts or path.suffix not in {".ts",".tsx",".py",".csv",".json",".html"}:
                continue
            if ".test." in path.name or path.name.startswith("test_"):
                continue
            lines=[(i,line) for i,line in enumerate(path.read_text(encoding="utf-8").splitlines(),1)
                   if re.search("[А-Яа-яЁё]",line) and not line.lstrip().startswith(("#","//"))]
            inventory[str(path)]=len(lines)
            for i,line in lines:
                for term in TERMS:
                    if term not in line.casefold().replace("ё","е"):
                        continue
                    if EXCEPTIONS.get((str(path),term),"\0") not in line:
                        bad.append((str(path),i,term))
    return {"files":inventory,"violations":bad}


if __name__=="__main__":
    report=audit()
    if len(sys.argv)>1:
        Path(sys.argv[1]).write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(len(report["files"]),"files",sum(report["files"].values()),"lines with Cyrillic text")
    for item in report["violations"]:
        print(*item)
    raise SystemExit(bool(report["violations"]))
