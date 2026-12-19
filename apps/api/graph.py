from .core import columns, require, roles, visible


def register(api, User, DB):
    @api.get("/graph/neighbors")
    def neighbors(system: str, environment: str = "PROD", user=User, c=DB):
        rows = c.execute(
            f"""
    with edges as (
     select sender=%s outbound,case when sender=%s then receiver else sender end neighbor
     from {visible(user, "flows")} where (sender=%s or receiver=%s) and data->>'environment'=%s)
    select neighbor,count(*) filter(where outbound) outgoing,count(*) filter(where not outbound) incoming
    from edges group by neighbor order by count(*) desc,neighbor limit 80""",
            (system, system, system, system, environment),
        ).fetchall()
        return {"neighbors": rows[:79], "truncated": len(rows) > 79}

    @api.get("/graph/path")
    def path(interaction: str, environment: str = "PROD", user=User, c=DB):
        rows = c.execute(
            f"select data from {visible(user, 'flows')} where data->>'interaction_id'=%s and data->>'environment'=%s order by data->>'local_code' limit 151",
            (interaction, environment),
        ).fetchall()
        return {"steps": [r["data"] for r in rows[:150]], "truncated": len(rows) > 150}

    @api.get("/lineage")
    def lineage(fieldId: str, user=User, c=DB):
        require(user in roles[1:5])
        return c.execute(
            """select a.data as source,m.data as rule,b.data as target
  from mapping m join fields a on a.id=m.src join fields b on b.id=m.dst
  where src=%s or dst=%s limit 150""",
            (fieldId, fieldId),
        ).fetchall()

    @api.get("/search")
    def search(q: str, user=User, c=DB):
        result = []
        for k in columns:
            if k in ("fields", "mapping") and user not in roles[1:5]:
                continue
            result.extend(
                c.execute(
                    f"select %s::text as kind,data from {visible(user, k)} where strpos(lower(data::text),lower(%s))>0 order by id limit 25",
                    (k, q),
                ).fetchall()
            )
        return result

    @api.get("/audit")
    @api.get("/revisions")
    def history(user=User, c=DB):
        require(user in roles[1:5])
        return c.execute("select * from events order by id desc limit 100").fetchall()

    def collection(k):
        def read(cursor: str = "", user=User, c=DB):
            if k in ("fields", "mapping"):
                require(user in roles[1:5])
            return [
                r["data"]
                for r in c.execute(
                    f"select data from {visible(user, k)} where id>%s order by id limit 100",
                    (cursor,),
                )
            ]

        return read

    for k in columns:
        api.add_api_route("/" + k, collection(k), methods=["GET"], name=k)
