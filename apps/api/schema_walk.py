"""Bounded JSON Schema/OpenAPI object projection. Never resolves a network URI."""

import json
from urllib.parse import unquote

from .core import require

MAX_STEPS = 15000
MAX_FIELDS = 5000
MAX_DEPTH = 32
SCALARS = ("number", "integer", "string", "boolean")
COMBINATORS = {
    "anyOf",
    "oneOf",
    "allOf",
    "not",
    "if",
    "then",
    "else",
    "$dynamicRef",
    "patternProperties",
    "unevaluatedProperties",
    "dependentSchemas",
    "contains",
    "prefixItems",
}
ANNOTATIONS = {
    "title",
    "description",
    "example",
    "examples",
    "default",
    "deprecated",
    "readOnly",
    "writeOnly",
    "$comment",
}


def project_schema(text, component="", direction="conservative"):
    def unique(items):
        data = dict(items)
        require(len(items) == len(data), "В схеме повторяются ключи", 422)
        return data

    def reject_constant(value):
        raise ValueError(value)

    require(len(text.encode()) <= 1048576, "Размер файла превышает 1 МБ", 413)
    try:
        root = json.loads(
            text, object_pairs_hook=unique, parse_constant=reject_constant
        )
    except (ValueError, RecursionError):
        require(False, "Проверьте синтаксис JSON", 422)
    require(isinstance(root, dict), "Укажите объект JSON Schema", 422)
    schema = root
    if "openapi" in root:
        components = root.get("components")
        schemas = components.get("schemas") if isinstance(components, dict) else None
        require(
            isinstance(schemas, dict) and component in schemas,
            "Укажите имя схемы из components.schemas",
            422,
        )
        schema = schemas[component]

    fields = []
    unknown = []
    blocked = []
    seen = set()
    steps = 0
    size = 0

    def unresolved(path, reason):
        blocked.append(path)
        if len(unknown) < 60:
            unknown.append({"path": path or "$", "reason": reason})

    def pointer(ref):
        require(
            isinstance(ref, str) and (ref == "#" or ref.startswith("#/")),
            "Внешние ссылки не загружаются. Включите описание в файл.",
            422,
        )
        target = root
        for key in unquote(ref[1:]).split("/")[1:]:
            key = key.replace("~1", "/").replace("~0", "~")
            if isinstance(target, dict):
                target = target.get(key)
            elif (
                isinstance(target, list)
                and key.isascii()
                and key.isdecimal()
                and len(key) < 8
                and int(key) < len(target)
            ):
                target = target[int(key)]
            else:
                return None
        return target

    def walk(node, path, required, parents, depth):
        nonlocal steps, size
        steps += 1
        require(
            steps <= MAX_STEPS and len(fields) < MAX_FIELDS + 1,
            "Схема слишком велика. Выберите более узкий компонент.",
            422,
        )
        if depth > MAX_DEPTH or len(path) > 512:
            return unresolved(path, "Достигнут предел глубины или длины пути")
        if not isinstance(node, dict):
            return unresolved(path, "Нет описания типа")
        if id(node) in parents:
            return unresolved(path, "Циклическая ссылка")
        parents = parents | {id(node)}
        if "$ref" in node:
            target = pointer(node["$ref"])
            if set(node) - ANNOTATIONS - {"$ref"}:
                return unresolved(path, "Ссылка содержит дополнительные ограничения")
            if target is None:
                return unresolved(path, "Локальная ссылка не найдена")
            return walk(target, path, required, parents, depth + 1)
        if set(node) & COMBINATORS:
            return unresolved(path, "Составная схема требует проверки")
        if (
            direction == "request"
            and node.get("readOnly") is True
            or direction == "response"
            and node.get("writeOnly") is True
        ):
            return
        kind = node.get(
            "type",
            "object" if "properties" in node else "array" if "items" in node else None,
        )
        nullable = node.get("nullable", False)
        if isinstance(kind, list):
            if len(kind) != 2 or "null" not in kind:
                return unresolved(path, "Допускается несколько типов")
            kind = next((x for x in kind if x != "null"), None)
            nullable = True
        if kind not in (*SCALARS, "object", "array"):
            return unresolved(path, "Неизвестный тип")
        require(isinstance(nullable, bool), "Проверьте признак nullable", 422)
        if not path and kind in SCALARS:
            require(False, "Нужна объектная схема или массив", 422)
        unhandled = (
            set(node)
            - ANNOTATIONS
            - {
                "type",
                "nullable",
                "properties",
                "required",
                "items",
                "enum",
                "$defs",
                "definitions",
                "$schema",
            }
        )
        if unhandled:
            unresolved(path, "Есть ограничения вне проверяемого набора")
        if path:
            require(
                path not in seen and len(fields) < MAX_FIELDS,
                "Совпали пути или превышено 5 000 полей",
                422,
            )
            seen.add(path)
            item = {
                "path": path,
                "type": kind,
                "required": required,
                "nullable": nullable,
            }
            if "enum" in node:
                values = node["enum"]
                require(
                    isinstance(values, list)
                    and 0 < len(values) <= 500
                    and all(
                        v is None or type(v) in (str, int, float, bool) for v in values
                    ),
                    "Проверьте список enum",
                    422,
                )
                size += len(json.dumps(values))
                require(size <= 2_000_000, "Слишком много повторов перечислений", 422)
                item["enum"] = values
            fields.append(item)
        if kind == "object":
            props = node.get("properties")
            if not isinstance(props, dict):
                return unresolved(path, "Свойства объекта не описаны")
            req = node.get("required", [])
            require(
                isinstance(req, list)
                and all(isinstance(k, str) and k in props for k in req),
                "Проверьте required и имена свойств",
                422,
            )
            req = set(req)
            for name, p in props.items():
                require(
                    0 < len(name) <= 256 and "\x00" not in name,
                    "Проверьте названия полей",
                    422,
                )
                walk(
                    p,
                    (path + "." if path else "") + name,
                    name in req,
                    parents,
                    depth + 1,
                )
        if kind == "array":
            walk(node.get("items"), path + "[]", False, parents, depth + 1)

    walk(schema, "", False, set(), 0)
    require(
        fields
        or not blocked
        or unknown[0]["reason"] not in ("Неизвестный тип", "Нет описания типа"),
        "Не указаны типы полей",
        422,
    )
    return fields, unknown, blocked
