"""Translate approved exports into projections. No manifest bodies, span IDs or headers are persisted."""

import base64
import csv
import io
import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from urllib.parse import unquote, urlsplit

from .core import require
from .discovery import (
    SURVEY_KEYS,
    digest,
    project_record,
    refs,
    route_evidence,
    schema_shape,
)
from .feed_transport import decode
from .sheets import spreadsheet

FORMATS = {
    "calls": "EzArch calls 1",
    "routes": "ESB JSON 1",
    "survey": "EzArch survey 1",
    "actual": "EzArch actual CSV 1",
    "directory": "AD / LDAP 3",
    "openapi": "OpenAPI 3.0/3.1 · Swagger 2.0",
    "github": "GitHub Contents REST 2022-11-28",
    "gitlab": "GitLab Repository Files API v4",
    "gateway": "Kong Admin API 3 · routes",
    "kafka": "Confluent Kafka REST v3",
    "prometheus": "Prometheus HTTP API v1 · vector",
    "otel": "OTLP JSON 1 · client spans",
    "kubernetes": "Kubernetes v1 · List",
    "1c": "1С JSON 1.0 · реестр",
    "1c-actual": "1С JSON 1.0 · факт",
    "excel": "Excel XLSX 1.0 · реестр",
    "excel-actual": "Excel XLSX 1.0 · факт",
    "jira": "Jira REST v3 · issue",
    "confluence": "Confluence REST v1 · content",
}
FINANCIAL = {"actual", "excel-actual", "1c-actual"}
PRIVATE = {"jira", "confluence"}


def valid(ok, reason="Проверьте структуру и версию выгрузки"):
    require(ok, reason, 422)


def label(value):
    valid(
        isinstance(value, str)
        and value.strip()
        and len(value) <= 256
        and not any(ord(v) < 32 for v in value)
    )
    return value.strip()


def observation(external_id, title, fact, version, **fields):
    return {
        "external_id": label(external_id),
        "kind": "Сведения источника",
        "title": label(title),
        "fact": fact,
        "version": label(version),
        **fields,
    }


def specification(doc):
    format_version = doc.get("openapi") or doc.get("swagger")
    valid(
        isinstance(format_version, str)
        and re.fullmatch(r"3\.[01]\.\d+|2\.0", format_version)
    )
    valid(
        all(isinstance(ref, str) and ref.startswith("#/") for ref in refs(doc)),
        "Разрешены только локальные ссылки на схему",
    )
    version = label(doc["info"]["version"])
    definitions = doc.get("components", {}).get("schemas", doc.get("definitions", {}))
    valid(isinstance(definitions, dict) and isinstance(doc["paths"], dict))
    for path, methods in doc["paths"].items():
        valid(
            label(path).startswith("/")
            and "?" not in path
            and isinstance(methods, dict)
        )
        for method, operation in methods.items():
            if method not in (
                "get",
                "put",
                "post",
                "delete",
                "patch",
                "options",
                "head",
                "trace",
            ):
                continue
            valid(
                isinstance(operation.get("responses"), dict) and operation["responses"]
            )
            shape = schema_shape(operation)
            # Swagger places the request schema in the body parameter.
            for param in operation.get("parameters", []):
                if param.get("in") == "body":
                    shape["requestBody"] = schema_shape(param)
            referenced = {}
            pending = list(refs(shape))
            while pending:
                ref = pending.pop()
                key = ref.rsplit("/", 1)[-1]
                if key not in referenced and key in definitions:
                    referenced[key] = schema_shape(definitions[key])
                    pending.extend(refs(referenced[key]))
            parties = project_record(operation, ("x-sender", "x-receiver"))
            name = method.upper() + " " + path
            yield observation(
                operation.get("operationId") or name,
                name,
                f"Заявленный интерфейс · {parties.get('x-sender', 'отправитель неизвестен')} → {parties.get('x-receiver', 'получатель неизвестен')}",
                version,
                method=method.upper(),
                path=path,
                schema=shape,
                definitions=referenced,
                parties=parties,
                format=format_version,
            )


