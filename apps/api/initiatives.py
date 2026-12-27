"""Finance authorization, mutually exclusive alternatives and auditable decisions."""

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .core import Jsonb, event, require, who
from .discovery import digest
from .identity import lock_current_role

Label = Annotated[str, Field(min_length=1, max_length=150, pattern=r"^[^\x00-\x1f]+$")]


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Scope(StrictInput):
    actor: Label
    domains: list[Label] | None


class Initiative(StrictInput):
    system: Label
    period: int = Field(ge=2000, le=2100)
    source: Label
    owner: Label
    due: date
    evidence: Label
    amount: Decimal = Field(gt=0, max_digits=22, decimal_places=2)
    contract: Label | None = None
    reference: Label | None = None
    kind: Literal["plan", "actual"] | None = None


class Realization(StrictInput):
    reference: Label
    document: Label
    transition: Decimal = Field(ge=0, max_digits=22, decimal_places=2)


class Decision(StrictInput):
    status: Literal["approved", "rejected"]
    evidence: Label


class Capability(StrictInput):
    system: Label
    capability: Label


def allowed_domains(c, user):
    if user is None:
        return None
    row = c.execute(
        "select domains from finance_scopes where actor=%s", (who(user),)
    ).fetchone()
    return row["domains"] if row else None


def _lock_scope(c, actor):
    # A missing finance_scopes row also authorizes global access. Lock the
    # stable actor key so creation of that row cannot race a finance write.
    c.execute(
        "select pg_advisory_xact_lock(hashtextextended('ezarch-finance-scope-'||%s,0))",
        (actor,),
    )


def finance_actor(c, user, *, write=False):
    require(user in ("finance", "director"))
    lock_current_role(c, user)
    if write:
        _lock_scope(c, who(user))


def finance_snapshot(c):
    # Financial inputs and scopes advance the clock in the same transaction
    # as their changes. A shared fence keeps all read statements consistent.
    return c.execute("select version from finance_clock for share").fetchone()[
        "version"
    ]


def finance_read(c, user):
    finance_actor(c, user)
    return finance_snapshot(c)


def global_finance(c, user, *, write=True):
    require(user == "finance", "Нужен финансовый доступ ко всему реестру")
    if write:
        finance_actor(c, user, write=True)
    else:
        finance_read(c, user)
    require(
        allowed_domains(c, user) is None, "Нужен финансовый доступ ко всему реестру"
    )


def visible_system(c, user, system):
    domains = allowed_domains(c, user)
    require(
        c.execute(
            """select 1 from systems where id=%s and (%s::text[] is null or data->>'domain'=any(%s))""",
            (system, domains, domains),
        ).fetchone(),
        "Система недоступна",
        404,
    )


