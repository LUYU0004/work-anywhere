"""Tests for scripts/check_release.py reporting and retry behavior."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import check_release


class CheckReleaseHelpers(unittest.TestCase):
    def test_github_escape_encodes_workflow_command_characters(self):
        self.assertEqual(check_release.github_escape('50%\r\nnext'), '50%25%0D%0Anext')

    def test_failure_annotation_names_check_and_escapes_log_tail(self):
        line = check_release.failure_annotation(
            {'path': 'scripts/test_x.py', 'outcome': 'fail'}, 'AssertionError: 1 != 2\nline two')
        self.assertTrue(line.startswith('::error title=Release check fail: scripts/test_x.py::'))
        self.assertIn('AssertionError: 1 != 2%0Aline two', line)

    def test_retry_annotation_reports_attempt(self):
        self.assertEqual(
            check_release.retry_annotation({'path': 'scripts/test_x.py', 'attempts': 2}),
            '::warning title=Flaky release check::scripts/test_x.py passed on attempt 2')

    def test_summary_lists_counts_failures_and_retried_checks(self):
        evidence = {
            'suite': 'all', 'source_head': 'abcdef1234567890', 'groups': 3, 'completed': 3,
            'outcomes': {'pass': 2, 'fail': 1, 'timeout': 0}, 'retried': 1,
            'results': [
                {'path': 'scripts/test_a.py', 'outcome': 'pass', 'attempts': 2, 'retried': True, 'log': 'a.log'},
                {'path': 'scripts/test_b.py', 'outcome': 'fail', 'attempts': 1, 'retried': False, 'log': 'b.log'},
                {'path': 'scripts/test_c.py', 'outcome': 'pass', 'attempts': 1, 'retried': False, 'log': 'c.log'},
            ],
        }
        summary = check_release.summary_markdown(evidence)
        self.assertIn('## Release checks: 2/3 passed', summary)
        self.assertIn('`scripts/test_b.py` | fail | 1 | `b.log`', summary)
        self.assertIn('Passed after retry', summary)
        self.assertIn('`scripts/test_a.py` | 2', summary)


class CheckReleaseCli(unittest.TestCase):
    def make_workspace(self, script_source):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        (root / 'scripts').mkdir()
        shutil.copy2(ROOT / 'scripts/check_release.py', root / 'scripts/check_release.py')
        (root / 'scripts/test_flaky.py').write_text(script_source)
        return root

    def run_cli(self, root, *args, extra_env=None):
        env = {**os.environ, **(extra_env or {})}
        return subprocess.run([sys.executable, '-B', str(root / 'scripts/check_release.py'),
            '--suite', 'backend', '--match', 'scripts/test_flaky.py', *args],
            cwd=root, env=env, capture_output=True, text=True, timeout=60)

    def test_flaky_check_passes_on_retry_with_warning_and_summary(self):
        root = self.make_workspace(
            "import os, sys\n"
            "marker = os.environ['TEST_FLAKY_MARKER']\n"
            "if not os.path.exists(marker):\n"
            "    open(marker, 'w').write('first')\n"
            "    print('first attempt fails')\n"
            "    sys.exit(1)\n"
            "print('second attempt passes')\n")
        marker = root / 'marker'
        output = root / 'out'
        summary = root / 'summary.md'
        result = self.run_cli(root, '--retry', '1', '--output', str(output), extra_env={
            'TEST_FLAKY_MARKER': str(marker), 'GITHUB_ACTIONS': 'true',
            'GITHUB_STEP_SUMMARY': str(summary)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        evidence = json.loads((output / 'results.json').read_text())
        self.assertEqual(evidence['source_head'], '')
        check = evidence['results'][0]
        self.assertEqual((check['outcome'], check['attempts'], check['retried']), ('pass', 2, True))
        self.assertEqual(check['log'], 'scripts__test_flaky.py.retry1.log')
        self.assertIn('retry 1: scripts/test_flaky.py (fail)', result.stdout)
        self.assertIn('::warning title=Flaky release check::scripts/test_flaky.py passed on attempt 2', result.stdout)
        self.assertIn('Passed after retry', summary.read_text())
        self.assertIn('1/1 passed', summary.read_text())

    def test_failing_check_emits_error_annotation_and_failed_summary(self):
        root = self.make_workspace("import sys\nprint('boom: broken check')\nsys.exit(1)\n")
        output = root / 'out'
        summary = root / 'summary.md'
        result = self.run_cli(root, '--retry', '1', '--output', str(output), extra_env={
            'GITHUB_ACTIONS': 'true', 'GITHUB_STEP_SUMMARY': str(summary)})
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        evidence = json.loads((output / 'results.json').read_text())
        check = evidence['results'][0]
        self.assertEqual((check['outcome'], check['attempts'], check['retried']), ('fail', 2, False))
        self.assertIn('::error title=Release check fail: scripts/test_flaky.py::', result.stdout)
        self.assertIn('boom: broken check', result.stdout)
        self.assertIn('Failed checks', summary.read_text())
        self.assertIn('`scripts/test_flaky.py` | fail | 2', summary.read_text())


if __name__ == '__main__':
    unittest.main()