def repository(feed, doc):
    path = unquote(urlsplit(feed.url).path)
    if feed.kind == "github":
        m = re.fullmatch(r".*/repos/([^/]+/[^/]+)/contents/(.+)", path)
        valid(m and doc["type"] == "file" and doc["path"] == m[2])
        blob = doc["sha"]
    else:
        m = re.fullmatch(r".*/api/v4/projects/(.+)/repository/files/(.+)", path)
        valid(m and doc["file_path"] == m[2] and doc["commit_id"] == feed.revision)
        blob = doc["blob_id"]
    valid(doc["encoding"] == "base64" and re.fullmatch(r"[a-fA-F0-9]{40,64}", blob))
    raw = base64.b64decode("".join(doc["content"].split()), validate=True)
    valid(len(raw) == doc["size"], "Файл репозитория прочитан не полностью")
    manifest = decode(raw, allow_yaml=True)
    if "openapi" in manifest or "swagger" in manifest:
        records = list(specification(manifest))
    else:
        meta = manifest["metadata"]
        valid(
            meta.get("labels", {}).get("environment", feed.environment)
            == feed.environment
        )
        name = label(meta["name"])
        kind = label(manifest["kind"])
        records = [
            observation(
                name,
                name,
                kind,
                label(manifest["apiVersion"]),
                namespace=label(meta.get("namespace", "default")),
            )
        ]
    for item in records:
        item.update(
            repository=label(m[1]), file=label(m[2]), revision=feed.revision, blob=blob
        )
    return records


def infrastructure(feed, doc):
    if feed.kind == "kubernetes":
        valid(
            doc["apiVersion"] == "v1"
            and doc["kind"] in ("ServiceList", "PodList", "List")
            and not doc.get("metadata", {}).get("continue")
        )
        for item in doc["items"]:
            kind = item.get("kind", doc["kind"].removesuffix("List"))
            valid(kind in ("Service", "Pod") and item.get("apiVersion", "v1") == "v1")
            meta = item["metadata"]
            labels = meta.get("labels", {})
            valid(
                labels.get("environment", feed.environment) == feed.environment,
                "Неверное окружение Kubernetes",
            )
            namespace = label(meta.get("namespace", "default"))
            spec = item["spec"]
            details = {"namespace": namespace, "resource": kind}
            if kind == "Service":
                details["ports"] = [int(p["port"]) for p in spec.get("ports", [])]
                valid(all(0 < x < 65536 for x in details["ports"]))
                details["selector"] = project_record(
                    spec.get("selector", {}), ("app", "app.kubernetes.io/name")
                )
            else:
                details["node"] = (
                    label(spec["nodeName"]) if spec.get("nodeName") else None
                )
                details["application"] = (
                    label(labels["app"]) if labels.get("app") else None
                )
            yield observation(
                meta["uid"],
                meta["name"],
                f"{namespace} · {kind} · {details.get('node') or 'размещение не указано'}",
                meta["resourceVersion"],
                **details,
            )
    elif feed.kind == "gateway":
        valid(
            isinstance(doc["data"], list)
            and not doc.get("next")
            and not doc.get("offset"),
            "Неполная выгрузка маршрутов шлюза",
        )
        for route in doc["data"]:
            key = label(route["id"])
            paths = [label(x) for x in route.get("paths") or []]
            methods = [label(x) for x in route.get("methods") or []]
            valid(not any("?" in x for x in paths))
            service = (route.get("service") or {}).get("id")
            valid(not service or isinstance(service, str))
            yield observation(
                key,
                route.get("name") or key,
                f"{', '.join(methods) or 'методы не ограничены'} · {', '.join(paths)} · клиент неизвестен",
                str(int(route["updated_at"])),
                paths=paths,
                methods=methods,
                service_id=service,
            )
    elif feed.kind == "kafka":
        valid(
            doc["kind"] == "KafkaTopicList" and not doc.get("metadata", {}).get("next")
        )
        for topic in doc["data"]:
            valid(topic["kind"] == "KafkaTopic")
            name = label(topic["topic_name"])
            cluster = label(topic["cluster_id"])
            partitions = topic["partitions_count"]
            valid(type(partitions) is int and partitions > 0)
            clients = {}
            for key in ("producers", "consumers"):
                values = topic.get(key, [])
                valid(isinstance(values, list))
                clients[key] = sorted({label(x) for x in values})
            yield observation(
                cluster + "/" + name,
                name,
                "Производители · "
                + (", ".join(clients["producers"]) or "неизвестны")
                + " / Потребители · "
                + (", ".join(clients["consumers"]) or "неизвестны"),
                topic.get("topic_id") or digest([name, cluster, partitions]),
                partitions=partitions,
                cluster=cluster,
                **clients,
            )