def registry(c, period, domain="", user=None):
    """Build conflict sets before applying a report filter.

    A restricted reader sees a boolean blocking the contested amount, never
    a hidden alternative's identifier, terms or owner.
    """
    domains = allowed_domains(c, user)
    rows = c.execute(
        """select i.id, i.period,i.system,i.source,i.owner,i.status,i.due,i.evidence,
       i.contract,i.reference,i.kind,i.amount,i.decision,i.realization,i.created,i.updated,
       s.data->>'domain' as domain from initiatives i join systems s on s.id=i.system
       where i.period=%s order by i.due,i.id""",
        (period,),
    ).fetchall()
    references = sorted({row["reference"] for row in rows if row["reference"]})
    invoice_basis = (
        {
            (item["kind"], item["reference"]): item
            for item in c.execute(
                """select e.kind,e.reference,e.contract,e.correction_of,
                  coalesce(
                    (select jsonb_object_agg(a.contract,a.system)
                     from expense_contract_allocations a
                     where (a.period,a.kind,a.reference)=(e.period,e.kind,e.reference)),
                    '{}'::jsonb) slices
                from expenses e where e.period=%s and e.reference=any(%s)""",
                (period, references),
            ).fetchall()
        }
        if references
        else {}
    )
    active = defaultdict(set)
    by_reference = defaultdict(set)
    by_slice = defaultdict(set)
    visible = []
    keys = {}
    claims = {}
    for row in rows:
        identity = row["id"]
        keys[identity] = [
            (key, row[key].casefold()) for key in ("source", "contract") if row[key]
        ]
        reference = row["reference"]
        basis = invoice_basis.get((row["kind"], reference))
        refs = {reference.casefold()} if reference else set()
        slice_key = None
        if basis:
            if basis["correction_of"]:
                refs.add(basis["correction_of"].casefold())
            if basis["contract"]:
                keys[identity].append(("contract", basis["contract"].casefold()))
            if basis["slices"].get(row["contract"]) == row["system"]:
                slice_key = (row["contract"].casefold(), row["system"])
        claims[identity] = refs, slice_key
        if row["status"] != "rejected":
            for key in keys[identity]:
                active[key].add(identity)
            for ref in refs:
                by_reference[ref].add(identity)
                by_slice[ref, slice_key].add(identity)
        if (domains is None or row["domain"] in domains) and (
            not domain or row["domain"] == domain
        ):
            visible.append(row)
    permitted = {x["id"] for x in visible}
    for row in visible:
        identity = row["id"]
        alternatives = set().union(*(active[key] for key in keys[identity]))
        refs, slice_key = claims[identity]
        for ref in refs:
            if slice_key is None:
                alternatives.update(by_reference[ref])
            else:
                # A broad claim overlaps every slice of the same invoice.
                # Explicit disjoint allocations are independent.
                alternatives.update(by_slice[ref, None], by_slice[ref, slice_key])
        alternatives.discard(identity)
        row["conflict"] = bool(alternatives) and row["status"] != "rejected"
        row["alternatives"] = sorted(alternatives & permitted)
        row["exact_amount"] = str(row["amount"])
    return visible


def validate_basis(c, data):
    if data["contract"]:
        from .licenses import contracts

        entry = next(
            (
                x
                for x in contracts(c, data["period"], apply_registry=False)
                if x["terms"]["contract"] == data["contract"]
                and x["terms"]["system"] == data["system"]
            ),
            None,
        )
        require(entry, "Проверьте договор, систему и период", 422)
        require(entry["net"] is None, "Изменение уже подтверждено", 409)
        require(
            entry["estimate"] and data["amount"] <= entry["estimate"]["potential"],
            "Эффект превышает доступный потенциал договора либо условия не подтверждены",
            422,
        )
    if data["reference"]:
        require(
            data["kind"] == "plan" or data["contract"],
            "Для самостоятельной инициативы нужна статья плана",
            422,
        )
        row = c.execute(
            """select coalesce(part.amount,a.amount) amount,e.contract,e.category,e.included,
                       e.adjustment,part.contract allocated,
                       exists(select 1 from expense_contract_allocations x
                           where (x.period,x.kind,x.reference)=(e.period,e.kind,e.reference)) split
                       from allocations a join expenses e using(period,kind,reference)
                       left join expense_contract_allocations part on (part.period,part.kind,part.reference,part.system)=
                           (a.period,a.kind,a.reference,a.system) and part.contract=%s
                       where a.period=%s and a.kind=%s and a.reference=%s and a.system=%s""",
            (
                data["contract"],
                data["period"],
                data["kind"],
                data["reference"],
                data["system"],
            ),
        ).fetchone()
        require(
            row
            and row["amount"] >= data["amount"]
            and row["adjustment"] != "credit"
            and (not row["split"] or row["allocated"]),
            "Проверьте статью и её распределённую сумму",
            422,
        )
        require(
            (not row["contract"] or data["contract"] == row["contract"])
            and (row["category"] != "license" or data["contract"]),
            "Для лицензионной статьи укажите соответствующий договор",
            422,
        )
    else:
        require(data["contract"], "Укажите статью или договор", 422)


