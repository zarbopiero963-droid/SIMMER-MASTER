"""The shared public GET against a real local socket: total deadline and provider pauses."""
from datetime import datetime, timedelta, timezone
import ipaddress
from pathlib import Path
import socket
import ssl
import tempfile
from threading import Event, Thread, Timer, enumerate as threads
from time import monotonic
import unittest
from unittest.mock import Mock, patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
import httpx

from simmer_master.multiprovider import kalshi_public as kalshi, polymarket_public as poly, production_public as p2
from simmer_master.multiprovider.public_read_limits import Deadline, RateLimitedGET

HEAD = b"HTTP/1.1 200 OK\r\n"
LIMIT = 0.4


def tls_context():
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "synthetic")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
            .sign(key, hashes.SHA256()))
    pem = cert.public_bytes(serialization.Encoding.PEM)
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "synthetic.pem"
        path.write_bytes(pem + key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                 serialization.NoEncryption()))
        server.load_cert_chain(path)
    return server, ssl.create_default_context(cadata=pem.decode())


class DeadlineTests(unittest.TestCase):
    def serve(self, first, drip=b"", tls=None):
        """One connection: `first`, then `drip` every 50 ms until the client goes away, at most 4 s."""
        listener = socket.create_server(("127.0.0.1", 0))
        gone = Event()

        def run():
            try:
                peer, _ = listener.accept()
                with (tls.wrap_socket(peer, server_side=True) if tls else peer) as peer:
                    peer.recv(65536)
                    peer.sendall(first)
                    for _ in range(80 if drip else 0):
                        if stop.wait(0.05):
                            break
                        peer.sendall(drip)
            except OSError:
                pass
            finally:
                gone.set()
        stop = Event()
        thread = Thread(target=run, daemon=True)
        thread.start()
        self.addCleanup(listener.close)
        self.addCleanup(thread.join, 5)
        self.addCleanup(stop.set)
        return f"http{'s' if tls else ''}://127.0.0.1:{listener.getsockname()[1]}/", gone

    def readers(self):
        def polymarket(url):
            with patch.object(poly, "_DIRECT_QUERIES", {url: frozenset()}):
                return poly._direct_get("GET", url, ())
        return (("shared", p2, lambda url: p2._bounded_get(url, (), 1 << 20)), ("polymarket", poly, polymarket))

    def assert_cut(self, module, read, url, gone):
        started = monotonic()
        with patch.object(module, "DEADLINE", LIMIT), self.assertRaises(ValueError) as error:
            read(url)
        # Far below the 5 second timeout that every received byte restarts.
        self.assertLess(monotonic() - started, 3)
        self.assertEqual(error.exception.code, "TRANSPORT_TIMEOUT")
        self.assertTrue(gone.wait(3), "connection left open")
        self.assert_no_timer()

    def assert_no_timer(self):
        for timer in [t for t in threads() if isinstance(t, Timer)]:
            timer.join(1)
            self.assertFalse(timer.is_alive(), "a timer outlives its read")

    def test_slow_headers_and_bodies_end_at_the_deadline(self):
        slow = {"one endless header": (HEAD, b"A"), "headers": (HEAD, b"X: 1\r\n"),
                "sized body": (HEAD + b"Content-Length: 9999\r\n\r\n", b"x"),
                # Without a length a cut connection looks like a complete answer.
                "unsized body": (HEAD + b"Connection: close\r\n\r\n", b"x")}
        for name, module, read in self.readers():
            for case, (first, drip) in slow.items():
                with self.subTest(reader=name, case=case):
                    url, gone = self.serve(first, drip)
                    self.assert_cut(module, read, url, gone)

    def test_slow_headers_end_at_the_deadline_over_tls(self):
        server, trusted = tls_context()
        real = httpx.Client
        for name, module, read in self.readers():
            with self.subTest(reader=name):
                url, gone = self.serve(HEAD, b"X: 1\r\n", tls=server)
                with patch.object(httpx, "Client", lambda **kw: real(**kw | {"verify": trusted})):
                    self.assert_cut(module, read, url, gone)

    def test_a_connection_completed_after_the_deadline_is_cut_at_once(self):
        ours, peer = socket.socketpair()
        with ours, peer:
            peer.settimeout(2)
            limit = Deadline(60)
            limit._expire()
            limit.trace("connection.connect_tcp.complete",
                        {"return_value": Mock(get_extra_info=Mock(return_value=ours))})
            self.assertEqual(peer.recv(1), b"")

    def test_expiry_interrupts_the_tls_socket_without_closing_it(self):
        server, trusted = tls_context()
        url, _ = self.serve(b"", tls=server)
        plain = socket.create_connection(("127.0.0.1", int(url.rsplit(":", 1)[1].strip("/"))), 2)
        with trusted.wrap_socket(plain, server_hostname="127.0.0.1") as ours:
            limit = Deadline(60)
            limit.trace("connection.start_tls.complete",
                        {"return_value": Mock(get_extra_info=Mock(return_value=ours))})
            limit._expire()
            # Its descriptor stays reserved and its TLS state usable by the blocked read.
            self.assertGreaterEqual(ours.fileno(), 0)
            self.assertIsNotNone(ours.version())
        limit._expire()  # already closed by its owner: nothing to report

    def test_a_refused_certificate_is_told_apart_from_an_outage(self):
        server, _ = tls_context()
        for name, _, read in self.readers():
            for tls, detail in ((server, "TLS_UNVERIFIED"), (None, None)):
                with self.subTest(reader=name, detail=detail):
                    url, _ = self.serve(b"not http\r\n\r\n", tls=tls)
                    with self.assertRaises(ValueError) as error:
                        read(url)
                    self.assertEqual((error.exception.code, error.exception.detail), ("TRANSPORT_FAILED", detail))

    def test_a_complete_answer_and_a_plain_failure_are_unchanged(self):
        for name, _, read in self.readers():
            with self.subTest(reader=name):
                url, _ = self.serve(HEAD + b"Content-Length: 2\r\n\r\n{}")
                self.assertEqual(read(url), (200, b"{}"))
                url, _ = self.serve(b"not http\r\n\r\n")
                with self.assertRaises(ValueError) as error:
                    read(url)
                self.assertEqual(error.exception.code, "TRANSPORT_FAILED")
                self.assert_no_timer()