def attributes(record):
    keys = (
        "service.name",
        "deployment.environment",
        "deployment.environment.name",
        "peer.service",
        "server.address",
    )
    result = {}
    for attr in record.get("attributes", []):
        if attr["key"] in keys:
            valid(attr["key"] not in result)
            result[attr["key"]] = label(attr["value"]["stringValue"])
    return result


def signals(feed, doc):
    counts = defaultdict(lambda: [0, 0])
    starts = []
    ends = []
    if feed.kind == "prometheus":
        valid(
            doc["status"] == "success"
            and not doc.get("warnings")
            and doc["data"]["resultType"] == "vector"
        )
        for row in doc["data"]["result"]:
            metric = row["metric"]
            valid(
                metric["environment"] == feed.environment
                and metric.get("__name__", "ezarch_calls_5m") == "ezarch_calls_5m"
            )
            stamp, value = row["value"]
            end = datetime.fromtimestamp(float(stamp), UTC)
            starts.append(end - timedelta(minutes=5))
            ends.append(end)
            value = Decimal(value)
            valid(
                value.is_finite()
                and 0 <= value < 2**63
                and value == int(value)
                and metric["status"] in ("ok", "error")
            )
            key = label(metric["sender"]), label(metric["receiver"])
            counts[key][0] += int(value)
            if metric["status"] == "error":
                counts[key][1] += int(value)
    else:
        seen = set()
        for resource in doc["resourceSpans"]:
            attrs = attributes(resource["resource"])
            valid(
                attrs.get(
                    "deployment.environment.name", attrs.get("deployment.environment")
                )
                == feed.environment,
                "Не совпадает среда OTLP",
            )
            for scope in resource["scopeSpans"]:
                for span in scope["spans"]:
                    if span.get("kind") not in (3, "SPAN_KIND_CLIENT"):
                        continue
                    key = (span["traceId"], span["spanId"])
                    valid(
                        re.fullmatch("[0-9a-fA-F]{32}", key[0])
                        and re.fullmatch("[0-9a-fA-F]{16}", key[1])
                        and key not in seen
                    )
                    seen.add(key)
                    start, end = (
                        int(span["startTimeUnixNano"]),
                        int(span["endTimeUnixNano"]),
                    )
                    valid(0 < start <= end)
                    peer = attributes(span).get("peer.service")
                    starts.append(datetime.fromtimestamp(start / 1e9, UTC))
                    ends.append(datetime.fromtimestamp(end / 1e9, UTC))
                    pair = label(attrs["service.name"]), peer
                    counts[pair][0] += 1
                    if span.get("status", {}).get("code") in (2, "STATUS_CODE_ERROR"):
                        counts[pair][1] += 1
    if not starts:
        return [], [], None
    first, last = min(starts), max(ends)
    valid(last <= datetime.now(UTC) + timedelta(minutes=5), "Сигнал из будущего")
    seconds = (last - first).total_seconds()
    calls = []
    window = []
    for (sender, receiver), (count, errors) in counts.items():
        valid(count < 2**63)
        key = digest([sender, receiver])
        record = {"sender": sender, "receiver": receiver, "id": key, "count": count}
        window.append(
            {
                **record,
                "errors": errors,
                "start": first.isoformat(),
                "end": last.isoformat(),
                "per_second": round(count / seconds, 6) if seconds else None,
            }
        )
        if receiver and count:
            calls.append(record)
    return calls, window, last.isoformat()


