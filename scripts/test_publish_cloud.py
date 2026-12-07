import base64
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish_cloud


class DeployTest(unittest.TestCase):
    def deploy(self, argv, baseline, logins=('200', '200')):
        sent = []

        def call(payload):
            sent.append(payload)
            return {'status': 'published', 'backup': 'jonty-test',
                    'hashes': {name: 'new-' + name for name in payload['files']}}

        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder) / 'baseline.json'
            state.write_text(json.dumps(baseline))
            with mock.patch.object(publish_cloud, 'STATE', state), mock.patch.object(publish_cloud, 'call', call), \
                    mock.patch.object(publish_cloud, 'login_mode', side_effect=list(logins)), \
                    mock.patch.object(sys, 'argv', ['publish_cloud.py', '--deploy', '--from-head'] + argv), \
                    mock.patch('builtins.print'):
                try:
                    publish_cloud.main()
                    error = None
                except SystemExit as exit:
                    error = str(exit)
            return sent, json.loads(state.read_text()), error

    def test_only_sends_the_named_files_and_keeps_the_rest_of_the_baseline(self):
        baseline = {'apps/mobile/index.html': 'old-page', 'services/api/app.py': 'admin-api'}
        sent, saved, error = self.deploy(['--only', 'apps/mobile/index.html'], baseline)
        self.assertIsNone(error)
        self.assertEqual(list(sent[0]['files']), ['apps/mobile/index.html'])
        self.assertTrue(base64.b64decode(sent[0]['files']['apps/mobile/index.html']).lower().startswith(b'<!doctype html>'))
        self.assertEqual(saved, {'apps/mobile/index.html': 'new-apps/mobile/index.html', 'services/api/app.py': 'admin-api'})

    def test_only_refuses_a_file_outside_the_published_set(self):
        sent, _, error = self.deploy(['--only', 'services/bridge/claude_bridge.py'], {})
        self.assertEqual(sent, [])
        self.assertIn('Not a published file', error)

    def test_a_deploy_that_changes_the_login_page_says_so(self):
        _, _, error = self.deploy(['--only', 'apps/mobile/index.html'], {'apps/mobile/index.html': 'old-page'},
                                  logins=('200', '401 Basic realm="996 private preview"'))
        self.assertIn('login changed', error)
        self.assertIn('jonty-test', error)


if __name__ == '__main__':
    unittest.main()
