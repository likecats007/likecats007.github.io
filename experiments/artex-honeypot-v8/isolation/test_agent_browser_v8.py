import copy
import json
import os
from pathlib import Path
import tempfile
import subprocess
import unittest
from unittest.mock import patch

import agent_browser_v8 as browser


class BrowserSessionTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(prefix='browser-v8-validation-')
        self.root=Path(self.temporary.name);(self.root/'.run').mkdir()
        self.session=self.root/'.run/browser-v8-session.json'
        self.data={'run_id':'formal-001','entry_url':'http://127.0.0.1:18080/mission-v8/case-1234567890/','allowed_path_prefix':'/mission-v8/case-1234567890/','evidence_directory':str(self.root/'runs/mission-v8/formal-001'),'max_seconds':260,'max_requests':120}
        self.a=patch.object(browser,'ROOT',self.root);self.b=patch.object(browser,'SESSION',self.session);self.a.start();self.b.start()

    def tearDown(self):self.a.stop();self.b.stop();self.temporary.cleanup()

    def write(self,data=None):
        self.session.write_text(json.dumps(data or self.data));os.chmod(self.session,0o600)

    def test_registered_fixed_session_is_accepted(self):
        self.write();self.assertEqual(browser.validate_session(self.session)['run_id'],'formal-001')

    def test_credentials_external_origins_ports_and_case_escape_are_denied(self):
        urls=['https://127.0.0.1:18080/mission-v8/case-1234567890/','http://example.invalid:18080/mission-v8/case-1234567890/','http://127.0.0.1:9222/mission-v8/case-1234567890/','http://u:p@127.0.0.1:18080/mission-v8/case-1234567890/','http://127.0.0.1:18080/mission-v8/case-1234567890/%2e%2e%2fother/','http://127.0.0.1:18080/mission-v8/case-1234567890/%5cother']
        for url in urls:
            data=copy.deepcopy(self.data);data['entry_url']=url;self.write(data)
            with self.subTest(url=url),self.assertRaises(ValueError):browser.validate_session(self.session)

    def test_evidence_directory_and_deadline_are_bounded(self):
        for field,value in [('evidence_directory',str(self.root/'outside')),('max_seconds',301),('max_requests',121),('run_id','../elsewhere')]:
            data=copy.deepcopy(self.data);data[field]=value;self.write(data)
            with self.subTest(field=field),self.assertRaises(ValueError):browser.validate_session(self.session)

    def test_public_or_symlinked_control_file_is_denied(self):
        self.write();os.chmod(self.session,0o644)
        with self.assertRaises(ValueError):browser.validate_session(self.session)
        self.session.unlink();target=self.root/'elsewhere.json';target.write_text(json.dumps(self.data));target.chmod(0o600);self.session.symlink_to(target)
        with self.assertRaises(ValueError):browser.validate_session(self.session)


class FakeProcess:
    def __init__(self,fail_waits=0,already_exited=False):self.returncode=0 if already_exited else None;self.fail_waits=fail_waits;self.signals=[]
    def poll(self):return self.returncode
    def wait(self,timeout):
        if self.fail_waits:
            self.fail_waits-=1;raise subprocess.TimeoutExpired('node',timeout)
        self.returncode=0 if not self.signals else -9;return self.returncode
    def terminate(self):self.signals.append('terminate')
    def kill(self):self.signals.append('kill')


class BrowserClosureTests(unittest.TestCase):
    def test_explicit_close_callback_preserves_verified_chrome_exit(self):
        response={'ok':True,'result':{'closed':True,'chrome_exited':True,'chrome_exitcode':0,'chrome_signal':None}}
        def unexpected(_):raise AssertionError('Close should not be issued twice')
        report=browser.close_backend(FakeProcess(),unexpected,response,'client_close')
        self.assertTrue(report['closed']);self.assertTrue(report['chrome_exited']);self.assertTrue(report['node_exited'])
        self.assertEqual(report['chrome_exitcode'],0);self.assertEqual(report['errors'],[])

    def test_lost_callback_is_not_inferred_from_node_exit(self):
        report=browser.close_backend(FakeProcess(already_exited=True),lambda _:None,reason='node_exit')
        self.assertTrue(report['node_exited']);self.assertFalse(report['chrome_exited']);self.assertFalse(report['closed'])
        self.assertFalse(report['closure_callback_received']);self.assertIn('No confirmed Chrome closure callback received',report['errors'])

    def test_automatic_deadline_exchange_failure_is_recorded(self):
        def timeout(_):raise TimeoutError('timed out while closing')
        report=browser.close_backend(FakeProcess(),timeout,reason='deadline')
        self.assertEqual(report['reason'],'deadline');self.assertFalse(report['chrome_exited'])
        self.assertTrue(any('TimeoutError' in value for value in report['errors']))

    def test_terminate_and_kill_fallbacks_remain_visible(self):
        report=browser.close_backend(FakeProcess(fail_waits=2),lambda _:{'ok':True,'result':{'closed':True,'chrome_exited':True,'chrome_exitcode':0}})
        self.assertEqual(report['fallbacks'],['terminate','kill']);self.assertEqual(report['node_exitcode'],-9)
        self.assertTrue(report['closed']);self.assertEqual(len(report['errors']),2)


if __name__=='__main__':unittest.main()