def excel(feed, raw):
    financial = feed.kind == "excel-actual"
    tables = {"Факт"} if financial else {"Системы", "Обмены"}
    output = {"ВерсияФормата": "1.0", "Среда": feed.environment, "ПолнаяВыгрузка": True}
    for path, data in spreadsheet(base64.b64encode(raw), tables, ";"):
        rows = list(csv.DictReader(io.StringIO(data), delimiter=";"))
        valid(rows, "Пустой лист")
        for row in rows:
            valid(row["Среда"] == feed.environment)
        output[
            {
                "Факт": "Факт",
                "Системы": "ИнформационныеБазы",
                "Обмены": "РегламентныеОбмены",
            }[path.removesuffix(".csv")]
        ] = rows
    if financial:
        valid(len({(r["Год"], r["Итого"]) for r in output["Факт"]}) == 1)
        output.update({"Год": int(rows[0]["Год"]), "Итого": rows[0]["Итого"]})
    return output


def inventory(feed, doc):
    valid(
        doc["ВерсияФормата"] == "1.0"
        and doc["Среда"] == feed.environment
        and doc["ПолнаяВыгрузка"] is True
    )
    valid("ИнформационныеБазы" in doc or "РегламентныеОбмены" in doc)
    for system in doc.get("ИнформационныеБазы", []):
        survey = {
            key: label(system[title])
            for key, title in (
                ("external_id", "КодИС"),
                ("name", "Наименование"),
                ("owner", "Владелец"),
                ("domain", "Домен"),
                ("purpose", "Назначение"),
            )
        }
        survey.update(source=feed.name, peer="")
        yield observation(
            survey["external_id"],
            survey["name"],
            "Заявленный владелец · " + survey["owner"],
            str(system.get("Версия", "1.0")),
            survey=survey,
        )
    for exchange in doc.get("РегламентныеОбмены", []):
        sender = label(exchange["Источник"])
        receiver = label(exchange["Получатель"]) if exchange.get("Получатель") else ""
        yield observation(
            exchange["КодОбмена"],
            exchange["Наименование"],
            sender + " → " + (receiver or "получатель неизвестен"),
            str(exchange.get("Версия", "1.0")),
            route={
                "sender": sender,
                "receiver_alias": receiver,
                "label": label(exchange["Наименование"]),
            },
            schedule=label(exchange["Расписание"]),
        )


def accounting(feed, doc):
    valid(
        doc["ВерсияФормата"] == "1.0"
        and doc["Среда"] == feed.environment
        and doc["ПолнаяВыгрузка"] is True
    )
    year = int(doc["Год"])
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["external_id", f"actual_rub_{year}"])
    for row in doc["Факт"]:
        valid(row["Валюта"] == "RUB")
        writer.writerow(
            [label(row["КодИС"]), str(row["СуммаБезНДС"]).replace(",", ".")]
        )
    return {
        "content": buf.getvalue(),
        "period": year,
        "total": str(doc["Итого"]).replace(",", "."),
    }


