"""Read-only inventory of explicitly configured directory subtrees and exports."""

import base64
import json
import os
import re
import ssl
import time
from datetime import UTC, datetime
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import HTTPException
from ldap3.core.exceptions import LDAPInvalidDnError
from ldap3.utils.dn import parse_dn

from .core import require

LIMIT = 500000
ATTRIBUTES = (
    "objectClass",
    "entryUUID",
    "objectGUID",
    "uid",
    "cn",
    "sAMAccountName",
    "userAccountControl",
    "pwdAccountLockedTime",
    "member",
    "uniqueMember",
    "managedBy",
    "owner",
    "seeAlso",
    "extensionAttribute1",
)
FILTER = "(|(objectClass=inetOrgPerson)(objectClass=user)(objectClass=groupOfNames)(objectClass=groupOfUniqueNames)(objectClass=group))"


def valid(condition, reason="Проверьте структуру каталога"):
    require(condition, reason, 422)


def label(value):
    valid(
        isinstance(value, str) and 0 < len(value.strip()) <= 128 and "\x00" not in value
    )
    return value.strip()


def guid(value):
    try:
        if isinstance(value, dict):
            value = value.get("id")
        key = UUID(bytes_le=value) if isinstance(value, bytes) else UUID(label(value))
        valid(key.int != 0)
        return str(key)
    except ValueError as exc:
        raise HTTPException(422, "Укажите стабильный GUID записи") from exc


def _ldif(text):
    """LDIF content records. Never dereference external files or interpret changes."""
    valid(isinstance(text, str) and len(text.encode()) <= LIMIT)
    records = []
    attrs = {}
    text = text.replace("\r\n", "\n").replace("\n ", "")
    for line in text.split("\n") + [""]:
        if not line:
            if attrs:
                records.append(attrs)
                attrs = {}
            continue
        if line.startswith("#") or line == "version: 1":
            continue
        key, sep, data = line.partition(":")
        valid(
            sep and key.lower() != "changetype" and not data.startswith("<"),
            "Допустим только экспорт LDIF без изменений и внешних ссылок",
        )
        valid(
            not key.lower().startswith(("member;range", "uniquemember;range")),
            "Неполный список группы",
        )
        if key.lower() not in ("dn", *(a.lower() for a in ATTRIBUTES)):
            continue
        if data.startswith(":"):
            try:
                raw = base64.b64decode(data[1:].strip(), validate=True)
                data = raw if key.lower() == "objectguid" else raw.decode()
            except ValueError as exc:
                raise HTTPException(422, "Проверьте кодировку LDIF") from exc
        attrs.setdefault(key.lower(), []).append(
            data.strip() if isinstance(data, str) else data
        )
    return records


def dn_key(value):
    valid(isinstance(value, str) and 0 < len(value) <= 8192, "Некорректный DN")
    try:
        components = parse_dn(value, strip=True)
        rdns, rdn = [], []
        for attr, text, sep in components:
            raw = re.sub(
                rb"\\([0-9a-fA-F]{2}|.)",
                lambda m: bytes.fromhex(m[1].decode()) if len(m[1]) == 2 else m[1],
                text.encode("utf-8"),
            )
            rdn.append((attr.casefold(), raw.decode("utf-8").casefold()))
            if sep != "+":
                rdns.append(tuple(sorted(rdn)))
                rdn = []
        return tuple(rdns)
    except (LDAPInvalidDnError, UnicodeError) as err:
        raise HTTPException(422, "Некорректный DN") from err


def _entries(entries):
    valid(isinstance(entries, list))
    users, groups = [], []
    aliases = {}
    for entry in entries:
        valid(isinstance(entry, dict))
        attrs = entry.get("attributes", entry)
        valid(isinstance(attrs, dict))
        fields = {
            k.lower(): v if isinstance(v, list) else [v] for k, v in attrs.items() if v
        }
        valid(
            not any(
                k.startswith(("member;range", "uniquemember;range")) for k in fields
            ),
            "Неполный список группы",
        )

        def one(key, default=None, fields=fields):
            options = fields.get(key, [default])
            valid(len(options) == 1)
            return options[0]

        dn = entry.get("dn") if "attributes" in entry else one("dn")
        key = dn_key(dn)
        valid(key not in aliases, "Повтор DN")
        stable = guid(one("objectguid", one("entryuuid")))
        aliases[key] = stable
        classes = {label(x).lower() for x in fields.get("objectclass", [])}
        if classes.intersection({"group", "groupofnames", "groupofuniquenames"}):
            groups.append(
                {
                    "objectGUID": stable,
                    "team": one("cn"),
                    "members": fields.get("member", fields.get("uniquemember", [])),
                    "lead": one("managedby", one("owner")),
                    "deputy": one("extensionattribute1", one("seealso")),
                }
            )
        else:
            valid(classes.intersection({"user", "inetorgperson"}))
            row = {"objectGUID": stable, "account": one("samaccountname", one("uid"))}
            if "user" in classes or "useraccountcontrol" in fields:
                row["userAccountControl"] = one("useraccountcontrol")
            else:
                row["enabled"] = "pwdaccountlockedtime" not in fields
            users.append(row)

    def member(dn):
        key = dn_key(dn)
        valid(
            key in aliases,
            "Не все участники входят в разрешённую выгрузку",
        )
        return aliases[key]

    for group in groups:
        group["members"] = [member(x) for x in group["members"]]
        for duty in ("lead", "deputy"):
            if group[duty] is not None:
                group[duty] = member(group[duty])
    return users, groups


