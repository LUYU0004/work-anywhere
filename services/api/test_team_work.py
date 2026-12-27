"""Organization-scoped Team Work: rooms, requests and access boundaries."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import orgs
import team_work


class TeamWorkTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.workspaces = self.root / "workspaces.json"
        self.workspaces.write_text(json.dumps({
            "alice": {"login_name": "alice-login"},
            "bob": {"login_name": "bob-login"},
            "carol": {},
            "dave": {},
        }), encoding="utf-8")
        self.orgs_config = self.root / "orgs.json"
        self.orgs_config.write_text(json.dumps({
            "organizations": [{"name": "Mataria", "members": ["alice", "bob", "carol"]}],
            "developers": ["alice"],
        }), encoding="utf-8")
        self.org_patch = patch.object(orgs, "WORKSPACES", self.workspaces)
        self.cfg_patch = patch.object(orgs, "ORGS_CONFIG", self.orgs_config)
        self.legacy_cfg_patch = patch.object(orgs, "ORG_CONFIG", self.root / "missing-org.json")
        self.org_patch.start()
        self.cfg_patch.start()
        self.legacy_cfg_patch.start()
        self.service = team_work.TeamWork(self.root / "team-work.sqlite3")

    def tearDown(self):
        self.org_patch.stop()
        self.cfg_patch.stop()
        self.legacy_cfg_patch.stop()
        self.tmp.cleanup()

    def test_catalog_lists_org_members_and_org_name(self):
        data = self.service.catalog("alice")
        self.assertEqual(data["org"], "Mataria")
        self.assertEqual(data["user"], "alice")
        self.assertEqual([u["id"] for u in data["users"]], ["bob", "carol"])
        self.assertEqual({u["id"]: u["name"] for u in data["users"]}, {"bob": "bob-login", "carol": "carol"})

    def test_room_and_request_require_org_members(self):
        room = self.service.create("alice", "room", {"title": "发布讨论", "members": ["bob"]})
        with self.service.db() as db:
            row = self.service.read(db, room["id"], "alice", "room")
        self.assertEqual(row["org"], "Mataria")
        self.assertEqual(row["members"], ["alice", "bob"])
        with self.assertRaises(team_work.TeamWorkError) as error:
            self.service.create("alice", "room", {"title": "x", "members": ["outsider"]})
        self.assertEqual(error.exception.status, 400)
        with self.assertRaises(team_work.TeamWorkError):
            self.service.create("alice", "request", {"recipient": "outsider", "text": "hello"})

    def test_workspace_customer_outside_org_is_not_mataria(self):
        self.assertIsNone(orgs.org_for("dave"))
        with self.assertRaises(team_work.TeamWorkError) as error:
            self.service.create("dave", "room", {"title": "x", "members": ["alice"]})
        self.assertEqual(error.exception.status, 403)
        self.assertTrue(orgs.is_developer("alice"))
        self.assertFalse(orgs.is_developer("bob"))

    def test_room_messages_and_member_isolation(self):
        room = self.service.create("alice", "room", {"title": "发布讨论", "members": ["bob"]})
        self.service.append_message("alice", room["id"], {"text": "先看接口"})
        self.service.append_message("bob", room["id"], {"text": "我来补测试"})
        listed = self.service.catalog("alice")
        entry = next(item for item in listed["items"] if item["id"] == room["id"])
        self.assertEqual(entry["message_count"], 2)
        self.assertEqual(entry["last_text"], "我来补测试")
        self.assertNotIn("messages", entry)
        with self.assertRaises(team_work.TeamWorkError) as error:
            self.service.append_message("carol", room["id"], {"text": "我不在房间"})
        self.assertEqual(error.exception.status, 404)

    def test_request_flow_and_return_note(self):
        created = self.service.create("alice", "request", {"recipient": "bob", "text": "请帮我核对发布清单"})
        with self.service.db() as db:
            row = self.service.read(db, created["id"], "bob", "request")
        self.assertEqual(row["state"], "pending")
        self.assertEqual(self.service.request(None, "bob", created["id"], "return", {"note": "补充环境说明"}), {"state": "returned"})
        with self.service.db() as db:
            row = self.service.read(db, created["id"], "alice", "request")
        self.assertEqual(row["note"], "补充环境说明")
        with self.assertRaises(team_work.TeamWorkError) as error:
            self.service.request(None, "alice", created["id"], "confirm", {"confirmed": True})
        self.assertEqual(error.exception.status, 403)

    def test_dispatch_marks_submitted_when_router_routes(self):
        created = self.service.create("alice", "request", {"recipient": "bob", "text": "帮我跑测试"})
        with self.service.db() as db:
            row = self.service.read(db, created["id"], "bob", "request")
        row["state"] = "dispatching"
        handler = type("Handler", (), {
            "super_agent_store": None, "lookup_workspace": None,
            "super_agent_workspace_machines": None, "super_agent_bridge_request": None,
            "team_store": None, "machine_names": None, "archive_store": None,
        })()
        with patch.object(team_work, "route_inbox_message", return_value={"status": "routed", "reason": "已转交"}):
            self.service.dispatch(handler, row)
        with self.service.db() as db:
            after = self.service.read(db, created["id"], "bob", "request")
        self.assertEqual(after["state"], "submitted")
        self.assertEqual(after["result"], "已转交")

    def test_non_org_user_cannot_use_team_handle(self):
        class Handler:
            allowed_origin = "https://example.test"
            headers = {}
            rfile = io.BytesIO()
            def workspace(self): return ("outsider", {})
            def send_json(self, code, data): self.sent = (code, data)
            def send_file(self, *args): self.sent = ("file", args)
        handler = Handler()
        self.assertTrue(self.service.handle(handler, "/api/team/work", self.root))
        self.assertEqual(handler.sent[0], 403)

    def test_catalog_handle_returns_org_and_users(self):
        class Handler:
            allowed_origin = "https://example.test"
            headers = {}
            rfile = io.BytesIO()
            def workspace(self): return ("alice", {})
            def send_json(self, code, data): self.sent = (code, data)
            def send_file(self, *args): self.sent = ("file", args)
        handler = Handler()
        self.assertTrue(self.service.handle(handler, "/api/team/work", self.root))
        code, data = handler.sent
        self.assertEqual(code, 200)
        self.assertEqual(data["org"], "Mataria")
        self.assertEqual([u["id"] for u in data["users"]], ["bob", "carol"])

    def test_team_page_and_asset_routes(self):
        (self.root / "apps" / "mobile").mkdir(parents=True)
        (self.root / "apps" / "mobile" / "team.html").write_text("<html>team</html>", encoding="utf-8")
        (self.root / "apps" / "mobile" / "team.js").write_text("// team", encoding="utf-8")
        class Handler:
            allowed_origin = "https://example.test"
            headers = {}
            rfile = io.BytesIO()
            def workspace(self): return ("alice", {})
            def send_file(self, path, content_type): self.sent = (str(path), content_type)
            def send_json(self, code, data): self.sent = (code, data)
        handler = Handler()
        self.assertTrue(self.service.handle(handler, "/team", self.root))
        self.assertTrue(handler.sent[0].endswith("team.html"))
        self.assertTrue(self.service.handle(handler, "/assets/team.js", self.root))
        self.assertTrue(handler.sent[0].endswith("team.js"))


if __name__ == "__main__":
    unittest.main()
