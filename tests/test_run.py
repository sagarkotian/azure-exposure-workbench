"""Single command acceptance tests. Never use real sign-in or Azure modules."""
import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from exposure_engine.__main__ import main
from exposure_engine.demo import TENANT, demo
from exposure_engine.workbench import launch as launch_workbench
from exposure_engine.workbench import load_model

SHELL = shutil.which("pwsh") or shutil.which("powershell")
FIXTURE = Path(__file__).with_name("Mock-Collection.ps1")


class Pipeline(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / 'workspace with spaces'
        self.root.mkdir()
        self.config = self.root/'example tenants.json'
        self.out = self.root/'Azure output'
        self.live = ['run','--tenants',str(self.config),'--output-root',str(self.out)]
        self.tenant = dict(name='Example Lab',tenantId=TENANT,azureEnvironment='AzureCloud')

    def config_file(self,*tenants):
        self.config.write_text(json.dumps(dict(tenants=tenants)),encoding='utf-8')

    def invoke(self,*options,failed=False,collector=None,launcher=None):
        stream = io.StringIO()
        with patch.object(sys,'argv',['exposure_engine',*options]), \
                patch('exposure_engine.workbench.launch',side_effect=launcher) as launch, \
                patch('subprocess.run',side_effect=collector or AssertionError('Unexpected PowerShell call')) as ps, \
                contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
            if failed:
                with self.assertRaises(SystemExit) as exit_info:
                    main()
                self.assertNotEqual(exit_info.exception.code,0)
                launch.assert_not_called()
            else:
                main()
        return launch,ps,stream.getvalue()

    def test_default_viewer_and_opt_out(self):
        raw = self.root/'raw'
        demo(raw)
        for mode,options in [('demo',[]),('import',[str(raw)])]:
            out = self.root/mode
            launch,_,_ = self.invoke(mode,*options,'--out',str(out))
            launch.assert_called_once_with(out,None,False)
            launch,_,_ = self.invoke(mode,*options,'--out',str(self.root/(mode+'2')),'--no-workbench')
            launch.assert_not_called()

    def test_config_validation_before_login(self):
        for tenants in [[],[dict(self.tenant,enabled=False)],[self.tenant,self.tenant],
                        [dict(self.tenant,tenantId='invalid')],
                        [self.tenant,dict(self.tenant,name='Second',tenantId=TENANT[:-1]+'2',
                                          azureEnvironment='AzureChinaCloud')]]:
            self.config_file(*tenants)
            _,ps,log = self.invoke(*self.live,failed=True)
            self.assertIn('tenant',log.lower())
            ps.assert_not_called()

    def test_invalid_expected_ids_stop_before_login(self):
        for ids in ['bad', [None], ['bad'], [TENANT, TENANT]]:
            self.config_file(dict(self.tenant, expectedSubscriptionIds=ids))
            _, ps, _ = self.invoke(*self.live, failed=True)
            ps.assert_not_called()

    @unittest.skipUnless(SHELL, 'PowerShell required for the collector integration')
    def test_preflight_isolated_by_tenant(self):
        sub = '20000000-0000-4000-8000-000000000001'
        names = ['Blocked', 'Limited', 'Missing', 'Healthy']
        tenants = [dict(self.tenant, name=n, tenantId=TENANT[:-1]+str(i))
                   for i, n in enumerate(names, 1)]
        tenants[2]['expectedSubscriptionIds'] = [sub, sub[:-1]+'2']
        tenants[3]['expectedSubscriptionIds'] = [sub]
        self.config_file(*tenants)
        subprocess.run([SHELL, '-NoProfile', '-File', str(FIXTURE), '-TenantsFile', str(self.config),
                        '-RunDirectory', str(self.out), '-SkipBuild'], check=True, capture_output=True, timeout=40)
        manifest = json.loads((self.out/'run_manifest.json').read_bytes())['collection']
        checks = {t['name']: t['preflight'] for t in manifest['tenants']}
        self.assertEqual([checks[n]['status'] for n in names], ['Blocked','Partial','Partial','Ready'])
        self.assertFalse((self.out/'Blocked').exists())
        self.assertEqual(checks['Limited']['probes']['roleAssignments'], 'Query failed')
        self.assertEqual(checks['Missing']['unconfirmedExpected'], [sub[:-1]+'2'])
        self.assertEqual(checks['Healthy']['probes']['network'], 'Inconclusive')
        self.assertEqual(checks['Healthy']['matchedEnabled'], 1)
        from exposure_engine import analyze
        data = analyze(self.out)
        self.assertIn('Partial preflight', data['tenants'][tenants[2]['tenantId']]['warnings'][0])

    @patch('shutil.which',return_value='pwsh')
    def test_failure_never_launches_old_output(self, _shell):
        self.config_file(self.tenant)
        (self.out/'old'/'report').mkdir(parents=True)
        for code in [0,1]:
            _,ps,_ = self.invoke(*self.live,failed=True,
                                 collector=lambda cmd, code=code: subprocess.CompletedProcess(cmd,code))
            ps.assert_called_once()

    @unittest.skipUnless(SHELL,'PowerShell required for the collector integration')
    def test_collector_to_sqlite_and_failed_signins(self):
        # Substitute only the entry script. The fixture dot-sources the actual collector
        # and replaces Azure operations before invoking its Main function.
        run = subprocess.run
        def mock_azure(cmd):
            argv = list(cmd)
            script = argv.index('-File')+1
            self.assertEqual(Path(argv[script]).name,'Collect-AzureExposure.ps1')
            argv[script] = str(FIXTURE)
            self.assertIn('-SkipBuild',argv)
            result = run(argv,capture_output=True,text=True,timeout=40)
            self.assertEqual(result.returncode,0,result.stderr)
            return result
        fail = dict(self.tenant,name='Unavailable',tenantId=TENANT[:-1]+'2')
        self.config_file(self.tenant,fail)
        db_path = self.root/'reviews.sqlite3'
        pages = []
        with patch('exposure_engine.workbench.default_db',return_value=db_path), \
                patch('exposure_engine.workbench.webbrowser.open',return_value=True) as browser, \
                patch('exposure_engine.workbench.Workbench.serve_forever',lambda s:pages.append(s.page())):
            launch,_,log = self.invoke(*self.live,'--device-code','--force-login','--sign-out',
                                       collector=mock_azure,launcher=launch_workbench)
        browser.assert_called_once()
        self.assertTrue(browser.call_args.args[0].startswith('http://127.0.0.1:'))
        self.assertTrue(db_path.is_file())
        self.assertIn('"workbench":{"actor":',pages[0])
        launch.assert_called_once()
        folder,db,no_open = launch.call_args.args
        self.assertIsNone(db)
        self.assertFalse(no_open)
        self.assertIn('partial',log.lower())
        self.assertTrue((folder/'evidence.sqlite3').is_file())
        self.assertTrue((folder.parent/'raw'/'collection_summary.csv').is_file())
        data = load_model(folder)
        self.assertFalse(data['synthetic'])
        self.assertEqual(data['tenants'],[TENANT])
        self.assertEqual(data['ex'][0]['ip'],'192.0.2.11')
        self.assertTrue(any('Unmatched' in w for w in data['warn']))
        self.config_file(fail)
        self.invoke(*self.live,failed=True,collector=mock_azure)
        self.config_file(self.tenant,dict(fail,azureEnvironment='AzureChinaCloud'))
        launch,_,_ = self.invoke(*self.live,'--only','Example Lab','--no-open',
                                 '--previous',str(folder.parent/'raw'),collector=mock_azure)
        self.assertTrue(launch.call_args.args[2])
        self.assertNotEqual(folder,launch.call_args.args[0])
        self.assertEqual(load_model(launch.call_args.args[0])['previous'],data['snapshot'])
