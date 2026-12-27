"""Drill-downs from the permission-filtered accrual ledger. Never write financial facts."""
from collections import defaultdict
from decimal import Decimal

from .registry_actions import active_groups


def structure(c, data):
    # A merge may later cross a permission boundary if the surviving card changes
    # domain. Only consolidate rows still present together in this exact report.
    visible = {r["id"]:r for r in data["rows"]}
    parent = {
        old:g["principal"]
        for g in active_groups(c)
        if g["principal"] in visible
        for old in g["members"]
        if old in visible
    }
    totals = {
        key:defaultdict(lambda:defaultdict(Decimal))
        for key in ("department","category","account","frequency","attribution","system")
    }

    def add(system, amount, line):
        primary = parent.get(system,system)
        department = (visible[system]["department"] or "").strip() if system else ""
        for key, buckets in totals.items():
            name = primary if key=="system" else department if key=="department" else line.get(key)
            buckets[name or ""][system] += amount

    for system,row in visible.items():
        # Amounts marked as included provide classification for part of an
        # annual baseline. The unclassified remainder stays visible separately.
        included = row["included"] or []
        used=sum((Decimal(i["amount"]) for i in included), Decimal(0))
        for line in row["lines"] or []:
            amount=Decimal(line["amount"])
            if line.get("baseline"):
                amount-=used
                if amount==0 and included:
                    continue
            add(system,amount,line)
        for line in included:
            add(system,Decimal(line["amount"]),line)
    for line in data["expenses"]:
        if line["remaining"]:
            add("",line["remaining"],line)
    result={}
    for key,buckets in totals.items():
        groups=[]
        for name,parts in buckets.items():
            groups.append({
                "key":name,
                "exact_amount":str(sum(parts.values())),
                "parts":[{"system":system,"exact_amount":str(amount)} for system,amount in sorted(parts.items())],
            })
        result[key]=sorted(groups,key=lambda row:(-Decimal(row["exact_amount"]),row["key"]))
    return result


def prior_adjustments(c,period):
    """Informational only. The accrual and savings remain in the original year."""
    return c.execute("""
        select e.period,e.reference,e.correction_of,e.primary_document,e.posted_on,e.vendor,
           (case when e.adjustment='credit' then -e.rub_net else e.rub_net end)::text signed_net
        from expenses e where e.period<%s and e.adjustment is not null
        and extract(year from e.posted_on)=%s
        order by e.posted_on desc,e.period,e.reference
    """,(period,period)).fetchall()
