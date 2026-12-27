"""Measure server and two-tab revocation with a controlled loopback Jira fixture."""

import json
import os
import secrets
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socket import socket
from threading import Event, Thread

import httpx

if (
    os.environ.get("DB_NAME") != "ezarch_r11_acl_ui"
    or os.environ.get("DB_HOST") != "127.0.0.1"
):
    raise SystemExit("Use a new, dedicated ezarch_r11_acl_ui database")
fixture = Path("fixtures/feeds/jira.json").read_bytes()
revoked = Event()
token = secrets.token_urlsafe(24)


class Source(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        grant = (
            not revoked.is_set()
            and self.headers.get("Authorization") == "Bearer " + token
        )
        if not (grant and self.path.startswith("/rest/api/3/issue/EA-1?")):
            self.send_response(403)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(fixture)))
        self.end_headers()
        self.wfile.write(fixture)

    def do_POST(self):
        if self.path != "/test/revoke":
            self.send_error(404)
            return
        revoked.set()
        self.send_response(204)
        self.end_headers()


with ThreadingHTTPServer(("127.0.0.1", 0), Source) as source, socket() as listener:
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    app = f"http://127.0.0.1:{listener.getsockname()[1]}"
    service = f"http://127.0.0.1:{source.server_port}"
    Thread(target=source.serve_forever, daemon=True).start()
    env = {
        **os.environ,
        "EZ_DEMO": "1",
        "EZ_FEEDS": json.dumps(
            [
                {
                    "name": "labjira",
                    "kind": "jira",
                    "environment": "PROD",
                    "readers": ["analyst"],
                    "private_object_id": "9001",
                    "url": service + "/rest/api/3/issue/EA-1",
                }
            ]
        ),
        "EZ_FEED_READER_labjira_analyst": token,
    }
    api = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "apps.api.main:app",
            "--fd",
            str(listener.fileno()),
            "--no-access-log",
            "--log-level",
            "warning",
        ],
        pass_fds=(listener.fileno(),),
        env=env,
    )
    worker = subprocess.Popen([sys.executable, "-m", "apps.api.worker"], env=env)
    try:
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            try:
                if httpx.get(
                    app + "/api/v1/ready", timeout=3, trust_env=False
                ).is_success:
                    break
            except httpx.HTTPError:
                time.sleep(0.5)
        else:
            raise TimeoutError("API not ready")
        # Browser creates the organization and operates the test source.
        subprocess.run(
            ["node", "scripts/r11-acl-ui.mjs", app, service], check=True, timeout=180
        )
    finally:
        worker.terminate()
        api.terminate()
        for proc in (worker, api):
            try:
                proc.wait(timeout=75)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
        source.shutdown()