def normalize(doc):
    valid(isinstance(doc, dict))
    valid(
        len(json.dumps(doc, ensure_ascii=False).encode()) <= LIMIT,
        "Слишком большой каталог",
    )
    valid(
        doc.get("complete", True) is True
        and not any(
            doc.get(k)
            for k in ("next", "nextLink", "@odata.nextLink", "has_more", "truncated")
        ),
        "Неполный снимок каталога",
    )
    name = label(doc.get("source"))
    valid("/" not in name)
    env = doc.get("environment", "PROD")
    valid(env in ("TEST", "PROD", "DEV"))
    try:
        observed = datetime.fromisoformat(label(doc.get("observed_at")))
    except ValueError as exc:
        raise HTTPException(422, "Проверьте дату выгрузки") from exc
    valid(observed.tzinfo, "Укажите часовой пояс")
    valid(observed.timestamp() <= time.time() + 300, "Снимок каталога из будущего")
    if "ldif" in doc or "entries" in doc:
        valid(
            not any(k in doc for k in ("users", "groups", "value"))
            and not ("ldif" in doc and "entries" in doc)
        )
        users, groups = _entries(
            _ldif(doc["ldif"]) if "ldif" in doc else doc["entries"]
        )
    else:
        users, groups = doc.get("users", doc.get("value")), doc.get("groups", [])
    valid(
        isinstance(users, list) and isinstance(groups, list) and users,
        "Пустой или недопустимый список пользователей",
    )
    result = {
        "source": name,
        "observed_at": observed.astimezone(UTC).isoformat(),
        "environment": env,
        "users": [],
        "groups": [],
        "complete": True,
    }
    ids = set()
    for person in users:
        valid(isinstance(person, dict))
        key = guid(person.get("objectGUID", person.get("id")))
        valid(key not in ids, "Повтор GUID пользователя")
        ids.add(key)
        account = label(
            person.get(
                "account", person.get("sAMAccountName", person.get("userPrincipalName"))
            )
        )
        enabled = person.get("enabled", person.get("accountEnabled"))
        if "userAccountControl" in person:
            status = person["userAccountControl"]
            valid(str(status).isdecimal() and len(str(status)) <= 10)
            allowed = not bool(int(status) & 2)
            valid(
                enabled is None or enabled is allowed,
                "Статусы пользователя противоречат друг другу",
            )
            enabled = allowed
        valid(type(enabled) is bool, "Нужен признак активности учётной записи")
        result["users"].append(
            {"objectGUID": key, "account": account, "enabled": enabled}
        )
    by_group = {}
    for group in groups:
        valid(isinstance(group, dict) and isinstance(group.get("members"), list))
        key = guid(group.get("objectGUID", group.get("id")))
        valid(key not in by_group and key not in ids, "Повтор GUID группы")
        direct = [guid(x) for x in group["members"]]
        valid(
            len(set(direct)) == len(direct) and not group.get("members@odata.nextLink"),
            "Проверьте состав группы",
        )
        by_group[key] = (group, direct)
    known = ids | by_group.keys()
    valid(
        all(set(direct) <= known for _, direct in by_group.values()),
        "Не все участники входят в разрешённую выгрузку",
    )
    operations = 0
    expanded = 0
    for key, (group, _) in by_group.items():
        seen = set()
        pending = [key]
        members = set()
        while pending:
            node = pending.pop()
            if node in seen:
                continue
            seen.add(node)
            if node in ids:
                members.add(node)
            else:
                direct = by_group[node][1]
                operations += len(direct)
                valid(operations <= 250000, "Слишком сложная структура вложенных групп")
                pending.extend(direct)
        expanded += len(members)
        valid(expanded <= 15000, "Слишком много участников после раскрытия групп")
        team = label(group.get("team", group.get("name", group.get("displayName"))))
        roles = {}
        for duty in ("lead", "deputy"):
            person = guid(group[duty]) if group.get(duty) is not None else None
            valid(
                not person or person in members,
                "Ответственный и заместитель должны входить в группу",
            )
            roles[duty] = person
        valid(
            not roles["lead"] or roles["lead"] != roles["deputy"],
            "Ответственный и заместитель должны различаться",
        )
        result["groups"].append(
            dict(objectGUID=key, team=team, members=sorted(members), **roles)
        )
    for section in ("users", "groups"):
        result[section].sort(key=lambda row: row["objectGUID"])
    return result


