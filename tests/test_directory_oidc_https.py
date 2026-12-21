"""Loopback HTTPS identity provider. No network monkeypatch, production IDs or shared secrets."""

import base64
import hashlib
import ipaddress
import json
import secrets
import ssl
import time
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from joserfc import jwt
from joserfc.jwk import RSAKey

from apps.api import identity
from apps.api.core import tx


def trusted_localhost(tmp):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Test provider")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(minutes=20))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            ),
            critical=False,
        )
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    public = Path(tmp) / "test.pem"
    private = Path(tmp) / "local.key"
    public.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    private.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(public, private)
    return public, server


def test_local_oidc_over_https(monkeypatch):
    subject = "synthetic-subject"
    code = secrets.token_urlsafe(20)
    client_secret = secrets.token_urlsafe(30)
    key = RSAKey.generate_key(parameters={"kid": "fixture"})
    origin = "https://ezarch.test"
    auth = {}
    observed = []

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def respond(self, body):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def do_GET(self):
            path = urlsplit(self.path)
            observed.append(path.path)
            if path.path == "/.well-known/openid-configuration":
                self.respond(
                    {
                        "issuer": issuer,
                        "authorization_endpoint": issuer + "/authorize",
                        "token_endpoint": issuer + "/token",
                        "jwks_uri": issuer + "/keys",
                        "id_token_signing_alg_values_supported": ["RS256"],
                    }
                )
            elif path.path == "/keys":
                self.respond({"keys": [key.as_dict(private=False)]})
            elif path.path == "/authorize":
                auth.update(parse_qs(path.query))
                assert auth["code_challenge_method"] == ["S256"] and auth[
                    "redirect_uri"
                ] == [origin + "/auth/callback"]
                self.send_response(302)
                self.send_header(
                    "Location",
                    origin
                    + "/auth/callback?"
                    + urlencode({"state": auth["state"][0], "code": code}),
                )
                self.end_headers()
            else:
                self.send_error(404)

        def do_POST(self):
            observed.append(self.path)
            assert self.path == "/token" and auth
            expected = (
                "Basic "
                + base64.b64encode(("ezarch:" + client_secret).encode()).decode()
            )
            assert secrets.compare_digest(self.headers["Authorization"], expected)
            params = parse_qs(
                self.rfile.read(int(self.headers["Content-Length"])).decode()
            )
            assert params["code"] == [code]
            challenge = (
                base64.urlsafe_b64encode(
                    hashlib.sha256(params["code_verifier"][0].encode()).digest()
                )
                .decode()
                .rstrip("=")
            )
            assert challenge == auth["code_challenge"][0]
            now = int(time.time())
            claims = {
                "iss": issuer,
                "sub": subject,
                "aud": "ezarch",
                "nonce": auth["nonce"][0],
                "iat": now,
                "exp": now + 120,
            }
            self.respond(
                {
                    "id_token": jwt.encode(
                        {"alg": "RS256", "kid": "fixture"}, claims, key
                    ),
                    "access_token": secrets.token_urlsafe(18),
                    "token_type": "Bearer",
                }
            )

    with (
        TemporaryDirectory() as tmp,
        ThreadingHTTPServer(("127.0.0.1", 0), Provider) as server,
    ):
        issuer = f"https://127.0.0.1:{server.server_port}"
        ca, ctx = trusted_localhost(tmp)
        server.socket = ctx.wrap_socket(server.socket, server_side=True)
        monkeypatch.setattr(identity, "DEMO", False)
        for k, v in {
            "OIDC_ISSUER": issuer,
            "EZ_ORIGIN": origin,
            "OIDC_CLIENT_ID": "ezarch",
            "OIDC_CLIENT_SECRET": client_secret,
            "SESSION_SECRET": secrets.token_urlsafe(40),
            "SSL_CERT_FILE": str(ca),
            "NO_PROXY": "127.0.0.1",
        }.items():
            monkeypatch.setenv(k, v)
        app = FastAPI()
        identity.register(app)
        with tx() as c:
            c.execute(
                "insert into principals(issuer,subject,role) values(%s,%s,'sender')",
                (issuer, subject),
            )
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            with TestClient(app, base_url=origin, follow_redirects=False) as client:
                start = client.get("/auth/login")
                assert start.status_code in (302, 307)
                redirect = httpx.get(
                    start.headers["location"],
                    verify=ssl.create_default_context(cafile=str(ca)),
                    trust_env=False,
                )
                assert redirect.status_code == 302
                callback = client.get(redirect.headers["location"])
                assert callback.status_code == 303
                active = client.get("/auth/session")
                assert active.json()["role"] == "sender"
                assert observed == [
                    "/.well-known/openid-configuration",
                    "/authorize",
                    "/token",
                    "/keys",
                ]
                assert (
                    client.post(
                        "/auth/logout",
                        headers={"Origin": origin, "X-CSRF": active.json()["csrf"]},
                    ).status_code
                    == 204
                )
                assert client.get("/auth/session").status_code == 401
        finally:
            server.shutdown()
