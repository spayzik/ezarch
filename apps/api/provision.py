"""Grant an explicit role to a verified issuer/subject pair via a local operator."""

import argparse
import os
from getpass import getpass

from .core import event, roles, tx


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=roles + ["disable"])
    args = parser.parse_args()
    if os.getenv("EZ_DEMO") != "0":
        raise SystemExit("Требуется профиль OIDC")
    issuer = os.environ["OIDC_ISSUER"]
    subject = getpass("Проверенный sub: ")
    if not subject:
        raise SystemExit("Пустой sub")
    with tx() as c:
        if args.role == "disable":
            row = c.execute(
                "update principals set enabled=false where issuer=%s and subject=%s returning id",
                (issuer, subject),
            ).fetchone()
            if not row:
                raise SystemExit("Учётная запись не найдена")
        else:
            row = c.execute(
                """insert into principals(issuer,subject,role) values(%s,%s,%s)
              on conflict(issuer,subject) do update set enabled=true,role=excluded.role returning id""",
                (issuer, subject, args.role),
            ).fetchone()
        event(
            c, "operator", "provision", {"principal": str(row["id"]), "role": args.role}
        )
    print("Назначение сохранено")


if __name__ == "__main__":
    main()