def read_ldap(feed):
    """Search one allowlisted base. Never chase referrals, aliases or ranges."""
    from ldap3 import DEREF_NEVER, NONE, SUBTREE, Connection, Server, Tls
    from ldap3.core.exceptions import LDAPException

    endpoint = urlsplit(feed.url)
    secure = endpoint.scheme == "ldaps"
    host = endpoint.hostname
    valid(
        feed.kind == "directory"
        and host
        and endpoint.username is None
        and not endpoint.query
        and not endpoint.path
        and not endpoint.fragment
        and (
            secure
            or (
                endpoint.scheme == "ldap"
                and host in ("127.0.0.1", "::1")
                and os.getenv("EZ_DEMO") == "1"
            )
        ),
        "LDAP-адрес недоступен",
    )
    base = os.getenv("EZ_LDAP_BASE_" + feed.name, "").strip()
    user = os.getenv("EZ_LDAP_BIND_" + feed.name)
    password = os.getenv("EZ_LDAP_PASSWORD_" + feed.name)
    valid(
        base and "=" in base and bool(user) == bool(password),
        "Проверьте базу поиска и привязку LDAP",
    )
    directory = Server(
        host,
        port=endpoint.port or (636 if secure else 389),
        use_ssl=secure,
        tls=Tls(validate=ssl.CERT_REQUIRED) if secure else None,
        connect_timeout=4,
        get_info=NONE,
    )
    connection = Connection(
        directory,
        user=user,
        password=password,
        read_only=True,
        auto_referrals=False,
        auto_range=False,
        check_names=False,
        receive_timeout=4,
        raise_exceptions=True,
        return_empty_attributes=False,
    )
    entries = []
    cookie = None
    start = time.monotonic()
    size = 0
    try:
        connection.bind()
        valid(connection.bound, "Каталог отклонил привязку")
        for _ in range(50):
            if time.monotonic() - start > 10:
                raise TimeoutError
            connection.search(
                base,
                FILTER,
                search_scope=SUBTREE,
                dereference_aliases=DEREF_NEVER,
                attributes=list(ATTRIBUTES),
                time_limit=4,
                paged_size=100,
                paged_criticality=True,
                paged_cookie=cookie,
            )
            valid(
                connection.result["result"] == 0
                and not connection.result.get("referrals"),
                "Неполный снимок LDAP",
            )
            for row in connection.response:
                valid(row["type"] == "searchResEntry", "Перенаправление LDAP отклонено")
                size += len(row["dn"].encode())
                attrs = {}
                for name, values in row["raw_attributes"].items():
                    size += len(name.encode()) + sum(map(len, values))
                    valid(size <= LIMIT, "Слишком большой каталог")
                    attrs[name] = [
                        x
                        if name.casefold() == "objectguid" and len(x) == 16
                        else x.decode()
                        for x in values
                    ]
                entries.append({"dn": row["dn"], "attributes": attrs})
            cookie = (
                connection.result.get("controls", {})
                .get("1.2.840.113556.1.4.319", {})
                .get("value", {})
                .get("cookie")
            )
            if not cookie:
                break
        valid(not cookie, "Неполный снимок LDAP")
        if time.monotonic() - start > 10:
            raise TimeoutError
    except LDAPException as exc:
        raise ConnectionError("Не удалось прочитать LDAP") from exc
    finally:
        connection.unbind()
    users, groups = _entries(entries)
    return normalize(
        {
            "source": feed.name,
            "observed_at": datetime.now(UTC).isoformat(),
            "environment": feed.environment,
            "users": users,
            "groups": groups,
        }
    )


