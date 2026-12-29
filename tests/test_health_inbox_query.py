"""Private service-health query tests; synthetic state, no service or network."""
import hashlib
import itertools
import os
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from simmer_master.ops import health_inbox as inbox

@unittest.skipUnless(os.name == "posix" and hasattr(os, "O_NOFOLLOW")
                     and hasattr(os, "O_DIRECTORY") and hasattr(os, "geteuid"),
                     "health inbox is POSIX-only")
class TestHealthInboxQuery(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        os.chmod(self.directory, 0o700)
        inbox.initialize(self.directory)
        self.state = self.directory / "health-inbox.json"

    def snapshot(self):
        stat = self.state.stat()
        return (hashlib.sha256(self.state.read_bytes()).hexdigest(),
                stat.st_ino, stat.st_mode, stat.st_mtime_ns, stat.st_ctime_ns,
                sorted(os.listdir(self.directory)))

    def populate(self):
        inbox.record(self.directory, "SERVICE_UNAVAILABLE")
        inbox.acknowledge(self.directory, 1)
        inbox.record(self.directory, "OBSERVATION_GAP")
        inbox.resolve(self.directory, 2)
        inbox.record(self.directory, "RESOURCE_BELOW_THRESHOLD")
        inbox.acknowledge(self.directory, 3)
        inbox.resolve(self.directory, 3)
        inbox.record(self.directory, "DIAGNOSTIC_UNAVAILABLE")
        inbox.record(self.directory, "OBSERVATION_GAP")

    def test_empty(self):
        self.assertEqual(inbox.query(self.directory),
                         {"schema": 1, "records": [], "matched": 0})

    def test_all_filter_combinations_no_mutation(self):
        self.populate()
        before = self.snapshot()
        state = inbox.report(self.directory)
        for incident_id, kind, resolved, acknowledged in itertools.product(
                (None, 1, 5, 6), (None, *sorted(inbox._KINDS)),
                (None, True, False), (None, True, False)):
            with self.subTest(incident_id=incident_id, kind=kind,
                              resolved=resolved, acknowledged=acknowledged):
                filters = {k: v for k, v in {
                    "incident_id": incident_id, "kind": kind, "resolved": resolved,
                    "acknowledged": acknowledged}.items() if v is not None}
                expected = [r for r in state["records"]
                            if all(r[k] == v for k, v in filters.items())]
                self.assertEqual(inbox.query(self.directory, **filters),
                                 {"schema": 1, "records": expected, "matched": len(expected)})
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(inbox.report(self.directory), state)

    def test_strict_filter_types(self):
        before = self.snapshot()
        for kw, code in [
            ({"incident_id": True}, "HEALTH_INBOX_ID"),
            ({"incident_id": "1"}, "HEALTH_INBOX_ID"),
            ({"incident_id": 513}, "HEALTH_INBOX_ID"),
            ({"incident_id": 0}, "HEALTH_INBOX_ID"),
            ({"kind": "PRIVATE_FIXTURE"}, "HEALTH_INBOX_KIND"),
            ({"kind": []}, "HEALTH_INBOX_KIND"),
            ({"resolved": 1}, "HEALTH_INBOX_FILTER"),
            ({"acknowledged": "false"}, "HEALTH_INBOX_FILTER"),
        ]:
            with self.subTest(kw=kw):
                with self.assertRaisesRegex(inbox.HealthInboxError, "^"+code+"$"):
                    inbox.query(self.directory, **kw)
        self.assertEqual(self.snapshot(), before)

    def test_invalid_store_fails_closed(self):
        self.state.write_text('{"schema":1,"records":[],"records":[]}')
        before = self.snapshot()
        with self.assertRaisesRegex(inbox.HealthInboxError, "HEALTH_INBOX_INVALID"):
            inbox.query(self.directory, resolved=True)
        self.assertEqual(self.snapshot(), before)

    def test_detached_result(self):
        self.populate()
        snapshot = inbox.report(self.directory)
        result = inbox.query(self.directory)
        result["records"][0]["kind"] = "PRIVATE_FIXTURE"
        self.assertEqual(inbox.report(self.directory), snapshot)

class TestUnsupportedPlatform(unittest.TestCase):
    def test_denial_precedes_filesystem_access(self):
        target = "PRIVATE_FIXTURE"
        actions = [
            (inbox.initialize, (target,), {}),
            (inbox.report, (target,), {}),
            (inbox.record, (target, "SERVICE_UNAVAILABLE"), {}),
            (inbox.acknowledge, (target, 1), {}),
            (inbox.resolve, (target, 1), {}),
            (inbox.summary, (target,), {}),
            (inbox.query, (target,), {"incident_id": 1}),
            (inbox._snapshot_bytes, (target,), {}),
        ]
        with mock.patch.object(inbox.os, "name", "nt"), mock.patch.object(
                inbox, "_directory", side_effect=AssertionError("filesystem accessed")) as access:
            for fn, args, kwargs in actions:
                with self.subTest(action=fn.__name__):
                    with self.assertRaisesRegex(inbox.HealthInboxError,
                                                "^HEALTH_INBOX_UNSUPPORTED_PLATFORM$"):
                        fn(*args, **kwargs)
            access.assert_not_called()


if __name__ == "__main__":
    unittest.main()
