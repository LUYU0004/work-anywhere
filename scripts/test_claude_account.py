import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'services/bridge'))
from claude_account import normalize_models, normalize_usage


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


if __name__ == '__main__':
    unittest.main()
