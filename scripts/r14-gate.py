"""Private acceptance launcher: no test routes, credentials, or switches in the product."""

import os
import sys
import time
from pathlib import Path

import uvicorn

from apps.api import identity, worker
from apps.api.main import app

root = Path(os.environ["R13_PRIVATE"])
assert root.samefile(Path.cwd()) and os.environ["DB_NAME"] in (
    "ezarch_test_path",
    "ezarch_test_verified",
)
assert identity.LOCAL and os.environ["DB_HOST"] == "127.0.0.1"
assert os.environ["EZ_ORIGIN"] == "http://127.0.0.1:" + os.environ["R13_TEST_PORT"]


def wait_at(name):
    if not (root / "armed").exists():
        return
    (root / name).touch()
    deadline = time.monotonic() + 65
    while not (root / "released").exists():
        if time.monotonic() > deadline:
            raise TimeoutError("Isolated barrier release timed out")
        time.sleep(0.03)


if sys.argv[1] == "api":
    original = identity.confirm_delivery

    async def hold(request, response):
        from starlette.concurrency import run_in_threadpool

        if response.status_code == 200:
            if request.url.path.startswith("/api/v1/downloads/"):
                await run_in_threadpool(wait_at, "download")
            elif request.url.path == "/api/v1/portfolio/export":
                await run_in_threadpool(wait_at, "export")
        return await original(request, response)

    identity.confirm_delivery = hold
    uvicorn.run(
        app, host="127.0.0.1", port=int(os.environ["R13_TEST_PORT"]), access_log=False
    )
elif sys.argv[1] == "worker":
    process = worker.process

    def hold_job(item):
        result = process(item)
        if item["kind"] == "assistant" and result.get("facts"):
            wait_at("assistant")
        return result

    worker.process = hold_job
    worker.serve()
else:
    raise RuntimeError("Unknown process")
