"""Review queues derived from published architecture and open decisions."""

from typing import Literal
from urllib.parse import quote, urlencode

from fastapi import Query

from .core import require

Metric = Literal["owners", "contracts", "origins", "overdue", "decisions"]
ACTIVE = "s.data->>'lifecycle' is distinct from 'archived'"
QUEUES = {
    "owners": f"""select s.id key,s.data->>'name' label,null::text context
        from systems s where {ACTIVE}
        and nullif(btrim(s.data->>'owner_group'),'') is null""",
    "contracts": """select f.id key,f.data->>'local_code' label,
        f.data->>'interaction_id' context from flows f
        where not exists(select 1 from fields p where p.flow=f.id)""",
    "origins": f"""select p.id key,p.data->>'path' label,p.flow context from fields p
        where not exists(select 1 from systems s
        where s.id=p.data->>'master_id' and {ACTIVE})""",
    "overdue": f"""select s.id key,s.data->>'name' label,null::text context
        from due_reviews d join systems s on d.target=s.id
        where d.kind='system' and d.overdue and {ACTIVE}""",
    "decisions": """select p.id::text key,coalesce(p.evidence->>'title','Свидетельство') label,
        p.environment context from proposals p where p.status in ('pending','sent')""",
}
BASE = {
    "owners": f"select count(*) from systems s where {ACTIVE}",
    "contracts": "select count(*) from flows",
    "origins": "select count(*) from fields",
    "overdue": f"""select count(*) from schedules n join systems s on n.target=s.id
        where n.kind='system' and n.enabled and {ACTIVE}""",
    "decisions": None,
}


def target(metric, row):
    key = quote(row["key"], safe="")
    if metric in {"owners", "overdue"}:
        return "/systems/" + key
    if metric == "origins":
        return "/data/" + key
    if metric == "decisions":
        return "/review?proposal=" + key
    return (
        "/integrations/"
        + quote(row["context"] or "", safe="")
        + "?"
        + urlencode({"flow": row["key"]})
    )


def register(api, User, DB):
    @api.get("/quality")
    def quality(
        metric: Metric = "owners",
        after: str = Query(default="", max_length=230),
        user=User,
        c=DB,
    ):
        require(user in ("analyst", "architect"))
        org = c.execute("select rev from org for share").fetchone()
        require(org, "Организация не настроена", 409)
        # Keep each numerator and its denominator in the same SQL snapshot.
        counts = c.execute(
            " union all ".join(
                f"select '{code}' metric,(select count(*) from ({query}) q) issues,"
                + (f"({BASE[code]})" if BASE[code] else "null::bigint")
                + " total"
                for code, query in QUEUES.items()
            )
        ).fetchall()
        entries = c.execute(
            "select * from ("
            + QUEUES[metric]
            + ") q where key>%s order by key limit 26",
            (after,),
        ).fetchall()
        metadata = {}
        ids = [row["key"] for row in entries[:25]]
        if metric == "contracts":
            metadata = {
                r["id"]: r
                for r in c.execute(
                    """select id,data->>'owner_group' owner,data->>'interaction_name' name,
                    data->>'sender' sender,data->>'receiver' receiver from flows where id=any(%s)""",
                    (ids,),
                )
            }
        elif metric == "origins":
            metadata = {
                r["id"]: r
                for r in c.execute(
                    """select p.id,f.data->>'owner_group' owner from fields p join flows f on f.id=p.flow where p.id=any(%s)""",
                    (ids,),
                )
            }
        elif metric == "overdue":
            metadata = {
                r["id"]: r
                for r in c.execute(
                    "select id,data->>'owner_group' owner from systems where id=any(%s)",
                    (ids,),
                )
            }
        return {
            "revision": org["rev"],
            "metrics": counts,
            "metadata": metadata,
            "rows": [{**row, "href": target(metric, row)} for row in entries[:25]],
            "next_after": entries[24]["key"] if len(entries) > 25 else None,
        }
