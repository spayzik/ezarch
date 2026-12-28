"""Director's operational overview, scoped before counting or ranking."""

from .core import require
from .initiatives import allowed_domains, finance_read


def register(api, User, DB):
    @api.get("/landscape")
    def landscape(domain: str = "", department: str = "", user=User, c=DB):
        require(user == "director")
        finance_read(c, user)
        domains = allowed_domains(c, user)
        systems = c.execute(
            """select id,data->>'name' name,data->>'domain' domain,
            data->>'department' department,data->>'criticality' criticality,
            nullif(trim(data->>'owner_group'),'') owner,
            data->>'technology_status' technology_status, data->>'support_until' support_until,
            coalesce(nullif(data->>'support_until','')<=to_char(current_date+90,'YYYY-MM-DD'),false) support_due,
            coalesce(nullif(data->>'support_until','')<to_char(current_date,'YYYY-MM-DD'),false) support_ended,
            not exists(select 1 from attestations a where a.system_id=systems.id) unverified,
            exists(select 1 from due_reviews d where d.kind='system' and d.target=systems.id and d.overdue) overdue
            from systems where data->>'lifecycle' is distinct from 'archived'
            and (%s::text[] is null or data->>'domain'=any(%s))
            and (%s='' or data->>'domain'=%s) order by data->>'name',id""",
            (domains, domains, domain, domain),
        ).fetchall()
        departments = sorted({s["department"] for s in systems if s["department"]})
        if department:
            systems = [s for s in systems if s["department"] == department]
        ids = [s["id"] for s in systems]
        flows = c.execute(
            """select f.id,f.sender,f.receiver,f.data->>'local_code' code,
            f.data->>'interaction_id' interaction,f.data->>'environment' environment,
            f.data->>'label' label,not exists(select 1 from fields p where p.flow=f.id) incomplete
            from flows f where f.sender=any(%s) and f.receiver=any(%s)
            order by f.id""",
            (ids, ids),
        ).fetchall()
        # Operational comments, event evidence and employee IDs remain private.
        incidents = c.execute(
            """with latest as (
              select distinct on (i.instance) x.system,i.occurred,e.up,x.ttl
              from incident i join incident_evidence e on e.event_id=i.id
              join instances x on x.id=i.instance and x.environment=i.environment
              where i.environment='PROD' and x.system=any(%s) and e.up is not null
              order by i.instance,i.occurred desc,i.id desc
            ) select system, max(occurred) observed from latest
            where up=0 and occurred+make_interval(secs=>ttl)>=now() group by system order by system""",
            (ids,),
        ).fetchall()
        return {
            "systems": systems,
            "flows": flows,
            "departments": departments,
            "outages": incidents,
            "observed": c.execute("select now() at_time").fetchone()["at_time"],
        }
