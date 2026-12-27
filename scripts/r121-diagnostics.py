"""Measure the local inference path without sending any registry data."""

import json
import sys
import time

import httpx


def probe(port, structured):
    start = time.monotonic()
    record = {"port": port, "structured": structured}
    payload = {
        "model": "qwen3",
        "temperature": 0,
        "max_tokens": 48,
        "stream": True,
        "stream_options": {"include_usage": True},
        "messages": [
            {
                "role": "user",
                "content": "Выбери функцию trace_field для атрибута purchasePrice. Верни JSON с полями tool и query.",
            }
        ],
    }
    if structured:
        payload["response_format"] = {
            "type": "json_schema",
            "json_schema": {
                "name": "command",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "tool": {"type": "string", "enum": ["trace_field"]},
                        "query": {"type": "string", "enum": ["purchasePrice"]},
                    },
                    "required": ["tool", "query"],
                    "additionalProperties": False,
                },
            },
        }
    try:
        pieces = []
        with httpx.stream(
            "POST",
            f"http://127.0.0.1:{port}/v1/chat/completions",
            json=payload,
            trust_env=False,
            timeout=45,
        ) as response:
            record.update(
                status=response.status_code,
                headers_ms=round((time.monotonic() - start) * 1000),
            )
            response.raise_for_status()
            for line in response.iter_lines():
                if not line.startswith("data: ") or line.endswith("[DONE]"):
                    continue
                message = json.loads(line[6:])
                if message.get("usage"):
                    record["tokens"] = message["usage"]
                if message.get("timings"):
                    record["timings"] = message["timings"]
                for choice in message["choices"]:
                    value = choice.get("delta", {}).get("content")
                    if value:
                        record.setdefault(
                            "first_token_ms", round((time.monotonic() - start) * 1000)
                        )
                        pieces.append(value)
        record["valid"] = json.loads("".join(pieces)) == {
            "tool": "trace_field",
            "query": "purchasePrice",
        }
    except (httpx.HTTPError, ValueError, KeyError) as error:
        record["error"] = type(error).__name__
    record["elapsed_ms"] = round((time.monotonic() - start) * 1000)
    print(json.dumps(record), flush=True)


if __name__ == "__main__":
    for port in sys.argv[1:]:
        for structured in (False, True):
            probe(int(port), structured)
