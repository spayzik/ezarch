"""Read a bounded resource at an operator-selected URL. Cursors never change the address."""

import json
import os
import re
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import yaml
from fastapi import HTTPException

from .core import require

LIMIT = 500000
MAX_PAGES = 10


def decode(raw, allow_yaml=False):
    require(len(raw) <= LIMIT, "Файл больше 500 КБ", 413)
    try:
        try:
            doc = json.loads(raw)
        except json.JSONDecodeError:
            if not allow_yaml:
                raise
            for token in yaml.scan(raw):
                require(
                    not isinstance(
                        token,
                        (
                            yaml.tokens.AliasToken,
                            yaml.tokens.AnchorToken,
                            yaml.tokens.TagToken,
                        ),
                    ),
                    "YAML со ссылками или тегами не поддерживается",
                    422,
                )
            doc = yaml.safe_load(raw)
        require(isinstance(doc, dict), "Ожидался объект JSON или YAML", 422)
        return doc
    except (ValueError, TypeError, yaml.YAMLError, RecursionError) as err:
        raise HTTPException(422, "Проверьте структуру файла") from err


def parameters(feed):
    if feed.kind in ("github", "gitlab"):
        return {"ref": feed.revision}
    if feed.kind == "prometheus":
        return {"query": 'ezarch_calls_5m{environment="' + feed.environment + '"}'}
    if feed.kind == "jira":
        return {"fields": "updated"}
    if feed.kind == "confluence":
        return {"expand": "version"}
    return {}


def page_cursor(kind, data):
    if kind == "kubernetes":
        return "items", "continue", data.get("metadata", {}).get("continue")
    if kind == "gateway":
        require(
            not data.get("next") or data.get("offset"),
            "Отсутствует маркер следующей страницы",
            422,
        )
        return "data", "offset", data.get("offset")
    if kind == "kafka":
        nxt = data.get("metadata", {}).get("next")
        if nxt:
            tokens = parse_qs(urlsplit(nxt).query).get("page_token")
            require(tokens and len(tokens) == 1, "Нет токена страницы топиков", 422)
            return "data", "page_token", tokens[0]
        return "data", "page_token", None
    return None, None, None


def read_http(feed, *, reader_token=None):
    headers = {"Accept-Encoding": "identity"}
    token = (
        reader_token
        if reader_token is not None
        else os.getenv("EZ_FEED_TOKEN_" + feed.name)
    )
    if token:
        headers["Authorization"] = "Bearer " + token
    params = parameters(feed)
    deadline = time.monotonic() + 10
    size = 0
    visited = set()
    merged = None
    for _ in range(MAX_PAGES):
        require(time.monotonic() < deadline, "Исчерпано время чтения", 408)
        with httpx.stream(
            "GET",
            feed.url,
            params=params,
            headers=headers,
            timeout=4,
            trust_env=False,
            follow_redirects=False,
        ) as response:
            if 300 <= response.status_code < 500 and response.status_code not in (
                408,
                429,
            ):
                raise HTTPException(
                    422, f"Источник отклонил опрос · HTTP {response.status_code}"
                )
            response.raise_for_status()
            require(
                response.status_code == 200
                and response.headers.get("content-encoding", "identity") == "identity"
                and "content-range" not in response.headers,
                "Неполное чтение",
                422,
            )
            require(not response.links.get("next"), "Неподдерживаемая пагинация", 422)
            raw = bytearray()
            for block in response.iter_raw():
                if time.monotonic() > deadline:
                    raise TimeoutError
                size += len(block)
                require(size <= LIMIT, "Превышен лимит 500 КБ на все страницы", 413)
                raw.extend(block)
        if feed.kind in ("excel", "excel-actual"):
            return {"workbook": bytes(raw)}
        data = decode(raw, allow_yaml=feed.kind == "openapi")
        require(
            data.get("complete", True) is True
            and not data.get("partial")
            and not data.get("truncated")
            and not data.get("has_more")
            and not data.get("@odata.nextLink")
            and not data.get("nextPageToken"),
            "Неполный снимок",
            422,
        )
        require(
            data.get("environment", feed.environment) == feed.environment,
            "Неверное окружение",
            422,
        )
        column, key, cursor = page_cursor(feed.kind, data)
        if merged is None:
            merged = data
        else:
            require(
                column
                and isinstance(data.get(column), list)
                and isinstance(merged.get(column), list),
                "Неверное продолжение снимка",
                422,
            )
            require(
                data.get("kind") == merged.get("kind"), "Изменился формат страницы", 422
            )
            if feed.kind == "kubernetes":
                require(
                    merged["metadata"]["resourceVersion"]
                    == data["metadata"]["resourceVersion"],
                    "Изменилась ревизия Kubernetes",
                    409,
                )
            merged[column].extend(data[column])
        if not cursor:
            if key:
                if feed.kind == "kubernetes":
                    merged["metadata"].pop("continue", None)
                if feed.kind == "gateway":
                    merged.pop("offset", None)
                    merged.pop("next", None)
            if feed.kind == "kafka":
                merged.get("metadata", {}).pop("next", None)
            return merged
        require(
            isinstance(cursor, str)
            and cursor not in visited
            and 0 < len(cursor) <= 2048
            and not re.search(r"[\r\n]", cursor),
            "Некорректный маркер страницы",
            422,
        )
        visited.add(cursor)
        params[key] = cursor
    raise HTTPException(413, "Больше десяти страниц. Разделите выгрузку")
