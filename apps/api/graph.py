from .core import columns, field_roles, require, roles, visible


def register(api, User, DB):
    @api.get("/graph/path")
    def path(interaction: str, environment: str = "PROD", user=User, c=DB):
        rows = c.execute(
            f"select data from {visible(user, 'flows')} where data->>'interaction_id'=%s and data->>'environment'=%s order by data->>'local_code' limit 151",
            (interaction, environment),
        ).fetchall()
        return {"steps": [r["data"] for r in rows[:150]], "truncated": len(rows) > 150}

    @api.get("/search")
    def search(q: str, user=User, c=DB):
        result = c.execute(
            f"""select distinct 'systems' as kind,s.data from {visible(user, "systems")} s
            join aliases a on s.id=a.system_id where strpos(lower(a.alias),lower(%s))>0 limit 25""",
            (q,),
        ).fetchall()
        for k in columns:
            if k in ("fields", "mapping") and user not in field_roles:
                continue
            result.extend(
                c.execute(
                    f"select %s::text as kind,data from {visible(user, k)} where strpos(lower(data::text),lower(%s))>0 order by id limit 25",
                    (k, q),
                ).fetchall()
            )
        return list({(r["kind"], r["data"]["external_id"]): r for r in result}.values())

    @api.get("/audit")
    def history(user=User, c=DB):
        require(user in roles[1:5])
        return c.execute("select * from events order by id desc limit 100").fetchall()

    def collection(k):
        def read(cursor: str = "", user=User, c=DB):
            if k in ("fields", "mapping"):
                require(user in field_roles)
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