def register(api, User, DB):
    @api.get("/finance/access")
    def access(user=User, c=DB):
        finance_read(c, user)
        domains = allowed_domains(c, user)
        return {"domains": domains, "can_write": user == "finance" and domains is None}

    @api.get("/finance/scope")
    def list_scopes(user=User, c=DB):
        require(user == "security")
        return {
            "scopes": c.execute(
                "select actor,domains,updated from finance_scopes order by actor"
            ).fetchall(),
            "domains": [
                x["domain"]
                for x in c.execute(
                    "select distinct data->>'domain' domain from systems where data->>'domain' is not null order by 1"
                )
            ],
        }

    @api.put("/finance/scope")
    def set_scope(scope: Scope, user=User, c=DB):
        require(user == "security")
        lock_current_role(c, user)
        if hasattr(user, "actor"):
            require(
                c.execute(
                    """select 1 from principals where id::text=%s and role in ('finance','director')
                and issuer=(select issuer from principals where id::text=%s) for share""",
                    (scope.actor, who(user)),
                ).fetchone(),
                "Участник недоступен",
                404,
            )
        else:
            require(
                scope.actor in ("finance", "director"), "Нужна финансовая роль", 422
            )
        _lock_scope(c, scope.actor)
        if scope.domains is None:
            c.execute("delete from finance_scopes where actor=%s", (scope.actor,))
        else:
            domains = sorted(set(scope.domains))
            require(
                c.execute(
                    "select count(distinct data->>'domain') n from systems where data->>'domain'=any(%s)",
                    (domains,),
                ).fetchone()["n"]
                == len(domains),
                "Неизвестный домен",
                422,
            )
            c.execute(
                """insert into finance_scopes(actor,domains,changed_by) values(%s,%s,%s)
                on conflict(actor) do update set domains=excluded.domains,changed_by=excluded.changed_by,updated=now()""",
                (scope.actor, domains, who(user)),
            )
        event(c, user, "finance_scope", {})
        return {"actor": scope.actor, "domains": allowed_domains(c, scope.actor)}

    @api.post("/capabilities")
    def add_capability(data: Capability, user=User, c=DB):
        global_finance(c, user)
        visible_system(c, user, data.system)
        c.execute(
            "insert into functions(system,capability) values(%s,%s) on conflict do nothing",
            (data.system, data.capability),
        )
        created = c.rowcount
        if created:
            event(c, user, "capability_recorded", {})
        return {"created": created}

    @api.get("/initiatives")
    def list_initiatives(period: int = 2026, domain: str = "", user=User, c=DB):
        finance_read(c, user)
        return registry(c, period, domain, user)

    @api.post("/initiatives")
    def create(data: Initiative, user=User, c=DB):
        finance_actor(c, user, write=True)
        c.execute("lock table costs in share row exclusive mode")
        visible_system(c, user, data.system)
        record = data.model_dump()
        require(
            bool(record["reference"]) == bool(record["kind"]),
            "Для статьи укажите вид расходов",
            422,
        )
        normalized = data.model_dump(mode="json")
        normalized["amount"] = format(data.amount, ".2f")
        fingerprint = digest(normalized)
        saved = c.execute(
            "select id from initiatives where fingerprint=%s", (fingerprint,)
        ).fetchone()
        if saved:
            return saved
        require(
            not c.execute(
                """select 1 from initiatives where period=%s and status='realized'
            and (lower(source)=lower(%s) or lower(reference)=lower(%s) or lower(realization->>'reference')=lower(%s))""",
                (data.period, data.source, data.reference, data.reference),
            ).fetchone(),
            "Источник эффекта уже реализован",
            409,
        )
        validate_basis(c, record)
        saved = c.execute(
            """insert into initiatives(system,period,source,owner,due,evidence,amount,contract,reference,kind,actor,fingerprint)
            values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id""",
            (
                data.system,
                data.period,
                data.source,
                data.owner,
                data.due,
                data.evidence,
                data.amount,
                data.contract,
                data.reference,
                data.kind,
                who(user),
                fingerprint,
            ),
        ).fetchone()
        event(c, user, "initiative_created", saved)
        return saved

    @api.post("/initiatives/{id}/decision")
    def decide(id: int, body: Decision, user=User, c=DB):
        require(user == "director")
        finance_actor(c, user, write=True)
        c.execute("lock table costs in share row exclusive mode")
        row = c.execute(
            "select period,system,status from initiatives where id=%s for update", (id,)
        ).fetchone()
        require(row, "Инициатива недоступна", 404)
        visible_system(c, user, row["system"])
        current = next(
            x for x in registry(c, row["period"], user=user) if x["id"] == id
        )
        require(row["status"] in ("candidate", "approved"), "Решение уже закрыто", 409)
        if body.status == "approved":
            require(
                row["status"] == "candidate" and not current["conflict"],
                "Разрешите конфликт альтернатив",
                409,
            )
            validate_basis(c, current)
        c.execute(
            "update initiatives set status=%s,decision=%s,decided_by=%s,updated=now() where id=%s",
            (body.status, body.evidence, who(user), id),
        )
        event(c, user, "initiative_decision", {"id": id})
        return {"id": id, "status": body.status}

    @api.post("/initiatives/{id}/realize")
    def realize(id: int, body: Realization, user=User, c=DB):
        global_finance(c, user)
        c.execute("lock table costs in share row exclusive mode")
        item = c.execute(
            "select * from initiatives where id=%s for update", (id,)
        ).fetchone()
        require(item, "Инициатива недоступна", 404)
        require(
            item["status"] == "approved"
            and item["kind"] == "plan"
            and not item["contract"],
            "Нужна утверждённая инициатива по статье плана. Договор подтверждается в лицензиях",
            409,
        )
        period = item["period"]
        from .invoice_reconciliation import document_conflict

        require(
            not document_conflict(c, period, [body.document.lower()]),
            "Первичный документ уже учтён",
            409,
        )
        require(
            not next(x["conflict"] for x in registry(c, period) if x["id"] == id),
            "Разрешите конфликт альтернатив",
            409,
        )
        row = c.execute(
            """select a.amount baseline,b.amount actual
          from allocations a join expenses e using(period,kind,reference)
          join allocations b on b.period=a.period and b.system=a.system and b.kind='actual'
          join expenses f on f.reference=b.reference and f.kind=b.kind and f.period=b.period
          where a.kind='plan' and a.period=%s and a.system=%s and a.reference=%s and b.reference=%s
            and e.category=f.category and e.account=f.account and lower(e.vendor)=lower(f.vendor) and e.category<>'license'
            and b.share=100 and f.contract is null and f.adjustment is null""",
            (period, item["system"], item["reference"], body.reference),
        ).fetchone()
        require(
            row,
            "Проверьте период, поставщика, категорию, учёт, систему и полную статью факта",
            422,
        )
        net = row["baseline"] - row["actual"] - body.transition
        require(
            0 < net <= item["amount"],
            "Результат должен быть положительным и не превышать план",
            422,
        )
        require(
            not c.execute(
                """select 1 from saving_proofs where period=%s and lower(document)=lower(%s)
          union all select 1 from initiatives where period=%s and
            (lower(realization->>'document')=lower(%s) or lower(realization->>'reference')=lower(%s))""",
                (period, body.document, period, body.document, body.reference),
            ).fetchone(),
            "Статья или документ уже учтены",
            409,
        )
        info = {
            **body.model_dump(mode="json"),
            "net": str(net),
            "actual": str(row["actual"]),
            "baseline": str(row["baseline"]),
            "actor": who(user),
        }
        c.execute(
            "update initiatives set realization=%s,status='realized',updated=now() where id=%s",
            (Jsonb(info), id),
        )
        return {"id": id, "net": str(net)}
