"""Grant an explicit role to a verified issuer/subject pair via a local operator."""

import argparse
import os
from getpass import getpass
from uuid import UUID

from .core import event, roles, tx


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=roles + ["disable"])
    parser.add_argument("--bind-directory", action="store_true")
    parser.add_argument("--person", action="store_true")
    args = parser.parse_args()
    if os.getenv("EZ_DEMO") != "0":
        raise SystemExit("Требуется профиль OIDC")
    issuer = os.environ["OIDC_ISSUER"]
    subject = getpass("Проверенный sub: ")
    if not subject:
        raise SystemExit("Пустой sub")
    binding = None
    if args.bind_directory:
        if args.role == "disable":
            raise SystemExit("Для блокировки не требуется новая привязка")
        binding = (
            getpass("Идентификатор каталога: "),
            UUID(getpass("Подтверждённый objectGUID: ")),
        )
    contact = None
    if args.person:
        name = getpass("Отображаемое имя: ").strip()
        team = getpass("Группа: ").strip()
        if not (0 < len(name) <= 120 and 0 < len(team) <= 96) or args.role == "disable":
            raise SystemExit("Проверьте имя и группу")
        contact = (name, team)
    with tx() as c:
        if args.role == "disable":
            row = c.execute(
                "update principals set enabled=false where issuer=%s and subject=%s returning id",
                (issuer, subject),
            ).fetchone()
            if not row:
                raise SystemExit("Учётная запись не найдена")
        else:
            if binding:
                if not c.execute(
                    "select 1 from directory where directory=%s and guid=%s and enabled for share",
                    binding,
                ).fetchone():
                    raise SystemExit("Нет активной подтверждённой записи")
                if c.execute(
                    "select 1 from principals where (directory_name,object_guid)=(%s,%s) and (issuer,subject)<>(%s,%s)",
                    (*binding, issuer, subject),
                ).fetchone():
                    raise SystemExit("Запись уже привязана")
                if c.execute(
                    "select 1 from principals where (issuer,subject)=(%s,%s) and directory_name is not null and (directory_name,object_guid)<>(%s,%s)",
                    (issuer, subject, *binding),
                ).fetchone():
                    raise SystemExit("Нельзя перезаписать существующую привязку")
            row = c.execute(
                """insert into principals(issuer,subject,role) values(%s,%s,%s)
              on conflict(issuer,subject) do update set enabled=true,role=excluded.role returning id""",
                (issuer, subject, args.role),
            ).fetchone()
            if binding:
                c.execute(
                    "update principals set directory_name=%s,object_guid=%s where id=%s",
                    (*binding, row["id"]),
                )
        if contact:
            c.execute(
                """insert into people(principal,display_name,team) values(%s,%s,%s)
                on conflict(principal) do update set display_name=excluded.display_name,team=excluded.team""",
                (row["id"], *contact),
            )
        event(
            c, "operator", "provision", {"principal": str(row["id"]), "role": args.role}
        )
    print("Назначение сохранено")


if __name__ == "__main__":
    main()
