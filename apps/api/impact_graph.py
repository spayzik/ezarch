"""Bounded directed walks over versioned, accessible contract snapshots."""

from collections import defaultdict, deque

EDGE_LIMIT = 20000


def explain(edges, field_id, revision, direction, environment, offset, depth):
    """Emit each reachable edge with a shortest witness, never all path permutations."""
    adjacency = defaultdict(list)
    for edge in edges[:EDGE_LIMIT]:
        a = edge["source"]["external_id"]
        b = edge["target"]["external_id"]
        adjacency["upstream", b].append((a, edge))
        adjacency["downstream", a].append((b, edge))
    lanes = ("downstream", "upstream") if direction == "both" else (direction,)
    todo = deque((lane, field_id, [field_id], []) for lane in lanes)
    seen = set()
    discovered = {(lane, field_id, revision, environment) for lane in lanes}
    rows = []
    traversed = defaultdict(list)
    incoming = defaultdict(int)
    cycles = converges = deeper = False
    n = 0
    while todo and len(rows) <= 100:
        lane, key, visited, steps = todo.popleft()
        state = (lane, key, revision, environment)
        if state in seen:
            continue
        seen.add(state)
        for dest, edge in adjacency[lane, key]:
            if dest in visited:
                cycles = True
                continue
            if len(steps) >= depth:
                deeper = True
                continue
            # A cycle can cross sibling paths and evade the per-path check.
            traversed[lane, key].append((lane, dest))
            incoming[lane, dest] += 1
            route = steps + [edge]
            chain = visited + [dest]
            if n >= offset:
                rows.append({"dir": lane, "visited": chain, "steps": route})
            n += 1
            if len(rows) > 100:
                break
            if (lane, dest, revision, environment) not in discovered:
                discovered.add((lane, dest, revision, environment))
                todo.append((lane, dest, chain, route))
            else:
                converges = True
    roots = deque(node for node in traversed if incoming[node] == 0)
    while roots:
        for child in traversed.get(roots.popleft(), []):
            incoming[child] -= 1
            if incoming[child] == 0:
                roots.append(child)
    cycles = cycles or any(incoming.values())
    limited = len(edges) > EDGE_LIMIT
    return {
        "revision": revision,
        "depth": depth,
        "paths": rows[:100],
        "cycles": cycles,
        "intersections": converges,
        "more": len(rows) > 100,
        "deeper": deeper,
        "edge_limit": limited,
        "truncated": len(rows) > 100 or deeper or limited,
    }


def walk(c, field_id, revision, direction, user, offset=0, environment=None, depth=8):
    source = "scoped_contracts" if user == "auditor" else "contract_versions"
    c.execute("set local statement_timeout='2s'")
    # Current edges must still exist at both endpoints. Old snapshots deliberately
    # cannot use the current registry as evidence for deleted fields.
    current = c.execute("select rev from org for share").fetchone()["rev"] == revision
    from .core import visible

    scope = ""
    bindings = [revision]
    if current:
        scope = f"""join {visible(user, "fields")} s on s.id=m->'source'->>'external_id'
           join {visible(user, "fields")} t on t.id=m->'target'->>'external_id'
           join {visible(user, "flows")} a on a.id=s.flow
           join {visible(user, "flows")} b on b.id=t.flow"""
        environment_rule = """and a.data->>'environment'=b.data->>'environment'
           and (%s::text is null or a.data->>'environment'=%s)"""
        bindings.extend([environment, environment])
    else:
        # Never combine historical PROD and TEST just because IDs or labels match.
        scope = """join past a on a.code=m->>'origin'
                join past b on b.code=m->>'destination'"""
        environment_rule = "and a.env=b.env"
    past = ""
    if not current:
        past = """past as (
           select distinct on (d->1->>'external_id') d->1->>'external_id' as code,
              d->1->>'environment' as env from changes ch
              cross join lateral jsonb_array_elements(ch.body) d
           where status='published' and rev<=%s and d->>0='flows'
           order by d->1->>'external_id',ch.rev desc
        ),"""
        bindings.insert(0, revision)
    records = c.execute(
        f"""
        with {past} versions as (
           select distinct on (flow) flow,mappings from {source}
           where revision<=%s order by flow,revision desc
        )
        select m as edge from versions v
        cross join lateral jsonb_array_elements(v.mappings) as m
        {scope}
        where m->>'origin'=v.flow {environment_rule}
        order by m->'rule'->>'external_id',v.flow
        limit {EDGE_LIMIT + 1}
    """,
        tuple(bindings),
    ).fetchall()
    return explain(
        [r["edge"] for r in records],
        field_id,
        revision,
        direction,
        environment,
        offset,
        depth,
    )
