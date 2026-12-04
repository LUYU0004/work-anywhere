import io
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'services/bridge'))
import claude_account
from claude_account import (ClaudeAccount, CodexAccount, GeminiAccount, normalize_gemini_usage,
                            normalize_models, normalize_usage)

LAST_GOOD = {'0': {'limitName': 'Claude', 'primary': {'usedPercent': 40, 'windowDurationMins': 300, 'resetsAt': None}}}


class AccountRefreshFailureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def fake_codex(self, body):
        path = Path(self.tmp.name) / 'codex'
        path.write_text('#!/bin/sh\n' + body + '\n')
        path.chmod(0o755)
        return str(path)

    def test_claude_usage_with_unexpected_payload_keeps_last_result_and_marks_stale(self):
        account = ClaudeAccount('claude', self.tmp.name)
        account.models_at = time.time()  # skip the model probe
        account.usage = {'rateLimitsByLimitId': LAST_GOOD, 'checkedAt': 1, 'stale': False}
        credentials = json.dumps({'claudeAiOauth': {'accessToken': 'token'}})
        with patch.object(claude_account.Path, 'read_text', return_value=credentials), \
             patch.object(claude_account.urllib.request, 'urlopen', return_value=io.BytesIO(b'[]')):
            account.refresh()
        self.assertTrue(account.usage['stale'])
        self.assertEqual(account.usage['rateLimitsByLimitId'], LAST_GOOD)

    def test_malformed_model_list_does_not_skip_the_usage_refresh(self):
        account = ClaudeAccount('claude', self.tmp.name)
        probe = json.dumps({'type': 'control_response', 'response': {'response': {
            'models': [{'value': 'opus', 'resolvedModel': 'claude-opus-5-5'}]}}})  # no displayName
        done = subprocess.CompletedProcess(['claude'], 0, stdout=probe + '\n', stderr='')
        credentials = json.dumps({'claudeAiOauth': {'accessToken': 'token'}})
        usage = json.dumps({'five_hour': {'utilization': 7, 'resets_at': None}}).encode()
        with patch.object(claude_account.subprocess, 'run', return_value=done), \
             patch.object(claude_account.Path, 'read_text', return_value=credentials), \
             patch.object(claude_account.urllib.request, 'urlopen', return_value=io.BytesIO(usage)):
            account.refresh()
        self.assertFalse(account.usage['stale'])
        self.assertEqual(account.usage['rateLimitsByLimitId']['0']['primary']['usedPercent'], 7)

    def test_gemini_usage_with_unexpected_payload_marks_stale(self):
        account = GeminiAccount('agy', self.tmp.name)
        done = subprocess.CompletedProcess(['agy', 'usage', '--json'], 0, stdout='[]', stderr='')
        with patch.object(claude_account.subprocess, 'run', return_value=done):
            account.refresh()
        self.assertTrue(account.usage['stale'])

    def test_codex_usage_with_unexpected_message_marks_stale(self):
        account = CodexAccount(lambda: self.fake_codex("echo '[1]'"))
        account.refresh()
        self.assertTrue(account.usage['stale'])

    def test_codex_usage_gives_up_on_a_silent_app_server(self):
        pid_file = Path(self.tmp.name) / 'pid'
        account = CodexAccount(lambda: self.fake_codex(f'echo $$ > {pid_file}\nexec sleep 30'), timeout=1)
        started = time.monotonic()
        account.refresh()
        self.assertLess(time.monotonic() - started, 5)
        self.assertTrue(account.usage['stale'])
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid_file.read_text()), 0)


class AccountTests(unittest.TestCase):
    def test_models_keep_real_selection_ids_and_version_names(self):
        models = normalize_models([
            {'value': 'default', 'resolvedModel': 'claude-opus-5-5', 'displayName': 'Default'},
            {'value': 'opus', 'resolvedModel': 'claude-opus-5-5', 'displayName': 'Opus 5.5'},
            {'value': 'claude-fable-5-2', 'resolvedModel': 'claude-fable-5-2', 'displayName': 'Fable 5.2'}])
        self.assertEqual(models[0]['name'], '默认 · Opus 5.5')
        self.assertEqual(models[1]['id'], 'opus')
        self.assertEqual(models[2]['name'], 'Fable 5.2')

    def test_usage_keeps_zero_and_model_scopes(self):
        data = normalize_usage({'limits': [
            {'kind': 'session', 'percent': 0, 'resets_at': '2026-12-04T11:50:00Z'},
            {'kind': 'weekly_all', 'percent': 24},
            {'kind': 'weekly_scoped', 'percent': 12, 'scope': {'model': {'display_name': 'Fable'}}}]})
        limits = list(data['rateLimitsByLimitId'].values())
        self.assertEqual(limits[0]['primary']['usedPercent'], 0)
        self.assertEqual(limits[0]['primary']['windowDurationMins'], 300)
        self.assertEqual(limits[2]['limitName'], 'Claude · Fable')
        self.assertEqual(limits[2]['primary']['windowDurationMins'], 10080)

    def test_usage_ignores_malformed_reset_timestamp(self):
        data = normalize_usage({'limits': [{'kind': 'session', 'percent': 15, 'resets_at': 'not-a-timestamp'}]})
        limits = list(data['rateLimitsByLimitId'].values())
        self.assertEqual(len(limits), 1)
        self.assertEqual(limits[0]['primary']['usedPercent'], 15)
        self.assertIsNone(limits[0]['primary']['resetsAt'])

    def test_gemini_usage_converts_remaining_fractions_and_skips_unused_groups(self):
        payload = {
            'status': 'SUCCESS',
            'command': {
                'name': 'usage',
                'data': {
                    'groups': [
                        {
                            'name': 'Gemini Models',
                            'buckets': [
                                {'id': 'gemini-weekly', 'window': 'weekly', 'remaining_fraction': 0.5616, 'reset_time': '2026-12-10T08:49:08Z'},
                                {'id': 'gemini-5h', 'window': '5h', 'remaining_fraction': 0.8744, 'reset_time': '2026-12-04T15:36:59Z'},
                            ],
                        },
                        {
                            'name': 'Claude and GPT models',
                            'buckets': [
                                {'id': '3p-weekly', 'window': 'weekly', 'remaining_fraction': 1, 'reset_time': '1970-01-01T00:00:00Z'},
                                {'id': '3p-5h', 'window': '5h', 'remaining_fraction': 1, 'reset_time': '1970-01-01T00:00:00Z'},
                            ],
                        },
                    ],
                },
            },
        }
        data = normalize_gemini_usage(payload)
        limits = list(data['rateLimitsByLimitId'].values())
        self.assertEqual(len(limits), 1)
        self.assertEqual(limits[0]['limitName'], 'Gemini')
        self.assertEqual(limits[0]['primary']['usedPercent'], 13)
        self.assertEqual(limits[0]['primary']['windowDurationMins'], 300)
        self.assertIsNotNone(limits[0]['primary']['resetsAt'])
        self.assertEqual(limits[0]['secondary']['usedPercent'], 44)
        self.assertEqual(limits[0]['secondary']['windowDurationMins'], 10080)


if __name__ == '__main__':
    unittest.main()
