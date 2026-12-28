import concurrent.futures
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from simmer_master import strategy_config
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

    def test_a_store_of_the_removed_provider_is_read_and_never_written(self):
        old = dict(self.args, path=self.args["path"].with_name("old.db"), provider="simmer", environment="sim")
        with self.assertRaises(ConfigError):
            ConfigStore(**old)
        self.assertFalse(old["path"].exists())
        with patch.object(strategy_config, "RETIRED", frozenset()), patch.dict(strategy_config.PROVIDERS, simmer={"sim"}):
            row = ConfigStore(**old).create("original", "manual", config(), at=1)  # as written before
        before, store = old["path"].read_bytes(), ConfigStore(**old)
        self.assertEqual(store.get("original"), row)
        self.assertEqual(len(store.history("original")), 1)
        for write in (lambda: store.create("new", "manual", config(), at=2),
                      lambda: store.change("original", "start", expected_version=1, expected_state="draft", expected_revision=1, at=2)):
            with self.assertRaisesRegex(ConfigError, "read only"):
                write()
        self.assertEqual(old["path"].read_bytes(), before)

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

    def test_locked_writer_fails_without_changing_audit(self):
        import sqlite3
        with sqlite3.connect(self.args["path"]) as writer:
            writer.execute("BEGIN IMMEDIATE")
            with self.assertRaisesRegex(ConfigError, "store unavailable"):
                self.store.create("busy","manual",config(),at=1)
        self.store.create("busy","manual",config(),at=1)
        self.assertEqual(len(self.store.history("busy")),1)
        with self.assertRaises(ConfigError):
            self.store.history("busy",limit=101)
        impossible = dict(config(),entry=[dict(field="price_bps",op="gt",value=6000),
                                         dict(field="price_bps",op="lte",value=4000)])
        for invoke in (lambda:self.store.validate(impossible),
                       lambda:self.store.create("invalid","manual",impossible,at=1)):
            with self.assertRaisesRegex(ConfigError,"Incompatible conditions"):
                invoke()


