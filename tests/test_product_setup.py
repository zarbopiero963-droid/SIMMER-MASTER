"""Private setup and explicit launch boundary; no provider, issuer or public I/O."""
import io
import asyncio
import httpx
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import json
import os
from pathlib import Path
import socket
import tempfile
import unittest
from contextlib import redirect_stdout,redirect_stderr
from unittest.mock import patch

from simmer_master.ops import product_setup as setup
from simmer_master.multiprovider import sx_toronto_runtime as tor
from simmer_master.mcp import toronto_http,toronto_account_http

SECRET='fixture-introspection-secret'
KEY='fixture-provider-read-key'
OWNER='fixture-owner-private'
CLIENT='fixture-introspection-client'
PIN='0x'+'1'*40
ARTIFACT='a'*64


class SetupTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.directory=self.root/'owner-config';self.directory.mkdir(mode=0o700)
        self.read_dir=self.root/'toronto';self.read_dir.mkdir(mode=0o700)
        self.read=self.read_dir/'read.env'
        self.write_read(pin=PIN)
        self.release=self.root/'release';self.release.mkdir(mode=0o700)
        self.venv=self.release/'venv';self.venv.mkdir(mode=0o700)
        self.module=self.venv/'product_setup.py';self.module.write_text("# fixture path only")
        self.receipt=self.release/'offline-install.json'
        self.receipt.write_text(json.dumps({'manifest_sha256':ARTIFACT,'application_wheel':'simmer_master-0.2.0-py3-none-any.whl',
                                            'network':'NO_INDEX','service_started':False}))
        self.receipt.chmod(0o644)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0));self.port=sock.getsockname()[1]
        for module in (toronto_http,toronto_account_http):
            p=patch.object(module,'_curl_get',side_effect=AssertionError('provider I/O before owner request'))
            mock=p.start();self.addCleanup(p.stop)
            self.addCleanup(mock.assert_not_called)
        p=patch.object(toronto_http.HTTPSIntrospection,'__call__',side_effect=AssertionError('issuer I/O at assembly'))
        mock=p.start();self.addCleanup(p.stop);self.addCleanup(mock.assert_not_called)

    def write_read(self,pin=None):
        self.read.write_text(tor.KEY+'='+KEY+'\n'+tor.PROXY+'='+(pin or '')+'\n');self.read.chmod(0o600)

    def config(self,base_profile=setup.CATALOG,**changes):
        profile=base_profile
        path='/mcp' if profile==setup.CATALOG else '/mcp/account'
        value={'schema':1,'profile':profile,'port':self.port,'resource':'https://owner.example.test'+path,
               'issuer':'https://auth.example.test/realms/simmer',
               'introspection_url':'https://auth.example.test/realms/simmer/protocol/openid-connect/token/introspect',
               'introspection_client_id':CLIENT,'subject':OWNER,'discovery':profile==setup.CATALOG,
               'read_env_path':str(self.read) if profile==setup.ACCOUNT else None,'artifact_sha256':ARTIFACT} | changes
        f=self.directory/setup.CONFIG_FILE;f.write_text(json.dumps(value));f.chmod(0o600)
        s=self.directory/setup.SECRET_FILE;s.write_text(SECRET+'\n');s.chmod(0o600)
        return value

    def test_plan_and_template_no_network_no_false_ready(self):
        p=setup.plan()
        self.assertEqual(p['mode'],'PLAN_ONLY');self.assertFalse(p['service_started'])
        self.assertEqual(p['profiles']['PRODUCTION'],'DISABLED_NOT_ENABLED_BY_THIS_WIZARD')
        for profile in (setup.CATALOG,setup.ACCOUNT):
            t=setup.template(profile)
            self.assertIsNone(t['artifact_sha256'])
            self.assertNotIn(SECRET,str(t));self.assertNotIn(KEY,str(t))
            with self.assertRaisesRegex(setup.SetupError,'CONFIG_PLACEHOLDER'):
                setup._config(json.dumps(t).encode())

    def test_private_catalog_and_account_assemblies_expected_tools(self):
        for profile,read,discovery,expected in [(setup.CATALOG,None,False,(12,12)),
                                                (setup.CATALOG,str(self.read),True,(16,20)),
                                                (setup.ACCOUNT,str(self.read),False,(8,12))]:
            with self.subTest(profile=profile,read=bool(read),discovery=discovery):
                self.config(profile,read_env_path=read,discovery=discovery)
                with patch.object(setup.sys,'prefix',str(self.venv)),patch.object(setup.importlib.metadata,'version',return_value='0.2.0'),patch.object(setup,'__file__',str(self.module)):
                    cfg,app,report=setup.build(str(self.directory),str(self.release))
                self.assertTrue(callable(app));self.assertTrue(report['local_launch_ready'])
                self.assertEqual(report['artifact'],'MATCHED_LOCAL_INSTALL_RECEIPT')
                self.assertEqual(report['resources']['disk_free_scope'],'RELEASE_FILESYSTEM')
                self.assertEqual((report['base_tools_expected'],report['extended_tools_expected']),expected)
                self.assertEqual(report['source_provenance'],'NOT_ATTESTED_BY_RECEIPT')
                self.assertFalse(report['public_ingress']);self.assertFalse(report['service_started'])
                for private in (SECRET,KEY,OWNER,CLIENT,PIN,str(self.directory),str(self.read)):
                    self.assertNotIn(private,str(report));self.assertNotIn(private,repr(cfg))
                self.assertEqual(report['provider_authentic'],'NOT_RUN')
                self.assertEqual(report['client_qualification'],'NOT_RUN')

    def test_missing_pin_wrong_scope_and_unknown_profile_fail_before_assembly(self):
        self.config(setup.ACCOUNT);self.write_read()
        with self.assertRaisesRegex(setup.SetupError,'TORONTO_EXPECTED_PROXY_REQUIRED'):
            setup.build(str(self.directory))
        self.write_read(pin=PIN)
        for changes in [{'resource':'https://owner.example.test/mcp'},{'read_env_path':None},
                        {'discovery':True},{'profile':'LIVE'},{'port':80},
                        {'issuer':'https://evil.example.test/realms/simmer'},
                        {'introspection_url':'https://other.example.test/realms/simmer/introspect'},
                        {'introspection_url':'https://auth.example.test/mcp/account'},
                        {'resource':'http://owner.example.test/mcp/account'},
                        {'private_key':'should-not-leak'}]:
            self.config(setup.ACCOUNT,**changes)
            with self.assertRaises(setup.SetupError):
                setup.build(str(self.directory))

    def test_symlinks_permissions_duplicates_and_sanitized_cli(self):
        self.config()
        f=self.directory/setup.CONFIG_FILE
        f.chmod(0o644)
        with self.assertRaisesRegex(setup.SetupError,'FILE_NOT_PRIVATE'):setup.load_config(str(self.directory))
        f.chmod(0o600)
        secret=self.directory/setup.SECRET_FILE;secret.rename(self.directory/'secret-real')
        secret.symlink_to(self.directory/'secret-real')
        with self.assertRaises(setup.SetupError):setup.load_config(str(self.directory))
        secret.unlink();(self.directory/'secret-real').rename(secret)
        alias=self.root/'link';alias.symlink_to(self.directory)
        with self.assertRaises(setup.SetupError):setup.load_config(str(alias))
        f.write_text('{"schema":1,"schema":1,"bad":"'+SECRET+'"}')
        with self.assertRaisesRegex(setup.SetupError,'CONFIG_DUPLICATE_KEY'):setup.load_config(str(self.directory))
        err=io.StringIO()
        with redirect_stderr(err),patch.object(setup.uvicorn,'run') as run:
            self.assertEqual(setup.main(['--serve','--config-dir',str(self.directory)]),2);run.assert_not_called()
        self.assertNotIn(SECRET,err.getvalue());self.assertNotIn(str(self.directory),err.getvalue())

    def test_artifact_mismatch_port_conflict_and_env_financial_guard(self):
        self.config()
        with patch.object(setup.sys,'prefix',str(self.venv)),patch.object(setup.importlib.metadata,'version',return_value='0.2.0'):
            _,_,report=setup.build(str(self.directory),str(self.release))
            self.assertEqual(report['artifact'],'MODULE_NOT_FROM_RECEIPT')
            self.assertFalse(report['local_launch_ready'])
        with patch.object(setup.sys,'prefix',str(self.venv)),patch.object(setup.importlib.metadata,'version',return_value='0.2.0'),patch.object(setup,'__file__',str(self.module)):
            self.receipt.write_text(json.dumps({'manifest_sha256':'b'*64,'application_wheel':'simmer_master-0.2.0-py3-none-any.whl',
                                                'network':'NO_INDEX','service_started':False}))
            _,_,report=setup.build(str(self.directory),str(self.release))
            self.assertFalse(report['local_launch_ready']);self.assertEqual(report['artifact'],'RECEIPT_MISMATCH')
            self.assertEqual(report['resources']['disk_free_scope'],'CWD_FILESYSTEM')
        with socket.socket() as occupied:
            occupied.bind(('127.0.0.1',0));p=occupied.getsockname()[1]
            self.config(port=p)
            _,_,report=setup.build(str(self.directory))
            self.assertEqual(report['port_check'],'BLOCKED_PORT_UNAVAILABLE')
        self.config()
        with patch.dict(os.environ,{'SIMMER_MASTER_ENABLE_LIVE':'false'}):
            with self.assertRaisesRegex(setup.SetupError,'FINANCIAL_CONFIGURATION_DENIED'):
                setup.build(str(self.directory))

    def test_native_mcp_discovery_from_explicit_setup_no_provider_io(self):
        async def verify(profile):
            d=self.config(profile,read_env_path=str(self.read))
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0))
                d['port']=sock.getsockname()[1]
                (self.directory/setup.CONFIG_FILE).write_text(json.dumps(d))
                async def introspect(token):
                    return {'active':True,'iss':d['issuer'],'aud':[d['resource']],'sub':OWNER,
                            'exp':__import__('time').time()+60,
                            'scope':('toronto:account:read toronto:orders:read' if profile==setup.ACCOUNT else
                                     'toronto:catalog:read toronto:market:read')}
                with patch.object(toronto_http.HTTPSIntrospection,'__call__',side_effect=introspect):
                    _,app,_=setup.build(str(self.directory))
                    server=uvicorn.Server(uvicorn.Config(app,proxy_headers=False,access_log=False,log_level='critical',ws='none'))
                    task=asyncio.create_task(server.serve(sockets=[sock]))
                    try:
                        async with asyncio.timeout(5):
                            while not server.started:await asyncio.sleep(.01)
                        path='/mcp/account' if profile==setup.ACCOUNT else '/mcp'
                        url=f'http://127.0.0.1:{d["port"]}'+path
                        async with httpx.AsyncClient(headers={'Authorization':'Bearer fixture-token'},trust_env=False) as http:
                            async with streamable_http_client(url,http_client=http) as (r,w,session):
                                async with ClientSession(r,w) as c:
                                    await c.initialize()
                                    tools={t.name for t in (await c.list_tools()).tools}
                                    self.assertEqual(len(tools),12 if profile==setup.ACCOUNT else 20)
                                    self.assertIsNone(session())
                                    self.assertIn('sm_sx_toronto_owner_get_user_balance_v3' if profile==setup.ACCOUNT else
                                                  'sm_sx_toronto_catalog_context',tools)
                    finally:
                        server.should_exit=True
                        await task
        for profile in (setup.CATALOG,setup.ACCOUNT): asyncio.run(verify(profile))

    def test_pair_checks_independent_ports_credentials_resources_and_subject(self):
        self.config(setup.CATALOG,read_env_path=str(self.read))
        original=self.directory
        other=self.root/'owner-account';other.mkdir(mode=0o700)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        if port==self.port: self.skipTest('loopback selected same ephemeral port')
        self.directory=other
        good=self.config(setup.ACCOUNT,port=port,introspection_client_id=CLIENT+'-account')
        secret=other/setup.SECRET_FILE
        secret.write_text(SECRET+'-account\n')
        self.directory=original
        with patch.object(setup.sys,'prefix',str(self.venv)),patch.object(setup.importlib.metadata,'version',return_value='0.2.0'),patch.object(setup,'__file__',str(self.module)):
            report=setup.check_pair(str(original),str(other),str(self.release))
            self.assertTrue(report['local_launch_ready'])
            self.assertTrue(report['same_public_origin'])
            self.assertEqual(report['catalog']['extended_tools_expected'],20)
            self.assertEqual(report['account']['extended_tools_expected'],12)
            self.assertFalse(report['public_ingress']);self.assertFalse(report['service_started'])
            self.assertNotIn(SECRET,str(report));self.assertNotIn(OWNER,str(report))
        f=other/setup.CONFIG_FILE
        for changes in [{'port':self.port},{'subject':'different-owner'},
                        {'introspection_client_id':CLIENT},{'artifact_sha256':None}]:
            f.write_text(json.dumps(good|changes))
            with self.assertRaisesRegex(setup.SetupError,'PAIR_IDENTITY_OR_ISOLATION'):
                setup.check_pair(str(original),str(other))
        f.write_text(json.dumps(good));secret.write_text(SECRET+'\n')
        with self.assertRaisesRegex(setup.SetupError,'PAIR_IDENTITY_OR_ISOLATION'):
            setup.check_pair(str(original),str(other))

    def test_foreground_start_is_explicit_and_receipt_bound(self):
        self.config()
        with patch.object(setup.uvicorn,'run') as run,redirect_stdout(io.StringIO()),redirect_stderr(io.StringIO()):
            self.assertEqual(setup.main(['--check','--config-dir',str(self.directory)]),2)
            self.assertEqual(setup.main(['--serve','--config-dir',str(self.directory)]),2)
            run.assert_not_called()
            with patch.object(setup.sys,'prefix',str(self.venv)),patch.object(setup.importlib.metadata,'version',return_value='0.2.0'),patch.object(setup,'__file__',str(self.module)):
                self.assertEqual(setup.main(['--check','--config-dir',str(self.directory),'--release-dir',str(self.release)]),0)
                run.assert_not_called()
                self.assertEqual(setup.main(['--serve','--config-dir',str(self.directory),'--release-dir',str(self.release)]),0)
            run.assert_called_once()
            self.assertEqual(run.call_args.kwargs['host'],'127.0.0.1')
            self.assertFalse(run.call_args.kwargs['proxy_headers']);self.assertFalse(run.call_args.kwargs['access_log'])
            self.assertEqual(run.call_args.kwargs['ws'],'none')
            self.assertEqual(run.call_args.kwargs['workers'],1);self.assertFalse(run.call_args.kwargs['reload'])
