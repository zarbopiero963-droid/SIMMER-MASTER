"""Private setup checks: no credentials, provider I/O or service activation."""
import asyncio
import io
import json
from contextlib import redirect_stdout, redirect_stderr
from unittest import TestCase
from unittest.mock import patch

from simmer_master.ops import profile_setup as profiles, product_setup as setup
from simmer_master.multiprovider import production_public_stdio as p2stdio
from mcp import types


class TestSetupProfileInventory(TestCase):
    def test_exact_eight_profiles_separate_no_false_readiness(self):
        rows = [profiles.profile_plan(p) for p in profiles.PROFILES]
        self.assertEqual(len(rows), 8)
        self.assertEqual(setup.plan()["profile_plans"],rows)
        self.assertEqual(len({(r['provider'],r['environment']) for r in rows}),8)
        for r in rows:
            self.assertFalse(r['execution_enabled']);self.assertFalse(r['service_started'])
            self.assertFalse(r['account_access']);self.assertFalse(r['public_ingress'])
            self.assertEqual(r['network'],'NOT_RUN');self.assertEqual(r['operational_certification'],'NOT_RUN')
        sx=profiles.profile_plan('SX_TORONTO')
        self.assertEqual(sx['unified_profile'],setup.UNIFIED)
        self.assertTrue(sx['unified_opt_in']);self.assertTrue(sx['owner_proxy_pin_required_for_unified'])
        for name in ('SIMMER_SIM','KALSHI_DEMO','POLYMARKET_PAPER'):
            self.assertEqual(profiles.profile_plan(name)['missing'],'GUIDED_PRIVATE_ASSEMBLY_NOT_IMPLEMENTED')
        with self.assertRaises(profiles.ProfileSetupError):profiles.profile_plan('LIVE')
        with self.assertRaises(profiles.ProfileSetupError):profiles.profile_plan([])

    def test_native_descriptor_check_all_profiles_no_egress(self):
        with patch.object(p2stdio.p2,'direct_reader',side_effect=AssertionError('direct reader forbidden')), \
             patch.object(p2stdio,'stdio_server',side_effect=AssertionError('listener forbidden')):
            reports=[asyncio.run(profiles.inspect_public_profile(p)) for p in profiles.PUBLIC_PROFILES]
        self.assertEqual([x['tools_count'] for x in reports],[12,1,8,6])
        self.assertEqual(len(set(n for r in reports for n in r['tool_names'])),27)
        for report in reports:
            self.assertEqual(report['descriptor_check'],'PASS')
            self.assertEqual(report['tools_call'],'NOT_RUN')
            self.assertEqual(report['client_wire'],'NOT_RUN')
            self.assertEqual(report['authentic_provider'],'NOT_RUN')
            self.assertRegex(report['descriptor_sha256'],r'^[0-9a-f]{64}$')
            self.assertFalse(report['execution_enabled'])
        for p in ('SX_TORONTO','KALSHI_DEMO','POLYMARKET_PAPER','SIMMER_SIM'):
            with self.assertRaisesRegex(profiles.ProfileSetupError,'PUBLIC_PROFILE_NOT_SUPPORTED'):
                asyncio.run(profiles.inspect_public_profile(p))

    def test_descriptor_drift_same_count_and_annotations_deny(self):
        real=p2stdio.build_server
        for mutation in ('name','annotation','cursor','schema','output'):
            def factory(reader):
                server=real(reader); entry=server.get_request_handler('tools/list')
                async def handler(ctx,params):
                    result=await entry.handler(ctx,params);tool=result.tools[0]
                    if mutation=='name': tool.name='sm_unexpected'
                    if mutation=='annotation':tool.annotations.read_only_hint=False
                    if mutation=='cursor':result.next_cursor='next'
                    if mutation=='schema':tool.input_schema['properties']={'bad':{'type':'unrecognized'}}
                    if mutation=='output':tool.output_schema={'type':'object'}
                    return result
                server.add_request_handler('tools/list',types.PaginatedRequestParams,handler)
                return server
            with self.subTest(mutation=mutation),patch.object(p2stdio,'build_server',side_effect=factory):
                with self.assertRaises(profiles.ProfileSetupError):
                    asyncio.run(profiles.inspect_public_profile('SIMMER_PRODUCTION_PUBLIC'))

    def test_cli_receipt_required_live_denied_no_automatic_launch(self):
        args=['--check-public-profile','SX_MAINNET_PUBLIC','--artifact-sha256','a'*64,'--release-dir','/private/release']
        with patch.object(setup,'_artifact',return_value='RECEIPT_MISMATCH'),patch.object(setup.uvicorn,'run') as run,redirect_stdout(io.StringIO()) as out,redirect_stderr(io.StringIO()):
            self.assertEqual(setup.main(args),2);run.assert_not_called()
            self.assertEqual(json.loads(out.getvalue())['code'],'LOCAL_RELEASE_RECEIPT_NOT_VERIFIED')
        with patch.object(setup,'_artifact',return_value='MATCHED_LOCAL_INSTALL_RECEIPT'),patch.object(setup,'_resources',return_value={}),patch.object(setup.uvicorn,'run') as run,redirect_stdout(io.StringIO()) as out:
            self.assertEqual(setup.main(args),0);run.assert_not_called()
            report=json.loads(out.getvalue());self.assertEqual(report['tools_count'],12)
            self.assertFalse(report['local_launch_ready']);self.assertEqual(report['source_provenance'],'NOT_ATTESTED_BY_RECEIPT')
        with patch.dict(setup.os.environ,{'SIMMER_MASTER_ENABLE_LIVE':'false'}),patch.object(setup,'_artifact') as artifact,redirect_stderr(io.StringIO()) as out:
            self.assertEqual(setup.main(args),2);artifact.assert_not_called()
            self.assertEqual(json.loads(out.getvalue())['code'],'FINANCIAL_CONFIGURATION_DENIED')

    def test_cli_option_separation_no_secret_or_path_echo(self):
        cases=[['--profile-plan','SIMMER_SIM','--config-dir','private-path'],
               ['--check-public-profile','SX_MAINNET_PUBLIC','--release-dir','private-path'],
               ['--check-public-profile','SX_MAINNET_PUBLIC','--release-dir','private-path','--artifact-sha256','private-secret'],
               ['--plan','--artifact-sha256','private-secret']]
        for args in cases:
            with redirect_stderr(io.StringIO()) as out,patch.object(setup,'_artifact') as artifact:
                self.assertEqual(setup.main(args),2);artifact.assert_not_called()
                self.assertNotIn('private-',out.getvalue())