class StrategyMCPTest(unittest.IsolatedAsyncioTestCase):
    async def test_sdk_scope_and_opt_in(self):
        import json
        from mcp_wire_clients import create_connected_server_and_client_session
        from simmer_master.strategy_config_stdio import configuration_server, READ, CHANGE
        with tempfile.TemporaryDirectory() as tmp:
            store = ConfigStore(Path(tmp)/"config.db", provider="local", environment="paper",
                                account="fixture", capabilities=["entry"])
            create = {"verb":"create","id":"one","mode":"manual","spec":config()}
            async with create_connected_server_and_client_session(configuration_server(store)) as sdk:
                self.assertEqual([x.name for x in (await sdk.list_tools()).tools],[READ])
                self.assertTrue((await sdk.call_tool(CHANGE,create)).is_error)
            async with create_connected_server_and_client_session(
                    configuration_server(store,allow_changes=True,clock=lambda:1)) as sdk:
                self.assertEqual([x.name for x in (await sdk.list_tools()).tools],[READ,CHANGE])
                self.assertTrue((await sdk.call_tool(CHANGE,dict(create,account="other"))).is_error)
                accepted = await sdk.call_tool(CHANGE,create)
                self.assertFalse(accepted.is_error, accepted.content)
                started = await sdk.call_tool(CHANGE,dict(verb="start",id="one",expected_version=1,
                                                         expected_state="draft",revision=1,spec=None))
                self.assertFalse(started.is_error)
                self.assertEqual(json.loads(started.content[0].text)["execution"],"not_connected")
                self.assertEqual(store.get("one")["state"],"selected")

    async def test_discovered_condition_bounds_match_validate(self):
        from jsonschema import Draft202012Validator
        from mcp_wire_clients import create_connected_server_and_client_session
        from simmer_master.strategy_config_stdio import configuration_server, READ
        with tempfile.TemporaryDirectory() as tmp:
            store = ConfigStore(Path(tmp)/"bounds.db", provider="local", environment="paper",
                                account="fixture", capabilities=["entry"])
            async with create_connected_server_and_client_session(configuration_server(store)) as sdk:
                schema = (await sdk.list_tools()).tools[0].input_schema
                validator = Draft202012Validator(schema)
                for field, maximum in {"price_bps":10000,"indicator_bps":10000,
                                       "score":10000000,"elapsed_seconds":10000000}.items():
                    for value, valid in ((maximum,True),(maximum+1,False)):
                        with self.subTest(field=field,value=value):
                            spec = dict(config(),entry=[dict(field=field,op="eq",value=value)])
                            query = dict(verb="validate",spec=spec)
                            self.assertEqual(validator.is_valid(query),valid)
                            self.assertEqual(not (await sdk.call_tool(READ,query)).is_error,valid)
                            if valid:
                                self.assertEqual(store.validate(spec), spec)
                            else:
                                with self.assertRaises(ConfigError):
                                    store.validate(spec)

    async def test_sdk_real_stdio(self):
        import json
        import os
        import sys
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from simmer_master.strategy_config_stdio import READ, CHANGE
        with tempfile.TemporaryDirectory() as tmp:
            ConfigStore(Path(tmp)/"config.db", provider="local", environment="paper",
                        account="fx", capabilities=["entry"])
            args = ["-m","simmer_master.strategy_config_stdio","--database",tmp+"/config.db",
                    "--provider","local","--environment","paper","--account","fx","--action","entry"]
            path = str(Path(__file__).resolve().parents[1]/"src")
            for admin in (False,True):
                parameters = StdioServerParameters(command=sys.executable,
                    args=args+(["--allow-local-config-changes"] if admin else []),
                    env={"PYTHONPATH":path,"PATH":os.environ["PATH"]})
                async with stdio_client(parameters) as (read,write), ClientSession(read,write) as session:
                    await session.initialize()
                    discover = {t.name:t.input_schema for t in (await session.list_tools()).tools}
                    self.assertIn("oneOf",discover[READ])
                    self.assertEqual(CHANGE in discover,admin)
                    async def request(tool, **kw):
                        response = await session.call_tool(tool,kw)
                        self.assertFalse(response.is_error,response.content)
                        return json.loads(response.content[0].text)["data"]
                    await request(READ,verb="validate",spec=config())
                    self.assertTrue((await session.call_tool(READ,dict(verb="get",id="sample",version=None))).is_error)
                    if not admin:
                        self.assertTrue((await session.call_tool(CHANGE,dict(verb="create",id="sample",mode="manual",spec=config()))).is_error)
                        continue
                    await request(CHANGE,verb="create",id="sample",mode="assisted",spec=config())
                    await request(CHANGE,verb="duplicate",id="copy",source="sample",version=1)
                    await request(CHANGE,verb="edit",id="sample",expected_version=1,expected_state="draft",
                                  revision=1,spec=dict(config(),stake_units=12))
                    self.assertEqual((await request(READ,verb="compare",id="sample",left=1,right=2))["stake_units"]["after"],12)
                    await request(CHANGE,verb="start",id="sample",expected_version=2,expected_state="draft",
                                  revision=2,spec=None)
                    history = await request(READ,verb="history",id="sample",after=0,limit=2)
                    self.assertEqual(len(history),2)
                    self.assertEqual((await request(READ,verb="get",id="sample",version=None))["state"],"selected")

    async def test_restore_does_not_cross_scope_or_capability(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp)/"a.db"
            params = dict(provider="local",environment="paper",account="alpha",capabilities=["entry"])
            current = ConfigStore(a,**params)
            current.create("alpha","manual",config(),at=1)
            for i,changes in enumerate(({"account":"beta"},{"capabilities":["entry","exit"]})):
                b = Path(tmp)/f"b{i}.db"
                held = Path(tmp)/f"hold{i}.db"
                incoming = ConfigStore(b,**dict(params,**changes))
                incoming.create("inner","manual",config(),at=1)
                before = b.read_bytes()
                os.replace(a, held)
                os.replace(b,a)
                for action in (lambda:current.get("inner"),lambda:current.create("extra","manual",config(),at=2)):
                    with self.assertRaises(ConfigError):
                        action()
                self.assertEqual(a.read_bytes(),before)
                os.replace(held,a)
                self.assertEqual(current.get("alpha")["id"],"alpha")
            a.unlink()
            with self.assertRaises(ConfigError):
                current.get("alpha")
            self.assertFalse(a.exists())
