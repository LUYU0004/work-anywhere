"""Isolated checks for the already-live owner handoff implementation."""
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

import workanywhere_identity as identity
import sprout_auth


class OwnerIdentityTests(unittest.TestCase):
    def test_ticket_integrity_audience_and_single_use(self):
        with tempfile.TemporaryDirectory() as directory, sqlite3.connect(':memory:') as db:
            key = Path(directory) / 'test.key'; key.write_bytes(b'test-only-handoff-key')
            with patch.object(identity, 'KEY_PATH', key):
                ticket = identity.issue('workanywhere')
                with self.assertRaises(ValueError): identity.consume(ticket, 'sprout', db)
                with self.assertRaises(ValueError): identity.consume(ticket + 'x', 'workanywhere', db)
                self.assertEqual(identity.consume(ticket, 'workanywhere', db)['wa_user'], identity.OWNER_WA)
                with self.assertRaises(ValueError): identity.consume(ticket, 'workanywhere', db)

    def test_expired_ticket_cannot_create_session(self):
        with tempfile.TemporaryDirectory() as directory, sqlite3.connect(':memory:') as db:
            key = Path(directory) / 'test.key'; key.write_bytes(b'test-only-handoff-key')
            with patch.object(identity, 'KEY_PATH', key):
                with patch.object(identity.time, 'time', return_value=100): ticket = identity.issue('workanywhere')
                with patch.object(identity.time, 'time', return_value=161), self.assertRaises(ValueError):
                    identity.consume(ticket, 'workanywhere', db)

    def test_origin_and_other_signed_in_account_are_not_replaced(self):
        handler = Mock(allowed_origin='https://workanywhere.test')
        handler.headers = {'Origin': 'https://wrong.test', 'Content-Type': 'application/json'}
        self.assertTrue(sprout_auth.handle(handler, '/api/auth/sprout-session'))
        self.assertEqual(handler.send_json.call_args.args[0], 403)
        handler.headers = {'Origin': handler.allowed_origin, 'Content-Type': 'application/json', 'Content-Length': '2'}
        handler.rfile = io.BytesIO(b'{}'); handler.session_user.return_value = 'another-user'
        self.assertTrue(sprout_auth.handle(handler, '/api/auth/sprout-session'))
        self.assertEqual(handler.send_json.call_args.args[0], 403)
        handler.session_store.create.assert_not_called()

    def test_nginx_allows_logged_out_sprout_login_exchange(self):
        site = (Path(__file__).resolve().parents[2] / 'deploy/996.nginx').read_text(encoding='utf-8')
        lines = {line.strip().split()[2]: line for line in site.splitlines()
                 if line.strip().startswith('location = /api/auth/') and len(line.strip().split()) > 2}
        for path in ('/api/auth/sprout-session', '/api/auth/sprout-password'):
            self.assertIn(path, lines)
            self.assertNotIn('auth_request', lines[path])
            self.assertIn('X-WorkAnywhere-User ""', lines[path])
            self.assertIn('X-WorkAnywhere-Login ""', lines[path])
        self.assertNotIn('/api/auth/sprout-ticket', lines)


if __name__ == '__main__':
    unittest.main()
