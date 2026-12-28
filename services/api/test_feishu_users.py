import tempfile
import unittest
from pathlib import Path

import feishu


class FeishuUserDirectoryTests(unittest.TestCase):
    def test_legacy_ascii_names_keep_existing_directory(self):
        self.assertEqual(feishu._user_dir_name('alice'), 'alice')
        self.assertEqual(feishu._user_dir_name('chen-feng_01.x'), 'chen-feng_01.x')

    def test_non_ascii_and_colon_users_get_safe_distinct_directories(self):
        for user in ('陈峰', 'connect:u1', 'a/b', 'a\\b', 'user with space', 'user@example.com'):
            name = feishu._user_dir_name(user)
            self.assertTrue(name.startswith('~'))
            self.assertRegex(name, r'^~[0-9a-f]{32}$')
        self.assertNotEqual(feishu._user_dir_name('connect:u1'), feishu._user_dir_name('connect_u1'))
        self.assertNotEqual(feishu._user_dir_name('陈峰'), feishu._user_dir_name('李四'))

    def test_rejects_empty_dot_and_nul_users(self):
        for user in ('', '.', '..', 'a\x00b', None):
            with self.assertRaises(ValueError):
                feishu._user_dir_name(user)

    def test_service_isolates_non_ascii_and_colon_users(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = feishu.FeishuService(Path(tmp), binary=str(Path(tmp) / 'missing-lark-cli'))
            root, env = service._user_env('陈峰')
            self.assertEqual(root.parent, Path(tmp))
            self.assertTrue(root.name.startswith('~'))
            self.assertTrue((root / 'home').is_dir())
            self.assertEqual(Path(env['HOME']), root / 'home')
            other_root, _ = service._user_env('connect:u1')
            self.assertNotEqual(root, other_root)
            self.assertIn('installed', service.status('陈峰'))
            code, data = service.config_remove('陈峰')
            self.assertEqual(code, 200)
            self.assertTrue(data['ok'])


if __name__ == '__main__':
    unittest.main()
