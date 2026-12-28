"""Owner sign-in rebuilt from the sealed baseline: synthetic identity, no issuer, no network."""
import base64
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from simmer_master.ops import owner_auth, product_setup as setup

AAD = b"SIMMER-MASTER-OWNER-BASELINE-V1"
ISSUER = "https://mcp.example.test"
SUBJECT = "7b1d1b1e-1111-4222-8333-944455556666"
HASH = "$argon2id$v=19$m=65536,t=3,p=4$" + "A" * 22 + "$" + "B" * 43
SEED = base64.b64encode(b"JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP").decode()
EXPORT = f"""# yaml-language-server: $schema=https://www.authelia.com/schemas/v4.40/json-schema/export.totp.json

totp_configurations:
    - created_at: 2026-12-22T22:59:26.802288211Z
      last_used_at: null
      username: synthetic
      issuer: Authelia
      algorithm: SHA1
      digits: 6
      period: 30
      secret: {SEED}
"""
CLIENTS = {"client-one": "https://one.example.org/callback", "client-two": "https://two.example.org/api/callback"}
PRIVATE = (HASH, SEED, SUBJECT, ISSUER, "synthetic", "one.example.org")


def content(**changes):
    identity = {"clients": CLIENTS, "issuer": ISSUER, "policy": "TORONTO_CATALOG_ONLY", "resource": ISSUER + "/mcp",
                "scope": ["openid", "offline_access", "toronto:catalog:read", "toronto:market:read"],
                "username": "synthetic"}
    value = {"identity": identity, "password_hash": HASH, "subject": SUBJECT,
             "totp_export": EXPORT, "totp_uri_sha256": "0" * 64}
    for name, change in changes.items():
        (identity if name in identity else value)[name] = change
    value["totp_export"] = base64.b64encode(value["totp_export"].encode()).decode()
    return value


class OwnerAuthTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.root.chmod(0o700)
        self.baseline = self.root / "baseline"
        self.baseline.mkdir(0o700)
        self.seal(content())

    def put(self, name, raw):
        (self.baseline / name).write_bytes(raw)
        (self.baseline / name).chmod(0o600)

    def seal(self, value, *, aad=AAD):
        raw = value if type(value) is bytes else json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
        self.put("local-key.bin", b"k" * 32)
        self.put("baseline.aesgcm", b"n" * 12 + AESGCM(b"k" * 32).encrypt(b"n" * 12, raw, aad))
        self.put("COMPLETE", b"v1\n")

    def refused(self, code):
        with self.assertRaises(setup.SetupError) as caught:
            owner_auth.open_baseline(self.baseline)
        self.assertEqual(str(caught.exception), code)

    def stage(self, name="stage", **ports):
        target = self.root / name
        owner_auth.stage(self.baseline, target, **({"issuer_port": 19091, "resource_port": 18761} | ports))
        return target

    def test_the_same_identity_with_new_service_secrets(self):
        before = {path.name: (path.read_bytes(), path.stat().st_mtime_ns) for path in self.baseline.iterdir()}
        first, second = self.stage("first"), self.stage("second")
        self.assertEqual({path.name: (path.read_bytes(), path.stat().st_mtime_ns) for path in self.baseline.iterdir()}, before)
        load = lambda root, name: json.loads((root / name).read_text())
        for root in (first, second):
            self.assertEqual((root / "issuer/totp.yml").read_text(), EXPORT)
            self.assertEqual(load(root, "issuer/users.yml")["users"]["synthetic"]["password"], HASH)
            self.assertEqual(load(root, "issuer/identifiers.yml")["identifiers"], [
                {"service": "openid", "sector_id": "", "username": "synthetic", "identifier": SUBJECT}])
            config, secret = setup.load_config(root / "resource")
            self.assertEqual((config.profile, config.port, config.issuer, config.resource, config.subject, config.read_env_path),
                             (setup.CATALOG, 18761, ISSUER, ISSUER + "/mcp", SUBJECT, None))
            self.assertEqual(config.introspection_url, ISSUER + "/api/oidc/introspection")
            oidc = load(root, "issuer/configuration.yml")["identity_providers"]["oidc"]
            service = oidc["clients"][-1]
            self.assertEqual(service["client_id"], config.introspection_client_id)
            _, kind, rounds, salt, digest = service["client_secret"].split("$")
            plain = lambda text: base64.b64decode(text.replace(".", "+") + "=" * (-len(text) % 4))
            self.assertEqual((kind, plain(digest)), ("pbkdf2-sha512", hashlib.pbkdf2_hmac(
                "sha512", secret.encode(), plain(salt), int(rounds))))
            self.assertEqual((root / "COMPLETE").read_bytes(), b"v1\n")
            for path in (root, *root.rglob("*")):
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700 if path.is_dir() else 0o600)
        self.assertNotEqual(*((root / "resource/introspection-secret").read_bytes() for root in (first, second)))
        old, new = (load(root, "issuer/configuration.yml") for root in (first, second))
        for pick in (lambda c: c["session"]["secret"], lambda c: c["storage"]["encryption_key"],
                     lambda c: c["identity_providers"]["oidc"]["hmac_secret"],
                     lambda c: c["identity_providers"]["oidc"]["jwks"][0]["key"],
                     lambda c: c["identity_providers"]["oidc"]["clients"][-1]["client_secret"]):
            self.assertNotEqual(pick(old), pick(new))
            self.assertGreaterEqual(len(pick(new)), 64)

    def test_the_service_secret_digest_uses_the_issuer_alphabet(self):
        with patch.object(owner_auth.secrets, "token_bytes", return_value=b"\xfb" * 16):
            digest = owner_auth._digest("secret")
        self.assertTrue(digest.startswith("$pbkdf2-sha512$310000$./v7"), digest)
        self.assertRegex(digest, r"\A[$a-z0-9-]+\$[A-Za-z0-9./]{22}\$[A-Za-z0-9./]{86}\Z")

    def test_the_issuer_is_closed(self):
        config = json.loads((self.stage() / "issuer/configuration.yml").read_text())
        self.assertEqual(config["server"], {"address": "tcp://127.0.0.1:19091"})
        self.assertEqual(config["access_control"], {"default_policy": "two_factor"})
        backend = config["authentication_backend"]
        self.assertTrue(backend["password_reset"]["disable"] and backend["password_change"]["disable"])
        self.assertEqual(config["session"]["cookies"], [{"domain": "mcp.example.test", "authelia_url": ISSUER}])
        oidc = config["identity_providers"]["oidc"]
        self.assertEqual(oidc["enforce_pkce"], "always")
        self.assertEqual(oidc["authorization_policies"], {"owner": {"default_policy": "deny", "rules": [
            {"policy": "two_factor", "subject": "user:synthetic"}]}})
        *public, service = oidc["clients"]
        self.assertEqual({client["client_id"]: client["redirect_uris"] for client in public},
                         {name: [uri] for name, uri in CLIENTS.items()})
        for client in public:
            self.assertEqual((client["public"], client["require_pkce"], client["pkce_challenge_method"], client["audience"],
                              client["authorization_policy"], client["consent_mode"], client["grant_types"], client["scopes"]),
                             (True, True, "S256", [ISSUER + "/mcp"], "owner", "explicit",
                              ["authorization_code", "refresh_token"], content()["identity"]["scope"]))
            self.assertEqual((client["response_types"], client["token_endpoint_auth_method"]), (["code"], "none"))
        self.assertEqual((service["public"], service["scopes"], service["redirect_uris"], service["response_types"],
                          service["grant_types"], service["introspection_endpoint_auth_method"]),
                         (False, [], [], [], ["client_credentials"], "client_secret_basic"))
        self.assertEqual(config["webauthn"], {"disable": True})
        self.assertEqual(serialization.load_pem_private_key(oidc["jwks"][0]["key"].encode(), None).key_size, 2048)

    def test_the_whole_issuer_configuration(self):
        root = self.stage()
        config = json.loads((root / "issuer/configuration.yml").read_text())
        oidc, resource = config["identity_providers"]["oidc"], ISSUER + "/mcp"
        hidden = [config["session"].pop("secret"), config["storage"].pop("encryption_key"), oidc.pop("hmac_secret"),
                  oidc["jwks"][0].pop("key"), oidc["clients"][-1].pop("client_secret"),
                  (root / "resource/introspection-secret").read_text().strip()]
        self.assertEqual(len(set(hidden)), 6)
        self.assertTrue(all(len(secret) >= 64 for secret in hidden))
        client = lambda name: {
            "client_id": name, "client_name": name, "public": True, "redirect_uris": [CLIENTS[name]], "audience": [resource],
            "scopes": ["openid", "offline_access", "toronto:catalog:read", "toronto:market:read"],
            "authorization_policy": "owner", "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"], "require_pkce": True, "pkce_challenge_method": "S256",
            "token_endpoint_auth_method": "none", "consent_mode": "explicit"}
        self.assertEqual(config, {
            "server": {"address": "tcp://127.0.0.1:19091"}, "log": {"level": "warn"},
            "telemetry": {"metrics": {"enabled": False}},
            "authentication_backend": {"password_reset": {"disable": True}, "password_change": {"disable": True},
                                       "file": {"path": str(root / "issuer/users.yml"), "watch": False}},
            "access_control": {"default_policy": "two_factor"},
            "session": {"cookies": [{"domain": "mcp.example.test", "authelia_url": ISSUER}]},
            "storage": {"local": {"path": str(root / "issuer/db.sqlite3")}},
            "notifier": {"disable_startup_check": True, "filesystem": {"filename": str(root / "issuer/notifications.txt")}},
            "webauthn": {"disable": True},
            "identity_providers": {"oidc": {
                "jwks": [{}], "enforce_pkce": "always",
                "scopes": {"toronto:catalog:read": {"claims": []}, "toronto:market:read": {"claims": []}},
                "authorization_policies": {"owner": {"default_policy": "deny", "rules": [
                    {"policy": "two_factor", "subject": "user:synthetic"}]}},
                "clients": [client("client-one"), client("client-two"), {
                    "client_id": "simmer-master-resource", "client_name": "simmer-master-resource", "public": False,
                    "redirect_uris": [], "scopes": [], "grant_types": ["client_credentials"], "response_types": [],
                    "authorization_policy": "one_factor", "introspection_endpoint_auth_method": "client_secret_basic"}]}}})
        self.assertEqual(json.loads((root / "issuer/users.yml").read_text()), {"users": {"synthetic": {
            "disabled": False, "displayname": "synthetic", "password": HASH}}})
        self.assertIs(json.loads((root / "resource/setup.json").read_text())["discovery"], True)

    def test_a_baseline_that_is_not_authentic_is_refused(self):
        sealed = (self.baseline / "baseline.aesgcm").read_bytes()
        for position in (0, 12, 200, len(sealed) - 1):
            with self.subTest(position=position):
                self.put("baseline.aesgcm", sealed[:position] + bytes([sealed[position] ^ 1]) + sealed[position + 1:])
                self.refused("BASELINE_NOT_AUTHENTIC")
        self.put("baseline.aesgcm", sealed[:-1])
        self.refused("BASELINE_NOT_AUTHENTIC")
        self.put("baseline.aesgcm", sealed)
        self.put("local-key.bin", b"x" * 32)
        self.refused("BASELINE_NOT_AUTHENTIC")
        self.seal(content(), aad=b"SIMMER-MASTER-OWNER-BASELINE-V2")
        self.refused("BASELINE_NOT_AUTHENTIC")

    def test_an_unfinished_or_exposed_baseline_is_refused(self):
        self.put("COMPLETE", b"v2\n")
        self.refused("BASELINE_LAYOUT")
        self.put("COMPLETE", b"v1\n")
        self.put("extra", b"x")
        self.refused("BASELINE_LAYOUT")
        (self.baseline / "extra").unlink()
        self.put("local-key.bin", b"k" * 31)
        self.refused("BASELINE_LAYOUT")
        self.put("local-key.bin", b"k" * 33)
        self.refused("FILE_SIZE")
        self.seal(content())
        (self.baseline / "local-key.bin").chmod(0o640)
        self.refused("FILE_NOT_PRIVATE")
        (self.baseline / "local-key.bin").chmod(0o600)
        self.baseline.chmod(0o750)
        self.refused("DIRECTORY_NOT_PRIVATE")
        self.baseline.chmod(0o700)
        (self.baseline / "COMPLETE").rename(self.root / "marker")
        self.refused("BASELINE_LAYOUT")
        (self.baseline / "COMPLETE").symlink_to(self.root / "marker")
        self.refused("BASELINE_UNAVAILABLE")

    def test_authentic_content_that_is_not_understood_is_refused(self):
        identity = content()["identity"]
        cases = [{"policy": "TORONTO_ACCOUNT"}, {"scope": identity["scope"] + ["toronto:orders:read"]},
                 {"scope": identity["scope"][:3]}, {"resource": ISSUER + "/mcp/account"},
                 {"resource": "https://other.example.test/mcp"}, {"issuer": "http://mcp.example.test"},
                 {"issuer": ISSUER + "/", "resource": ISSUER + "//mcp"},
                 {"issuer": ISSUER + ":8443", "resource": ISSUER + ":8443/mcp"}, {"username": "Not A User", "totp_export": EXPORT.replace("synthetic", "Not A User")},
                 {"username": "another"}, {"password_hash": "$plaintext$secret"}, {"password_hash": HASH + "\n"},
                 {"subject": SUBJECT.replace("-4", "-1")}, {"subject": None}, {"clients": {}}, {"clients": []},
                 {"clients": {"one": "http://one.example.org/callback"}}, {"clients": {"one": ISSUER + "/callback"}},
                 {"clients": {"one": "https://one.example.org/callback?next=x"}},
                 {"clients": {"one": "https://user@one.example.org/callback"}}, {"clients": {"on e": CLIENTS["client-one"]}},
                 {"clients": {str(n): CLIENTS["client-one"] for n in range(5)}}, {"extra": True},
                 {"identity": identity | {"extra": True}}, {"totp_uri_sha256": None}, {"totp_uri_sha256": "x"},
                 {"clients": {"simmer-master-resource": CLIENTS["client-one"]}}, {"clients": {"one": CLIENTS["client-one"] + "a" * 512}},
                 *({"clients": {"one": uri}} for uri in (
                     "https://one.example.org/call\nback", "https://one.exam\tple.org/callback", " https://one.example.org/callback",
                     "https://one.example.org/a b", "https://one.example.org/é", "https://one.example.org/../callback", "https://one.example.org/a/..",
                     "https://one.example.org/callback?", "https://one.example.org/callback#", "https://one.example.org/callback#x",
                     "https://one.example.org:444/callback", "https://one.example.org", "javascript:alert(1)")),
                 *({"issuer": uri, "resource": uri + "/mcp"} for uri in (
                     "https://a b.example.test", "https://mcp_x.example.test", "https://mcp.example.test.", "https://mcp.example.invalid",
                     "https://localhost", "https://127.0.0.1", "https://MCP.example.test")),
                 {"totp_export": EXPORT.replace("username: synthetic", "username: another")},
                 {"totp_export": EXPORT + "    - created_at: x\n"}, {"totp_export": EXPORT.replace("digits: 6", "digits: 1")},
                 *({"totp_export": EXPORT.replace("period: 30", "period: " + period)} for period in ("00", "0", "14", "-30", "030", "100")),
                 *({"totp_export": EXPORT.replace(SEED, seed)} for seed in (
                     "A" * 32, SEED[:-1], base64.b64encode(b"A" * 31).decode(), base64.b64encode(b"a" * 32).decode())),
                 {"totp_export": EXPORT.replace("2026-12-22", "2026-13-22")}, {"totp_export": EXPORT.replace("null", "2026-12-32T00:00:00Z")},
                 {"totp_export": EXPORT.replace("issuer: Authelia", "issuer: {")},
                 {"password_hash": HASH.replace("m=65536", "m=00000")}, {"password_hash": HASH.replace("t=3", "t=0")},
                 {"password_hash": HASH.replace("p=4", "p=0")},
                 {"totp_export": ""}]
        for change in cases:
            with self.subTest(change=str(change)[:60]):
                self.seal(content(**change))
                self.refused("BASELINE_CONTENT")
        value = content()
        value["totp_export"] = value["totp_export"][:8] + "\n" + value["totp_export"][8:]
        self.seal(value)
        self.refused("BASELINE_CONTENT")
        for raw in (b"[]", b"{}", b"not json", b'{"subject":1,"subject":2}'):
            with self.subTest(raw=raw):
                self.seal(raw)
                with self.assertRaises(setup.SetupError):
                    owner_auth.open_baseline(self.baseline)

    def test_every_supported_mfa_export_is_kept_as_it_is(self):
        for old, new in (("period: 30", "period: 15"), ("period: 30", "period: 99"), ("digits: 6", "digits: 8"),
                         ("SHA1", "SHA512"), ("null", "2026-12-23T00:00:00Z")):
            with self.subTest(new=new):
                export = EXPORT.replace(old, new)
                self.seal(content(totp_export=export))
                self.assertEqual((self.stage(new[-4:].strip(": ")) / "issuer/totp.yml").read_text(), export)

    def test_a_seed_with_the_right_letters_must_also_decode(self):
        """Base32 has no text of 33, 35 or 38 letters: the issuer would refuse it after the owner has typed everything."""
        for length in range(24, 49):
            with self.subTest(length=length):
                seed = base64.b64encode(b"A" * length).decode()
                self.seal(content(totp_export=EXPORT.replace(SEED, seed)))
                if length >= 32 and length % 8 in (0, 2, 4, 5, 7):
                    owner_auth.open_baseline(self.baseline)
                else:
                    self.refused("BASELINE_CONTENT")

    def test_the_baseline_is_never_the_destination(self):
        for target in (self.baseline / "new", self.baseline / "new" / "deeper"):
            with self.subTest(target=target.name), self.assertRaises(setup.SetupError):
                owner_auth.stage(self.baseline, target, issuer_port=19091, resource_port=18761)
            self.assertEqual(sorted(os.listdir(self.baseline)), ["COMPLETE", "baseline.aesgcm", "local-key.bin"])
        with self.assertRaisesRegex(setup.SetupError, "DESTINATION_INSIDE_BASELINE"):
            owner_auth.stage(self.baseline, self.baseline / "new", issuer_port=19091, resource_port=18761)
        with self.assertRaisesRegex(setup.SetupError, "DESTINATION_EXISTS"):
            owner_auth.stage(self.baseline, self.baseline, issuer_port=19091, resource_port=18761)
        owner_auth.open_baseline(self.baseline)

    def test_nothing_is_overwritten_and_an_interrupted_stage_is_not_complete(self):
        target = self.stage()
        before = (target / "issuer/configuration.yml").read_bytes()
        with self.assertRaisesRegex(setup.SetupError, "DESTINATION_EXISTS"):
            self.stage()
        self.assertEqual((target / "issuer/configuration.yml").read_bytes(), before)
        real, count = os.fsync, []

        def failing(fd):
            count.append(fd)
            if len(count) == 6:
                raise OSError
            real(fd)
        with patch.object(owner_auth.os, "fsync", failing), self.assertRaisesRegex(setup.SetupError, "STAGE_INCOMPLETE"):
            self.stage("broken")
        self.assertFalse((self.root / "broken/COMPLETE").exists())
        steps, write = [], owner_auth._write
        with patch.object(owner_auth.os, "fsync", lambda fd: steps.append(os.readlink(f"/proc/self/fd/{fd}"))), \
                patch.object(owner_auth, "_write", lambda *args: (steps.append(args[1]), write(*args))):
            root = str(self.stage("ordered"))
        # Everything is on disk before the marker, then the marker, then its directories.
        self.assertEqual(steps[-5:], [root, "COMPLETE", root + "/COMPLETE", root, str(self.root)])
        self.assertEqual({step for step in steps if step.startswith("/")}, {root, str(self.root), *(
            str(path) for path in (self.root / "ordered").rglob("*"))})
        for ports in ({"issuer_port": 80}, {"resource_port": 70000}, {"issuer_port": 18761}, {"issuer_port": True}, {"resource_port": True}):
            with self.subTest(ports=ports), self.assertRaisesRegex(setup.SetupError, "PORT_INVALID"):
                self.stage("ports", **ports)
        self.root.chmod(0o755)
        with self.assertRaisesRegex(setup.SetupError, "DIRECTORY_NOT_PRIVATE"):
            self.stage("exposed")

    def test_command(self):
        def run(*arguments):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = owner_auth.main(list(arguments))
            text = out.getvalue() + err.getvalue()
            for private in (*PRIVATE, str(self.root)):
                self.assertNotIn(private, text)
            return code, json.loads(text)
        base = ("--baseline", str(self.baseline))
        code, report = run("check", *base)
        self.assertEqual((code, report), (0, {"mode": "BASELINE_AUTHENTIC", "service_started": False,
                                              "public_ingress": False, "owner_login": "NOT_RUN"}))
        self.assertEqual([path.name for path in self.root.iterdir()], ["baseline"])
        make = ("stage", *base, "--destination", str(self.root / "new"), "--issuer-port", "19091", "--resource-port", "18761")
        code, report = run(*make)
        self.assertEqual((code, report["mode"]), (0, "STAGED_NOT_STARTED"))
        code, report = run(*make)
        self.assertEqual((code, report["mode"], report["code"]), (2, "BLOCKED", "DESTINATION_EXISTS"))
        lost = [str(self.root / "missing/new") if part.endswith("/new") else part for part in make]
        self.assertEqual(run(*lost)[1]["code"], "DESTINATION_UNAVAILABLE")
        self.assertEqual(run("check", "--baseline", "baseline")[1]["code"], "PATH_INVALID")
        self.assertEqual(run("check", "--baseline", str(self.root / "missing"))[1]["code"], "BASELINE_UNAVAILABLE")
        with patch.object(owner_auth, "open_baseline", side_effect=OSError(2, "private", str(self.root))):
            self.assertEqual(run("check", *base)[1]["code"], "OWNER_AUTH_FAILED")
        self.assertEqual(run("check", "--unknown", HASH)[1]["code"], "ARGUMENTS_INVALID")


if __name__ == "__main__":
    unittest.main()
