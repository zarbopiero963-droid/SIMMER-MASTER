"""Offline U-98-INSTALL gateway acceptance, no real provider or issuer."""
import asyncio
import importlib.util
import json
from pathlib import Path
import tempfile
import shutil
import socket
import ssl
import subprocess
import time
import unittest
from unittest.mock import patch

import httpx

OPS = Path(__file__).resolve().parents[1] / "ops/mcp-vps"
SPEC = importlib.util.spec_from_file_location("vps_gateway", OPS / "gateway.py")
gateway = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gateway)


class VpsInstall(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = json.loads((OPS / "oauth.example.json").read_text())
        self.path = self.root / "oauth.json"
        self.path.write_text(json.dumps(self.config))
        self.secret = self.root / "introspection-secret"
        self.secret.write_text("test-only-introspection-value")
        self.secret.chmod(0o600)

    def test_systemd_acl_mask_only_in_root_managed_directory(self):
        from types import SimpleNamespace
        def info(mode, uid=0, gid=0):
            return SimpleNamespace(st_mode=mode, st_uid=uid, st_gid=gid)

        self.assertTrue(gateway._private_credential(info(0o100440), info(0o040550)))
        for file_info, folder in (
            (info(0o100440, uid=1000), info(0o040550)),
            (info(0o100440, gid=1000), info(0o040550)),
            (info(0o100440), info(0o040550, uid=1000)),
            (info(0o100440), info(0o040551)),
            (info(0o100440), info(0o040570)),
            (info(0o100444), info(0o040550)),
        ):
            self.assertFalse(gateway._private_credential(file_info, folder))

    def test_explicit_config_required_without_fallback(self):
        self.secret.chmod(0o644)
        with self.assertRaises(ValueError):
            gateway.build(self.path, self.root)
        self.secret.chmod(0o600)
        self.path.write_text(json.dumps({**self.config, "resource": "http://mcp.example.test/mcp"}))
        with self.assertRaises(ValueError):
            gateway.build(self.path, self.root)

    def test_secret_framing_rejects_truncated_suffix(self):
        # A maximum-length secret may have one final newline, but no
        # additional content. Never accept a prefix of a longer file.
        cases = (
            (b"A" * 4096, True),
            (b"A" * 4096 + b"\n", True),
            (b"A" * 4096 + b"\nX", False),
            (b"A" * 4096 + b"\n\n", False),
            (b"A" * 4097, False),
        )
        with patch.object(gateway, "HTTPSIntrospection") as verifier, \
                patch.object(gateway, "OAuthGrant"), \
                patch.object(gateway, "application") as application:
            for index, (payload, valid) in enumerate(cases):
                with self.subTest(case=index):
                    self.secret.write_bytes(payload)
                    verifier.reset_mock()
                    application.reset_mock()
                    if valid:
                        gateway.build(self.path, self.root)
                        verifier.assert_called_once_with(
                            self.config["introspection_url"],
                            self.config["client_id"], "A" * 4096,
                        )
                        application.assert_called_once()
                    else:
                        with self.assertRaisesRegex(gateway.StartupError, "^CREDENTIAL_FORMAT$"):
                            gateway.build(self.path, self.root)
                        verifier.assert_not_called()
                        application.assert_not_called()

    def test_real_gateway_protected_metadata_and_health_scope(self):
        cfg = self.config
        async def introspect(_self, token):
            return dict(active=True, iss=cfg["issuer"], sub=cfg["subject"],
                        aud=cfg["resource"] if token == b"ok" else "https://wrong.example/mcp",
                        exp=int(time.time()) + 60, scope="simmer:read")

        async def run():
            from hard.test_pr16_http import running
            def factory(port):
                with patch.object(gateway, "PORT", port):
                    return gateway.build(self.path, self.root)
            with patch.object(gateway.HTTPSIntrospection, "__call__", introspect):
                async with running(factory) as base, httpx.AsyncClient(
                    base_url=base, trust_env=False,
                ) as client:
                    meta = await client.get("/.well-known/oauth-protected-resource/mcp")
                    self.assertEqual(meta.json()["resource"], cfg["resource"])
                    body = dict(jsonrpc="2.0", id=1, method="tools/list", params={})
                    accept = {"Accept": "application/json, text/event-stream"}
                    for token in ("bad", None):
                        h = {**accept, **({"Authorization": f"Bearer {token}"} if token else {})}
                        result = await client.post("/mcp", headers=h, json=body)
                        self.assertEqual(result.status_code, 401)
                        self.assertNotIn(self.secret.read_text(), result.text)
                    result = await client.post("/mcp", headers={**accept, "Authorization": "Bearer ok"}, json=body)
                    self.assertEqual(result.status_code, 200)
                    self.assertEqual([x["name"] for x in result.json()["result"]["tools"]], ["sm_capabilities"])
        asyncio.run(run())

    @unittest.skipUnless(shutil.which("nginx") and shutil.which("openssl"), "requires nginx/openssl target")
    def test_https_proxy_validated_certificate_and_restart(self):
        async def run():
            from hard.test_pr16_http import running
            def factory(port):
                with patch.object(gateway, "PORT", port):
                    return gateway.build(self.path, self.root)

            root = self.root
            cert, key = root / "cert.pem", root / "key.pem"
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                            "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
                            "-out", str(cert), "-keyout", str(key)], check=True, capture_output=True)
            ctx = ssl.create_default_context(cafile=str(cert))
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                tls_port = sock.getsockname()[1]
            for _ in range(2):
                async with running(factory) as upstream:
                    cfg = (OPS / "nginx-mcp.conf.example").read_text().replace(
                        "listen 443 ssl;", f"listen 127.0.0.1:{tls_port} ssl;"
                    ).replace("mcp.example.test", "127.0.0.1").replace(
                        "/etc/simmer-mcp/tls/fullchain.pem", str(cert)
                    ).replace("/etc/simmer-mcp/tls/key.pem", str(key)).replace(
                        "proxy_pass http://127.0.0.1:8765;", f"proxy_pass {upstream};"
                    ).replace("127.0.0.1:8765;", f'{upstream.removeprefix("http://")};')
                    (root / "nginx.conf").write_text(
                        f"pid {root}/nginx.pid;\nerror_log stderr emerg;\n"
                        f"events {{}}\nhttp {{ client_body_temp_path {root}/body; "
                        f"proxy_temp_path {root}/proxy; fastcgi_temp_path {root}/fastcgi; "
                        f"uwsgi_temp_path {root}/uwsgi; scgi_temp_path {root}/scgi; {cfg}}}\n"
                    )
                    command = ["nginx", "-p", str(root), "-c", str(root / "nginx.conf")]
                    subprocess.run([*command, "-t"], check=True, capture_output=True)
                    proc = subprocess.Popen([*command, "-g", "daemon off;"], stdout=subprocess.DEVNULL,
                                            stderr=subprocess.DEVNULL)
                    try:
                        async with httpx.AsyncClient(base_url=f"https://127.0.0.1:{tls_port}", verify=ctx,
                                                     trust_env=False) as client:
                            for n in range(40):
                                try:
                                    response = await client.get("/.well-known/oauth-protected-resource/mcp")
                                except httpx.ConnectError:
                                    if n == 39:
                                        raise
                                    await asyncio.sleep(.05)
                                else:
                                    break
                            self.assertEqual(response.status_code, 200)
                            self.assertEqual(response.json()["resource"], self.config["resource"])
                            self.assertEqual((await client.post("/mcp")).status_code, 401)
                            self.assertEqual((await client.post("/mcp", headers={
                                "Origin": "https://denied.example"})).status_code, 403)
                    finally:
                        proc.terminate()
                        proc.wait(timeout=5)
        asyncio.run(run())
