from typing import Literal

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field

from . import impact_options
from .core import draft, field_roles, require, roles, visible
from .identity import lock_current_role
from .impact_graph import walk


class FieldChange(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    field: str = Field(min_length=1, max_length=256)
    target_type: str = Field(min_length=1, max_length=128)
    revision: int = Field(ge=1)
    offset: int = Field(0, ge=0)
    depth: int = Field(8, ge=1, le=32)


class FieldProposal(FieldChange):
    version: str = Field(min_length=1, max_length=96)


def register(api, User, DB):
    impact_options.register(api, User, DB)

    @api.post("/impact/field/propose")
    def propose(data: FieldProposal, user=User, c=DB):
        require(user == "analyst")
        lock_current_role(c, user)
        impact_options.require_version(c, data.revision, True)
        row = c.execute("select data from fields where id=%s", (data.field,)).fetchone()
        require(row, "Поле недоступно", 404)
        item = row["data"]
        require(
            data.target_type != item["type"]
            and data.version != item["contract_version"],
            "Укажите новый тип и версию контракта",
            422,
        )
        item.update(type=data.target_type, contract_version=data.version)
        return draft(c, user, [["fields", item]], data.revision)

    @api.post("/impact/field")
    def preview(data: FieldChange, user=User, c=DB):
        require(user in field_roles)
        org = c.execute("select rev from org for share").fetchone()
        require(
            org and data.revision == org["rev"],
            "Данные изменились. Проверьте их ещё раз",
            409,
        )
        source = c.execute(
            f"""select p.data,f.data->>'environment' environment from {visible(user, "fields")} p
            join {visible(user, "flows")} f on f.id=p.flow where p.id=%s""",
            (data.field,),
        ).fetchone()
        require(source, "Поле недоступно", 404)
        require(
            data.target_type != source["data"]["type"], "Выберите другой тип поля", 422
        )
        report = walk(
            c,
            data.field,
            data.revision,
            "downstream",
            user,
            data.offset,
            source["environment"],
            data.depth,
        )
        ids = list(
            {e["target"]["flow_id"] for p in report["paths"] for e in p["steps"]}
        )
        flow_info = {
            r["id"]: r["data"]
            for r in c.execute(
                f"select id,data from {visible(user, 'flows')} where id=any(%s)", (ids,)
            )
        }
        links = impact_options.business(c, user, set(ids))
        people = {}
        if user in roles[1:5]:
            for person in c.execute(
                """select a.interaction,a.duty,p.display_name,p.team from assignments a
              join active_people p on a.person=p.id where a.interaction=any(%s) and a.valid_until is null order by a.duty desc""",
                ([f.get("interaction_id") for f in flow_info.values()],),
            ):
                people.setdefault(person["interaction"], []).append(person)
        processes = {}
        if user == "architect":
            for item in c.execute(
                """select flow,process,evidence,fallback from operational_links
                    where flow=any(%s) and environment=%s and ends is null order by id""",
                (ids, source["environment"]),
            ):
                processes.setdefault(item["flow"], []).append(item)
        for path in report["paths"]:
            for step in path["steps"]:
                flow = step["target"]["flow_id"]
                step.update(
                    owner=flow_info[flow].get("owner_group") or None,
                    consumer=flow_info[flow]["receiver"],
                    processes=processes.get(flow, []),
                    sender=flow_info[flow]["sender"],
                    assignments=people.get(flow_info[flow].get("interaction_id"), []),
                    process_links=links.get(flow, []),
                    risk=(
                        "Типы различаются. Проверьте преобразование и приём."
                        if step["source"]["external_id"] == data.field
                        and data.target_type != step["target"]["type"]
                        else "Проверьте совместимость на образцах данных."
                    ),
                )
        return {
            **report,
            "before": source["data"],
            "target_type": data.target_type,
            "environment": source["environment"],
            "hypothesis": "Проверить преобразование и совместимость у владельца потока. Наличие правила не доказывает отказ.",
        }

    @api.get("/lineage")
    def lineage(
        fieldId: str,
        revision: int | None = None,
        direction: Literal["both", "upstream", "downstream"] = "both",
        offset: int = Query(0, ge=0),
        depth: int = Query(8, ge=1, le=32),
        environment: str | None = None,
        user=User,
        c=DB,
    ):
        require(user in field_roles)
        org = c.execute("select rev from org").fetchone()
        require(
            org and (revision is None or 0 < revision <= org["rev"]),
            "Версия не найдена",
            404,
        )
        require(
            user != "auditor" or revision is None or revision == org["rev"],
            "Нет доступа к архиву",
            403,
        )
        require(
            not environment or revision in (None, org["rev"]),
            "Историческая среда не зафиксирована",
            409,
        )
        return walk(
            c,
            fieldId,
            revision or org["rev"],
            direction,
            user,
            offset,
            environment,
            depth,
        )
