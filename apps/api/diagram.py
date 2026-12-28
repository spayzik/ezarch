"""Render a bounded, current map using only server-authorized labels and edges."""

import math
import re
from collections import defaultdict
from xml.etree import ElementTree as xml

from pydantic import BaseModel, ConfigDict, Field

from .core import event, require, visible
from .identity import lock_current_role
from .views import Position


class Diagram(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    layout: dict[str, Position] = Field(min_length=1, max_length=80)
    flows: list[str] = Field(max_length=150)


def clean(value):
    return re.sub(r"[\x00-\x1f\ufffe\uffff]", " ", str(value))


def render(layout, systems, flows, revision):
    points = {key: (pos.x + 100, pos.y + 30) for key, pos in layout.items()}
    xx, yy = zip(*points.values())
    x, y = min(xx) - 170, min(yy) - 135
    w, h = max(xx) - x + 170, max(yy) - y + 145
    root = xml.Element(
        "svg",
        xmlns="http://www.w3.org/2000/svg",
        viewBox=f"{x} {y} {w} {h}",
        width=str(round(w)),
        height=str(round(h)),
    )
    marker = xml.SubElement(
        xml.SubElement(root, "defs"),
        "marker",
        id="end",
        markerWidth="8",
        markerHeight="7",
        refX="8",
        refY="3.5",
        orient="auto",
    )
    xml.SubElement(marker, "path", d="M0 0 L8 3.5 L0 7Z", fill="#3974bd")
    xml.SubElement(
        root, "rect", x=str(x), y=str(y), width="100%", height="100%", fill="#f7f9fc"
    )

    def label(cx, cy, value, size=12):
        xml.SubElement(
            root,
            "text",
            x=str(cx),
            y=str(cy),
            fill="#193654",
            **{
                "text-anchor": "middle",
                "font-family": "Inter, sans-serif",
                "font-size": str(size),
            },
        ).text = clean(value)

    label(x + w / 2, y + 26, f"EzArch · Карта · версия {revision}", 15)
    # Sample points on each visible curve. Labels reserve their own bounds so
    # later lines, nodes and other labels cannot cover the exported code.
    occupied = [(cx, cy, 104, 34) for cx, cy in points.values()]
    labels = []
    legend = []
    counts = defaultdict(int)
    for f in flows:
        a, b = f["sender"], f["receiver"]
        ax, ay = points[a]
        bx, by = points[b]
        dx, dy = bx - ax, by - ay
        dist = math.hypot(dx, dy)
        lane = counts[(a, b)]
        counts[(a, b)] += 1
        if not dist:
            mx, my = ax + 125, ay - 45 - lane * 14
            path = f"M {ax + 100} {ay} C {ax + 183} {ay} {mx} {my - 30} {ax + 50} {ay - 30}"
        else:
            offset = 19 + lane * 23
            mx, my = (
                (ax + bx) / 2 - dy * offset / dist,
                (ay + by) / 2 + dx * offset / dist,
            )
            ratio = 1 / max(abs(mx - bx) / 101, abs(my - by) / 31)
            ex, ey = bx + (mx - bx) * ratio, by + (my - by) * ratio
            path = f"M {ax} {ay} Q {mx} {my} {ex} {ey}"
        line = xml.SubElement(
            root,
            "path",
            d=path,
            stroke="#3974bd",
            fill="none",
            **{"stroke-width": "1.6", "marker-end": "url(#end)"},
        )
        xml.SubElement(line, "title").text = clean(
            f"{a} → {b} · {f['label']} · {f['environment']}"
        )
        code = clean(f["local_code"])
        text = code if len(code) <= 14 else code[:13] + "…"
        half = 7 * len(text) + 5
        candidates = (
            [(mx, my)]
            if not dist
            else [
                (
                    (1 - t) ** 2 * ax + 2 * t * (1 - t) * mx + t * t * ex,
                    (1 - t) ** 2 * ay + 2 * t * (1 - t) * my + t * t * ey,
                )
                for t in (0.5, 0.42, 0.58, 0.34, 0.66, 0.26, 0.74, 0.18, 0.82, 0.1, 0.9)
            ]
        )
        for lx, ly in candidates:
            if not (x + half < lx < x + w - half and y + 48 < ly < y + h - 20):
                continue
            if any(
                abs(cx - lx) < rx + half and abs(cy - ly) < ry + 12
                for cx, cy, rx, ry in occupied
            ):
                continue
            occupied.append((lx, ly, half, 12))
            labels.append((lx, ly + 4, text))
            break
        else:
            legend.append(f"{text} · {a[:12]} → {b[:12]}")
    if legend:
        for index, code in enumerate(legend):
            labels.append((x + w / 2, y + h + index * 22, code))
        h += len(legend) * 22 + 16
        root.set("viewBox", f"{x} {y} {w} {h}")
        root.set("height", str(round(h)))
    for lx, ly, text in labels:
        label(lx, ly, text)
        root[-1].attrib.update(
            {
                "paint-order": "stroke",
                "stroke": "#f7f9fc",
                "stroke-width": "4",
                "stroke-linejoin": "round",
            }
        )
    for row in systems:
        cx, cy = points[row["id"]]
        xml.SubElement(
            root,
            "rect",
            x=str(cx - 100),
            y=str(cy - 30),
            width="200",
            height="60",
            rx="10",
            stroke="#9db6d2",
            fill="white",
        )
        name = clean(row["name"])
        label(cx, cy - 3, name[:22] + "…" if len(name) > 23 else name, 14)
        label(cx, cy + 17, row["id"][:23])
    return xml.tostring(root, encoding="unicode")


def register(api, User, DB):
    @api.post("/views/diagram")
    def export_map(body: Diagram, user=User, c=DB):
        lock_current_role(c, user)
        require(
            c.execute(
                "select 1 from org where rev=%s for share", (body.revision,)
            ).fetchone(),
            "Версия карты изменилась. Обновите страницу.",
            412,
        )
        ids = list(body.layout)
        systems = c.execute(
            f"select id,data->>'name' name from {visible(user, 'systems')} where id=any(%s) order by id",
            (ids,),
        ).fetchall()
        flows = c.execute(
            f"""select sender,receiver,data->>'label' label,data->>'local_code' local_code,data->>'environment' environment
            from {visible(user, "flows")} where id=any(%s) and sender=any(%s) and receiver=any(%s) order by id""",
            (body.flows, ids, ids),
        ).fetchall()
        require(
            len(systems) == len(ids) and len(flows) == len(body.flows),
            "Уточните доступ к составу карты",
            403,
        )
        event(c, user, "map_export", str(body.revision))
        return {"svg": render(body.layout, systems, flows, body.revision)}
