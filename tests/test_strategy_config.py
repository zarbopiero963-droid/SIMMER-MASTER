import concurrent.futures
import tempfile
import unittest
from pathlib import Path

from simmer_master.strategy_config import ConfigError, ConfigStore


def config():
    return dict(sport="football", competition="fixture", market="fixture",
                entry=[dict(field="price_bps", op="lte", value=4000)],
                exit=[dict(field="elapsed_seconds", op="gte", value=3600)],
                actions=[dict(kind="entry", fraction_bps=10000)],
                budget_units=1000, stake_units=10, max_positions=3, interval_seconds=60)


class StrategyConfigTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.args = dict(path=Path(tmp.name)/"strategy.db", provider="local",
                         environment="paper", account="fixture", capabilities=["entry"])
        self.store = ConfigStore(**self.args)

    def change(self, row, verb, at=10, **kw):
        return self.store.change(row["id"], verb, expected_version=row["version"],
                                 expected_state=row["state"], expected_revision=row["revision"], at=at, **kw)

    def test_versions_modes_and_removal(self):
        a = self.store.create("original", "assisted", config(), at=1)
        b = self.change(a, "edit", spec=dict(config(), stake_units=20))
        self.assertEqual(self.store.compare("original",1,2), {"stake_units":{"before":10,"after":20}})
        self.assertEqual(self.store.create("copy", None, None, duplicate_from=("original",1), at=10)["state"], "draft")
        live_state = self.change(b,"start")
        with self.assertRaises(ConfigError):
            self.change(live_state,"remove")
        suspended = self.change(live_state,"suspend")
        resumed = self.change(suspended,"resume")
        with self.assertRaises(ConfigError):
            self.change(live_state,"suspend")
        removed = self.change(self.change(resumed,"suspend"),"remove")
        self.assertEqual(removed["state"],"removed")
        reopened = ConfigStore(**self.args)
        self.assertEqual(reopened.get("original",1)["spec"]["stake_units"],10)
        self.assertEqual(len(reopened.history("original")),7)
        with self.assertRaises(ConfigError):
            reopened.create("original","manual",config(),at=10)
        experimental = reopened.create("lab","experimental",config(),at=10)
        with self.assertRaises(ConfigError):
            self.change(experimental,"start")

    def test_scope_clock_validation_and_atomic_race(self):
        with self.assertRaises(ConfigError):
            ConfigStore(**dict(self.args, account="other"))
        bad = dict(config(), actions=[dict(kind="cashout", fraction_bps=1000)])
        with self.assertRaises(ConfigError):
            self.store.create("x","manual",bad,at=1)
        a = self.store.create("x","manual",config(),at=5)
        with self.assertRaises(ConfigError):
            self.change(a,"start",at=4)
        self.assertEqual(self.store.get("x"),a)
        def run():
            try:
                return self.change(a,"start")["state"]
            except ConfigError:
                return "denied"
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(lambda _: run(), (1,2)),["selected","denied"])

    def test_transition_matrix_and_strict_schema(self):
        paths = {
            "draft": (), "selected": ("start",),
            "suspended": ("start","suspend"), "archived": ("archive",),
            "removed": ("remove",),
        }
        accepted = {
            "draft": {"start","archive","remove","edit"},
            "selected": {"suspend"}, "suspended": {"resume","archive","remove","edit"},
            "archived": {"remove"}, "removed": set(),
        }
        for state,path in paths.items():
            for n,verb in enumerate(("start","suspend","resume","archive","remove","edit")):
                with self.subTest(state=state,verb=verb):
                    row = self.store.create(f"{state}-{n}","manual",config(),at=10)
                    for step in path:
                        row = self.change(row,step)
                    kw = {"spec":config()} if verb == "edit" else {}
                    if verb in accepted[state]:
                        self.change(row,verb,**kw)
                    else:
                        with self.assertRaises(ConfigError):
                            self.change(row,verb,**kw)
                        self.assertEqual(self.store.get(row["id"]),row)
        for override in ({"environment":"live"},{"provider":"kalshi"},{"environment":"offline"}):
            with self.assertRaises(ConfigError):
                ConfigStore(**dict(self.args,**override))
        for override in ({"stake_units":True},{"unknown":1},{"budget_units":1},
                         {"entry":[{"field":"price_bps","op":"eval","value":2}]},
                         {"entry":[{"field":"price_bps","op":"lt","value":10001}]}):
            with self.assertRaises(ConfigError):
                self.store.create("bad","manual",dict(config(),**override),at=10)


class StrategyMCPTest(unittest.IsolatedAsyncioTestCase):
    async def test_sdk_scope_and_opt_in(self):
        import json
        from mcp.shared.memory import create_connected_server_and_client_session
        from simmer_master.strategy_config_stdio import configuration_server, READ, CHANGE
        with tempfile.TemporaryDirectory() as tmp:
            store = ConfigStore(Path(tmp)/"config.db", provider="local", environment="paper",
                                account="fixture", capabilities=["entry"])
            create = {"verb":"create","id":"one","mode":"manual","spec":config()}
            async with create_connected_server_and_client_session(configuration_server(store)) as sdk:
                self.assertEqual([x.name for x in (await sdk.list_tools()).tools],[READ])
                self.assertTrue((await sdk.call_tool(CHANGE,create)).isError)
            async with create_connected_server_and_client_session(
                    configuration_server(store,allow_changes=True,clock=lambda:1)) as sdk:
                self.assertEqual([x.name for x in (await sdk.list_tools()).tools],[READ,CHANGE])
                self.assertTrue((await sdk.call_tool(CHANGE,dict(create,account="other"))).isError)
                accepted = await sdk.call_tool(CHANGE,create)
                self.assertFalse(accepted.isError)
                started = await sdk.call_tool(CHANGE,dict(verb="start",id="one",expected_version=1,
                                                         expected_state="draft",revision=1,spec=None))
                self.assertFalse(started.isError)
                self.assertEqual(json.loads(started.content[0].text)["execution"],"not_connected")
                self.assertEqual(store.get("one")["state"],"selected")