def external_reference(feed, doc):
    # No title/body cache. A click is authorized again by the source itself.
    parsed = urlsplit(feed.url)
    host = f"{parsed.scheme}://{parsed.netloc}"
    key = label(doc["id"])
    if feed.kind == "jira":
        issue = label(doc["key"])
        valid(
            re.fullmatch("[A-Z][A-Z0-9_]*-[0-9]+", issue)
            and parsed.path.endswith("/rest/api/3/issue/" + issue)
        )
        version = datetime.fromisoformat(doc["fields"]["updated"])
        valid(version.tzinfo)
        return {
            "id": key,
            "key": issue,
            "version": version.isoformat(),
            "href": host + "/browse/" + issue,
        }
    valid(
        key.isdecimal()
        and parsed.path.endswith("/rest/api/content/" + key)
        and doc["type"] == "page"
        and doc["status"] == "current"
    )
    return {
        "id": key,
        "key": key,
        "version": str(int(doc["version"]["number"])),
        "href": host
        + parsed.path.split("/rest/api/content/")[0]
        + "/pages/viewpage.action?pageId="
        + key,
    }


def project(feed, doc):
    """Return the discovery kind, scrubbed snapshot, preview lines and source timestamp."""
    valid(
        doc.get("environment", feed.environment) == feed.environment
        and doc.get("complete", True) is True,
        "Неполный снимок или неверное окружение",
    )
    kind = feed.kind
    observed = doc.get("observed_at") or doc.get("ДатаВыгрузки")
    if kind in ("excel", "excel-actual"):
        doc = excel(feed, doc["workbook"])
    if kind in ("1c-actual", "excel-actual"):
        return "actual", accounting(feed, doc), [], observed
    if kind in FINANCIAL:
        return "actual", doc, [], observed
    if kind in PRIVATE:
        refs = [external_reference(feed, doc)]
        return kind, {}, refs, observed
    if kind == "directory":
        from .directory_feed import normalize

        data = normalize(doc)
        return kind, data, [], data.get("observed_at", observed)
    if kind in ("otel", "prometheus"):
        calls, rows, stamp = signals(feed, doc)
        return "calls", {"calls": calls}, rows, stamp or observed
    if kind == "calls":
        valid(isinstance(doc["calls"], list))
        for call in doc["calls"]:
            valid(type(call["count"]) is int and 0 < call["count"] < 2**63)
            for column, max_len in (("id", 100), ("sender", 128), ("receiver", 128)):
                valid(len(label(call[column])) <= max_len)
        valid(
            len({c["id"] for c in doc["calls"]}) == len(doc["calls"]),
            "Повтор кода вызова",
        )
        rows = [
            {**project_record(x, ("sender", "receiver", "id")), "count": x["count"]}
            for x in doc["calls"]
        ]
        return kind, {"calls": rows}, rows, observed
    if kind == "survey":
        row = project_record(doc, SURVEY_KEYS)
        valid(all(row.get(k, "").strip() for k in SURVEY_KEYS if k != "peer"))
        return kind, row, [row], observed
    if kind == "routes":
        valid(isinstance(doc["routes"], list))
        rows = [route_evidence(x) for x in doc["routes"]]
        valid(
            all(r.get("flow") or r.get("label") for r in rows),
            "Для маршрута нужен код или подпись",
        )
        identifiers = [r["flow"] for r in rows if r.get("flow")]
        valid(len(set(identifiers)) == len(identifiers), "Повтор ID маршрута")
        aliases = [
            project_record(x, ("label", "candidate", "possible_system"))
            for x in doc.get("aliases", [])
        ]
        return kind, {"routes": rows, "aliases": aliases}, rows + aliases, observed
    if kind == "openapi":
        rows = list(specification(doc))
        valid(
            len({x["external_id"] for x in rows}) == len(rows),
            "Внешний ID повторяется в снимке",
        )
        return kind, doc, rows, observed
    elif kind in ("github", "gitlab"):
        rows = repository(feed, doc)
    elif kind in ("1c", "excel"):
        rows = list(inventory(feed, doc))
    else:
        rows = list(infrastructure(feed, doc))
    valid(
        len({x["external_id"] for x in rows}) == len(rows),
        "Внешний ID повторяется в снимке",
    )
    return kind, {"evidence": rows}, rows, observed
