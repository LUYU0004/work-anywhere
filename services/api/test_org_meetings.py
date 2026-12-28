"""Organization membership and organization-wide meeting checks."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import orgs
from meetings import MeetingMixin, MeetingStore


class OrgMembershipTests(unittest.TestCase):
    def test_explicit_membership_and_separate_developer_role(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspaces = Path(tmp) / "workspaces.json"
            workspaces.write_text(json.dumps({
                "alice": {"login_name": "alice-login"},
                "bob": {"login_name": "bob-login"},
                "carol": {"bridge_port": 8801},
            }), encoding="utf-8")
            config = Path(tmp) / "orgs.json"
            config.write_text(json.dumps({
                "organizations": [{"name": "Mataria", "members": ["alice", "bob"]}],
                "developers": ["bob"],
            }), encoding="utf-8")
            with patch.object(orgs, "WORKSPACES", workspaces), \
                    patch.object(orgs, "ORGS_CONFIG", config), \
                    patch.object(orgs, "ORG_CONFIG", Path(tmp) / "missing-org.json"):
                self.assertEqual(orgs.org_name(), "Mataria")
                self.assertEqual(orgs.org_for("alice"), "Mataria")
                self.assertEqual(orgs.org_for("bob"), "Mataria")
                self.assertIsNone(orgs.org_for("carol"), "workspace accounts are customers unless explicitly added")
                self.assertIsNone(orgs.org_for("outsider"))
                self.assertEqual(orgs.members("Mataria"), [
                    {"id": "alice", "name": "alice-login"},
                    {"id": "bob", "name": "bob-login"},
                ])
                self.assertEqual(orgs.members("Other"), [])
                self.assertEqual(orgs.developers(), ["bob"])
                self.assertTrue(orgs.is_developer("bob"))
                self.assertFalse(orgs.is_developer("alice"))

    def test_org_name_can_be_configured(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspaces = Path(tmp) / "workspaces.json"
            workspaces.write_text(json.dumps({"alice": {}}), encoding="utf-8")
            config = Path(tmp) / "orgs.json"
            config.write_text(json.dumps({
                "organizations": [{"name": "Acme", "members": ["alice"]}],
            }), encoding="utf-8")
            with patch.object(orgs, "WORKSPACES", workspaces), \
                    patch.object(orgs, "ORGS_CONFIG", config), \
                    patch.object(orgs, "ORG_CONFIG", Path(tmp) / "missing.json"):
                self.assertEqual(orgs.org_for("alice"), "Acme")
                self.assertEqual(orgs.members("Acme"), [{"id": "alice", "name": "alice"}])

    def test_missing_org_config_does_not_put_accounts_into_mataria(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspaces = Path(tmp) / "workspaces.json"
            workspaces.write_text(json.dumps({"alice": {}}), encoding="utf-8")
            with patch.object(orgs, "WORKSPACES", workspaces), \
                    patch.object(orgs, "ORGS_CONFIG", Path(tmp) / "missing-orgs.json"), \
                    patch.object(orgs, "ORG_CONFIG", Path(tmp) / "missing-org.json"):
                self.assertEqual(orgs.org_name(), "Mataria")
                self.assertIsNone(orgs.org_for("alice"))
                self.assertEqual(orgs.members("Mataria"), [])


class OrgMeetingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = MeetingStore(Path(self.tmp.name) / "meetings.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def test_org_member_joins_without_invitation(self):
        created = self.store.create("alice", "machine-1", "p1", org="Mataria")
        self.store.join(created["id"], "bob", "", True, org="Mataria")
        self.store.join(created["id"], "carol", "", True, org="Mataria")
        snap = self.store.snapshot(created["id"], "bob", 0)
        self.assertEqual(snap["org"], "Mataria")
        self.assertIn("alice", snap["members"])
        self.assertIn("carol", snap["members"])

    def test_outsider_needs_invitation_and_only_one_guest(self):
        created = self.store.create("alice", "machine-1", "p1", org="Mataria")
        with self.assertRaises(ValueError):
            self.store.join(created["id"], "outsider1", "", True, org=None)
        with self.assertRaises(ValueError):
            self.store.join(created["id"], "outsider1", "wrong", True, org=None)
        self.store.join(created["id"], "outsider1", created["invite"], True, org=None)
        with self.assertRaises(ValueError):
            self.store.join(created["id"], "outsider2", created["invite"], True, org=None)

    def test_max_members_is_enforced(self):
        created = self.store.create("alice", "machine-1", "p1", org="Mataria", max_members=2)
        self.store.join(created["id"], "bob", "", True, org="Mataria")
        with self.assertRaises(ValueError):
            self.store.join(created["id"], "carol", "", True, org="Mataria")

    def test_org_meeting_list_is_isolated_and_minimal(self):
        created = self.store.create("alice", "machine-1", "p1", org="Mataria")
        self.store.join(created["id"], "bob", "", True, org="Mataria")
        listed = self.store.list_org("Mataria")
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["id"], created["id"])
        self.assertEqual(listed[0]["host"], "alice")
        self.assertEqual(listed[0]["member_count"], 2)
        for secret in ("invite_hash", "signals", "transcript", "plan"):
            self.assertNotIn(secret, listed[0])
        self.assertEqual(self.store.list_org("Other"), [])

    def test_targeted_signals_only_reach_recipient(self):
        created = self.store.create("alice", "machine-1", "p1", org="Mataria")
        self.store.join(created["id"], "alice", "", True, org="Mataria")
        self.store.join(created["id"], "bob", "", True, org="Mataria")
        self.store.join(created["id"], "carol", "", True, org="Mataria")
        self.store.signal(created["id"], "alice", {"type": "offer", "sdp": {}, "to": "bob"})
        bob_signals = self.store.snapshot(created["id"], "bob", 0)["signals"]
        carol_signals = self.store.snapshot(created["id"], "carol", 0)["signals"]
        self.assertEqual([s["from"] for s in bob_signals], ["alice"])
        self.assertEqual(carol_signals, [])
        self.assertNotIn("to", bob_signals[0]["payload"])

    def test_snapshot_and_list_do_not_write_room_rows(self):
        created = self.store.create("alice", "machine-1", "p1", org="Mataria")
        self.store.join(created["id"], "alice", "", True, org="Mataria")
        self.store.join(created["id"], "bob", "", True, org="Mataria")
        with patch.object(MeetingStore, "save", side_effect=AssertionError("read paths must not write")):
            snap = self.store.snapshot(created["id"], "alice", 0)
            listed = self.store.list_org("Mataria")
        self.assertIn("bob", snap["members"])
        self.assertEqual(listed[0]["active_count"], 2)

    def test_snapshot_can_return_only_new_transcript_entries(self):
        created = self.store.create("alice", "machine-1", "p1", org="Mataria")
        self.store.join(created["id"], "alice", "", True, org="Mataria")
        self.store.transcript(created["id"], "alice", "a", "第一句")
        first = self.store.snapshot(created["id"], "alice", 0, transcript_after=0)
        self.assertEqual([t["text"] for t in first["transcript"]], ["第一句"])
        self.assertEqual(first["transcript_cursor"], 1)
        self.store.transcript(created["id"], "alice", "b", "第二句")
        second = self.store.snapshot(created["id"], "alice", 0, transcript_after=first["transcript_cursor"])
        self.assertEqual([t["text"] for t in second["transcript"]], ["第二句"])
        self.assertEqual(second["transcript_cursor"], 2)
        full = self.store.snapshot(created["id"], "alice", 0)
        self.assertEqual([t["text"] for t in full["transcript"]], ["第一句", "第二句"])
        self.assertEqual(full["transcript_cursor"], 2)

    def test_legacy_meeting_without_org_is_mataria(self):
        created = self.store.create("alice", "machine-1", "p1", org="Mataria")
        with self.store.db() as db:
            room = self.store.load(db, created["id"])
            room.pop("org")
            room.pop("max_members", None)
            self.store.save(db, room)
        self.store.join(created["id"], "bob", "", True, org="Mataria")
        snap = self.store.snapshot(created["id"], "bob", 0)
        self.assertEqual(snap["org"], "Mataria")
        self.assertEqual(snap["max_members"], 8)


class MeetingLimitConfigTests(unittest.TestCase):
    def test_default_and_configured_max_members(self):
        from meetings import MeetingMixin
        handler = MeetingMixin()
        with patch.object(handler, "meeting_config", return_value={}):
            self.assertEqual(handler.meeting_max_members(), 8)
        with patch.object(handler, "meeting_config", return_value={"max_members": 4}):
            self.assertEqual(handler.meeting_max_members(), 4)
        with patch.object(handler, "meeting_config", return_value={"max_members": "x"}):
            self.assertEqual(handler.meeting_max_members(), 8)
        with patch.object(handler, "meeting_config", return_value={"max_members": 1}):
            self.assertEqual(handler.meeting_max_members(), 2)


class OrgEndpointTests(unittest.TestCase):
    class Dummy(MeetingMixin):
        def __init__(self, user, store):
            self._user = user
            self.meeting_store = store
            self.sent = None

        def workspace(self):
            return (self._user, {})

        def meeting_config(self):
            return {}

        def send_json(self, code, data):
            self.sent = (code, data)

    def test_org_endpoint_lists_members_and_org_meetings(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspaces = Path(tmp) / "workspaces.json"
            workspaces.write_text(json.dumps({
                "alice": {"login_name": "alice-login"},
                "bob": {"login_name": "bob-login"},
            }), encoding="utf-8")
            orgs_config = Path(tmp) / "orgs.json"
            orgs_config.write_text(json.dumps({
                "organizations": [{"name": "Mataria", "members": ["alice", "bob"]}],
                "developers": ["alice"],
            }), encoding="utf-8")
            store = MeetingStore(Path(tmp) / "meetings.sqlite3")
            created = store.create("alice", "machine-1", "p1", org="Mataria")
            store.join(created["id"], "bob", "", True, org="Mataria")
            with patch.object(orgs, "WORKSPACES", workspaces), \
                    patch.object(orgs, "ORGS_CONFIG", orgs_config), \
                    patch.object(orgs, "ORG_CONFIG", Path(tmp) / "missing.json"):
                handler = self.Dummy("bob", store)
                self.assertTrue(handler.meeting_get("/api/org", None))
                code, data = handler.sent
                self.assertEqual(code, 200)
                self.assertEqual(data["org"], "Mataria")
                self.assertEqual(data["self_name"], "bob-login")
                self.assertEqual([m["name"] for m in data["members"]], ["alice-login", "bob-login"])
                self.assertEqual(len(data["meetings"]), 1)
                self.assertEqual(data["meetings"][0]["host_name"], "alice-login")
                self.assertNotIn("invite_hash", data["meetings"][0])
                self.assertFalse(data["developer"])
                handler.meeting_get("/api/meetings", None)
                code, meetings = handler.sent
                self.assertEqual(code, 200)
                self.assertEqual(len(meetings["meetings"]), 1)


class OrgInviteAndConnectBridgeTests(unittest.TestCase):
    def test_six_digit_invite_single_use_lockout_and_revoke(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workspaces = root / "workspaces.json"
            workspaces.write_text(json.dumps({"alice": {"login_name": "Alice"}, "carol": {}}), encoding="utf-8")
            orgs_config = root / "orgs.json"
            orgs_config.write_text(json.dumps({
                "organizations": [{"id": "mataria", "name": "Mataria", "members": ["alice"]}],
                "developers": ["alice"],
            }), encoding="utf-8")
            state_db = root / "orgs-state.sqlite3"
            with patch.object(orgs, "WORKSPACES", workspaces), \
                    patch.object(orgs, "ORGS_CONFIG", orgs_config), \
                    patch.object(orgs, "ORG_STATE_DB", state_db):
                # Outsider cannot create invite
                with self.assertRaises(PermissionError):
                    orgs.create_invite("carol")
                # Member creates 6-digit invite (stored hashed only)
                inv = orgs.create_invite("alice")
                self.assertRegex(inv["code"], r"^[0-9]{6}$")
                self.assertEqual(inv["org"], "Mataria")
                self.assertNotIn(inv["code"].encode(), state_db.read_bytes())
                self.assertEqual(orgs.active_invite_count("Mataria"), 1)
                # Outsider joins with code; never becomes developer
                joined = orgs.join_with_invite("connect:u1", inv["code"], display_name="bob@co.test")
                self.assertEqual(joined["org"], "Mataria")
                self.assertFalse(joined["already_member"])
                self.assertEqual(orgs.org_for("connect:u1"), "Mataria")
                self.assertFalse(orgs.is_developer("connect:u1"))
                self.assertIn({"id": "connect:u1", "name": "bob@co.test"}, orgs.members("Mataria"))
                # Code is single-use
                with self.assertRaises(ValueError):
                    orgs.join_with_invite("connect:u2", inv["code"], display_name="x@co.test")
                # Brute-force lockout: 5 wrong guesses lock the guessing account, not the invite
                inv2 = orgs.create_invite("alice")
                wrong = "000000" if inv2["code"] != "000000" else "999999"
                for _ in range(orgs.INVITE_MAX_ATTEMPTS):
                    with self.assertRaises(ValueError):
                        orgs.join_with_invite("connect:u2", wrong)
                self.assertEqual(orgs.active_invite_count("Mataria"), 1)
                with self.assertRaisesRegex(ValueError, "尝试次数过多"):
                    orgs.join_with_invite("connect:u2", inv2["code"])
                joined = orgs.join_with_invite("connect:u2b", inv2["code"], display_name="other@co.test")
                self.assertEqual(joined["org"], "Mataria")
                self.assertEqual(orgs.active_invite_count("Mataria"), 0)
                # Explicit revoke
                inv3 = orgs.create_invite("alice")
                self.assertEqual(orgs.revoke_invites("alice"), 1)
                with self.assertRaises(ValueError):
                    orgs.join_with_invite("connect:u3", inv3["code"])

    def test_connect_org_bridge_end_to_end(self):
        import http.client
        import os
        import threading
        import app as api_app
        from web_sessions import SessionStore

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workspaces = root / "workspaces.json"
            workspaces.write_text(json.dumps({"alice": {"login_name": "Alice"}}), encoding="utf-8")
            orgs_config = root / "orgs.json"
            orgs_config.write_text(json.dumps({
                "organizations": [{"id": "mataria", "name": "Mataria", "members": ["alice"]}],
                "developers": ["alice"],
            }), encoding="utf-8")
            secret_file = root / "org-bridge.key"
            secret_file.write_text("test-shared-loopback-secret-123456", encoding="ascii")
            state_db = root / "orgs-state.sqlite3"

            prev = (api_app.WORKSPACES, api_app.Handler.session_store, api_app.Handler.meeting_store,
                    api_app.Handler.team_store, api_app.Handler.machine_names)
            api_app.WORKSPACES = workspaces
            api_app.Handler.session_store = SessionStore(root / "sessions.sqlite3")
            api_app.Handler.meeting_store = MeetingStore(root / "meetings.sqlite3")
            api_app.Handler.team_store = api_app.TeamShareStore(root / "team.sqlite3")
            api_app.Handler.machine_names = api_app.MachineNames(root)
            srv = api_app.ApiHTTPServer(("127.0.0.1", 0), api_app.Handler)
            threading.Thread(target=srv.serve_forever, daemon=True).start()

            def call(method, path, payload=None, **headers):
                conn = http.client.HTTPConnection(*srv.server_address, timeout=5)
                body = json.dumps(payload) if payload is not None else None
                if body is not None:
                    headers.setdefault("Content-Type", "application/json")
                conn.request(method, path, body, headers)
                resp = conn.getresponse()
                res = resp.status, dict(resp.getheaders()), resp.read()
                conn.close()
                return res

            try:
                with patch.object(orgs, "WORKSPACES", workspaces), \
                        patch.object(orgs, "ORGS_CONFIG", orgs_config), \
                        patch.object(orgs, "ORG_STATE_DB", state_db), \
                        patch.dict(os.environ, VOICEIDE_ORG_BRIDGE_SECRET=str(secret_file)):
                    # Internal bridge rejects missing/wrong secret
                    self.assertEqual(call("GET", "/api/internal/org/status?user=connect:u99")[0], 404)
                    # Alice generates 6-digit invite via public /api/org/invites
                    st, _, raw = call("POST", "/api/org/invites", {},
                                      Origin=api_app.ALLOWED_ORIGIN,
                                      **{"X-WorkAnywhere-User": "alice"})
                    self.assertEqual(st, 200)
                    code = json.loads(raw)["code"]
                    # Connect user joins via internal loopback bridge
                    st, _, raw = call("POST", "/api/internal/org/join",
                                      {"user_id": "connect:u99", "display_name": "colleague@co.test", "code": code},
                                      **{"X-WorkAnywhere-Org-Secret": "test-shared-loopback-secret-123456"})
                    self.assertEqual(st, 200)
                    joined = json.loads(raw)
                    self.assertEqual(joined["org"], "Mataria")
                    cookie_pair = joined["session_cookie"].split(";")[0]
                    # Cookie authenticates via /api/auth/verify as connect:u99
                    st, hdrs, _ = call("GET", "/api/auth/verify", Cookie=cookie_pair)
                    self.assertEqual(st, 204)
                    self.assertEqual(hdrs["X-WorkAnywhere-User"], "connect:u99")
                    # connect:u99 can read /api/org (non-developer, connect_member=True)
                    st, _, raw = call("GET", "/api/org", **{"X-WorkAnywhere-User": "connect:u99"})
                    self.assertEqual(st, 200)
                    org_data = json.loads(raw)
                    self.assertEqual(org_data["org"], "Mataria")
                    self.assertFalse(org_data["developer"])
                    self.assertTrue(org_data["connect_member"])
                    # connect:u99 hitting / redirects seamlessly back to /connect/
                    st, hdrs, _ = call("GET", "/", **{"X-WorkAnywhere-User": "connect:u99"})
                    self.assertEqual(st, 303)
                    self.assertEqual(hdrs["Location"], "/connect/")
                    # connect:u99 cannot access owner-only routes
                    st, _, _ = call("GET", "/api/projects", **{"X-WorkAnywhere-User": "connect:u99"})
                    self.assertEqual(st, 403)
            finally:
                srv.shutdown()
                srv.server_close()
                (api_app.WORKSPACES, api_app.Handler.session_store, api_app.Handler.meeting_store,
                 api_app.Handler.team_store, api_app.Handler.machine_names) = prev


if __name__ == "__main__":
    unittest.main()
