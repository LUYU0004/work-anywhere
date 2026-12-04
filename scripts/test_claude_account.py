import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'services/bridge'))
from claude_account import normalize_gemini_usage, normalize_models, normalize_usage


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