class PauseTests(unittest.TestCase):
    DIRECT = ((p2._sx_get, p2.SX_ORIGIN + "/sports"),
              (p2._kalshi_get, kalshi.ROOTS[kalshi.PRODUCTION_PUBLIC] + "/markets"),
              (p2._simmer_get, p2.SIMMER_HEALTH), (poly._production_get, poly.ROUTES["events"]))

    def test_only_a_503_with_retry_after_pauses_the_next_reads(self):
        real = httpx.Client
        for header, pause in (("180", 180), ("1", 60), ("not a date", 60), ("", 60), (None, 0)):
            for request, url in self.DIRECT:
                with self.subTest(url=url, header=header):
                    sent = []

                    def answer(received):
                        sent.append(received)
                        return httpx.Response(503, headers={} if header is None else {"Retry-After": header})
                    gated = RateLimitedGET(request)
                    with patch.object(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(answer), **kw)), \
                            patch("simmer_master.multiprovider.public_read_limits.monotonic", return_value=100) as clock:
                        if header is None:
                            self.assertEqual(gated("GET", url, ()), (503, b""))
                            self.assertEqual(gated("GET", url, ()), (503, b""))
                            self.assertEqual(len(sent), 2)
                            continue
                        with self.assertRaises(ValueError) as error:
                            gated("GET", url, ())
                        self.assertEqual((error.exception.code, error.exception.http_status, error.exception.retry_after),
                                         ("PROVIDER_UNAVAILABLE", 503, pause))
                        clock.return_value = 100 + pause - 1
                        self.assertEqual(gated("GET", url, ()), (429, b""))
                        self.assertEqual(len(sent), 1)
                        clock.return_value = 100 + pause
                        with self.assertRaises(ValueError):
                            gated("GET", url, ())
                        self.assertEqual(len(sent), 2)

    def test_the_paper_reader_has_no_pause(self):
        real = httpx.Client
        for status in (429, 503):
            with self.subTest(status=status):
                def answer(_):
                    return httpx.Response(status, headers={"Retry-After": "180"})
                with patch.object(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(answer), **kw)):
                    self.assertEqual(poly._direct_get("GET", poly.ROUTES["events"], ()), (status, b""))


if __name__ == "__main__":
    unittest.main()
