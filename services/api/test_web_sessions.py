import hashlib
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from web_sessions import (COOKIE_NAME, REMEMBER_SECONDS, SESSION_SECONDS,
                          SessionStore, cookie_token, session_cookie)


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "sessions.sqlite3"
        self.now = 1_800_000_000
        self.store = SessionStore(self.path, lambda: self.now)

    def test_persists_across_restart_without_storing_bearer_token(self):
        token = self.store.create("alice", True)
        self.assertEqual(SessionStore(self.path, lambda: self.now).user(token), "alice")
        with sqlite3.connect(self.path) as db:
            row = db.execute("SELECT * FROM sessions").fetchone()
        self.assertEqual(row, (hashlib.sha256(token.encode()).hexdigest(), "alice",
                               self.now + REMEMBER_SECONDS))
        self.assertNotIn(token.encode(), self.path.read_bytes())
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)

    def test_expiry_and_revoke_are_enforced_for_each_device(self):
        alice_phone = self.store.create("alice", True)
        alice_browser = self.store.create("alice", True)
        bob = self.store.create("bob", False)
        self.store.revoke(alice_phone)
        self.assertIsNone(self.store.user(alice_phone))
        self.assertEqual(self.store.user(alice_browser), "alice")
        self.assertEqual(self.store.user(bob), "bob")
        self.now += SESSION_SECONDS
        self.assertIsNone(self.store.user(bob))
        self.assertEqual(self.store.user(alice_browser), "alice")
        self.now += REMEMBER_SECONDS
        self.assertIsNone(self.store.user(alice_browser))

    def test_invalid_and_unknown_tokens_fail_closed(self):
        self.store.create("alice", True)
        for token in (None, "", "x" * 43, "../sessions", "' OR 1=1", "x" * 10000):
            self.assertIsNone(self.store.user(token))
            self.store.revoke(token)

    def test_cookie_security_and_lifetimes(self):
        token = self.store.create("alice", True)
        remembered = session_cookie(token, True)
        for flag in ("Secure", "HttpOnly", "SameSite=Lax", "Path=/", "Max-Age=2592000"):
            self.assertIn(flag, remembered)
        self.assertNotIn("Domain=", remembered)
        self.assertNotIn("Max-Age=", session_cookie(token, False))
        self.assertIn("Max-Age=0", session_cookie(""))
        self.assertEqual(cookie_token(f"other=value; {COOKIE_NAME}={token}"), token)
        for value in (None, "", f"{COOKIE_NAME}=bad", f'{COOKIE_NAME}="unterminated'):
            self.assertIsNone(cookie_token(value))


if __name__ == "__main__":
    unittest.main()