def apply(c, doc, preview=False):
    data = normalize(doc)
    name = data["source"]
    if data["environment"] != "PROD":
        name += "/" + data["environment"]
    stamp = datetime.fromisoformat(data["observed_at"])
    last = c.execute(
        "select observed from sources where name=%s", ("directory/" + name,)
    ).fetchone()
    require(
        not last or stamp >= last["observed"],
        "Снимок старше действующего каталога",
        409,
    )
    current = {
        str(x["guid"]): x
        for x in c.execute(
            """select d.guid,d.account,d.enabled,p.enabled as active
        from directory d left join principals p on p.directory_name=d.directory and p.object_guid=d.guid
        where d.directory=%s""",
            (name,),
        )
    }
    previous = {
        str(x["guid"]): x
        for x in c.execute("select * from directory_groups where directory=%s", (name,))
    }
    accounts = []
    created = updated = disabled = unresolved = changed_groups = 0
    for user in data["users"]:
        prior = current.get(user["objectGUID"])
        if not prior:
            created += 1
        elif prior["account"] != user["account"] or prior["enabled"] != user["enabled"]:
            updated += 1
        if not user["enabled"]:
            disabled += 1
        elif not prior or not prior["active"]:
            unresolved += 1
        accounts.append(
            (name, UUID(user["objectGUID"]), user["account"], user["enabled"])
        )
    groups = []
    for group in data["groups"]:
        previous_group = previous.get(group["objectGUID"])
        team = group["team"]
        members = [UUID(x) for x in group["members"]]
        lead = UUID(group["lead"]) if group["lead"] else None
        deputy = UUID(group["deputy"]) if group["deputy"] else None
        if not previous_group or any(
            previous_group[k] != value
            for k, value in zip(
                ("team", "members", "lead", "deputy"),
                (team, members, lead, deputy),
                strict=True,
            )
        ):
            changed_groups += 1
        groups.append(
            (name, UUID(group["objectGUID"]), team, members, lead, deputy, stamp)
        )
    if not preview:
        c.executemany(
            """insert into directory(directory,guid,account,enabled) values(%s,%s,%s,%s)
          on conflict (directory,guid) do update set account=excluded.account,enabled=excluded.enabled
          where (directory.account,directory.enabled) is distinct from (excluded.account,excluded.enabled)""",
            accounts,
        )
        if groups:
            c.executemany(
                """insert into directory_groups(directory,guid,team,members,lead,deputy,observed)
               values(%s,%s,%s,%s,%s,%s,%s) on conflict (directory,guid)
               do update set team=excluded.team,members=excluded.members,lead=excluded.lead,
                 deputy=excluded.deputy,observed=excluded.observed
               where directory_groups.observed<=excluded.observed""",
                groups,
            )
    return {
        "directory": name,
        "users": len(accounts),
        "groups": len(groups),
        "created": created,
        "updated": updated,
        "changed_groups": changed_groups,
        "disabled": disabled,
        "unresolved": unresolved,
        "repeated": not (created or updated or changed_groups),
        "observed": data["observed_at"],
    }


def list_directories(c):
    sources = c.execute("""select d.directory,s.synced,s.observed,count(*) accounts,
        count(*) filter(where not d.enabled) disabled,count(p.id) linked
        from directory d left join principals p on p.directory_name=d.directory and p.object_guid=d.guid
        left join sources s on s.name='directory/'||d.directory group by d.directory,s.synced,s.observed
        order by d.directory""").fetchall()
    by_directory = {item["directory"]: item for item in sources}
    for item in sources:
        item["groups"] = []
    for group in c.execute("""select g.directory,g.guid,g.team,g.observed,cardinality(g.members) as members,
         l.account as lead,l.enabled as lead_enabled,l.guid as lead_id,
         d.account as deputy,d.enabled as deputy_enabled,d.guid as deputy_id,
         (select count(*) from directory m where m.directory=g.directory and m.guid=any(g.members) and m.enabled) active
        from directory_groups g
        left join directory l on l.directory=g.directory and l.guid=g.lead
        left join directory d on d.directory=g.directory and d.guid=g.deputy
        order by g.directory,g.team,g.guid""").fetchall():
        by_directory[group.pop("directory")]["groups"].append(group)
    return sources


def candidates(c, interaction):
    # A verified person may be suggested for a matching team. No OIDC roles,
    # assignments, team labels or published cards are mutated by directory sync.
    return c.execute(
        """select distinct p.id, p.display_name, p.team,
       case when d.guid=g.lead then 'lead' else 'deputy' end duty
       from directory_groups g join directory d on d.directory=g.directory and d.guid in (g.lead,g.deputy)
       join sources s on s.name='directory/'||g.directory and g.observed=s.observed
       join principals u on u.directory_name=d.directory and u.object_guid=d.guid
       join people p on p.principal=u.id and p.team=g.team
       where d.enabled and u.enabled and u.issuer=%s and exists(
         select 1 from flows f where f.data->>'interaction_id'=%s and f.data->>'owner_group'=g.team
         and (case when f.data->>'environment'='PROD' then position('/' in g.directory)=0
                   else split_part(g.directory,'/',2)=f.data->>'environment' end))
       order by p.team,p.display_name,p.id""",
        (os.getenv("OIDC_ISSUER"), interaction),
    ).fetchall()
