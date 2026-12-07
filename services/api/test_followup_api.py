import http.client
import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import app
from followup import Followups

THREAD = "11111111-2222-3333-4444-555555555555"
RUNNING = "22222222-2222-3333-4444-555555555555"
NOW = time.time()


class FakeBridge(BaseHTTPRequestHandler):
    requests = []
    # A CLI bridge (claude_bridge.py) lists itself as 'multi'; None leaves the field out, as the desktop bridge does.
    provider = "multi"

    def do_GET(self):
        type(self).requests.append((self.path, self.headers.get("X-Voiceide-Bridge-Token")))
        if self.path == "/projects":
            data = {"projects": [{"id": "p1", "name": "P1", "threads": [
                {"id": THREAD, "title": "部署", "updated_at": NOW - 60, "status": {"type": "idle"}},
                {"id": RUNNING, "title": "跑着", "updated_at": NOW - 30, "status": {"type": "active"}}]}]}
            if type(self).provider:
                data["provider"] = type(self).provider
        elif self.path == f"/threads/{THREAD}?limit=20":
            data = {"messages": [{"id": "u", "role": "user", "text": "能部署吗？"},
                                 {"id": "a", "role": "assistant", "phase": "final_answer", "text": "要我现在部署吗？"}],
                    "next_cursor": None}
        else:
            data = {"error": "Not found"}
        body = json.dumps(data).encode()
        self.send_response(200 if "error" not in data else 404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class FakeJudge:
    calls = 0

    def judge(self, last_user, final_reply):
        type(self).calls += 1
        return "confirm", {"confirm": 0.8}


def unused_port():
    import socket
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class FollowupApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        token = root / "bridge-token"
        token.write_text("secret", encoding="ascii")
        cls.bridge = app.ApiHTTPServer(("127.0.0.1", 0), FakeBridge)
        threading.Thread(target=cls.bridge.serve_forever, daemon=True).start()
        port = cls.bridge.server_address[1]
        cls.previous = app.WORKSPACES, app.Handler.followups
        app.WORKSPACES = root / "workspaces.json"
        app.WORKSPACES.write_text(json.dumps({
            "alice": {"bridge_port": port, "bridge_token_file": str(token)},
            "bob": {"bridge_port": unused_port(), "bridge_token_file": str(token)},
            "carol": {},
            "gina": {"machines": [{"id": "217", "bridge_port": port, "bridge_token_file": str(token)},
                                  {"id": "218", "bridge_port": unused_port(), "bridge_token_file": str(token)}]}}))
        cls.server = app.ApiHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        for server in (cls.server, cls.bridge):
            server.shutdown()
            server.server_close()
        app.WORKSPACES, app.Handler.followups = cls.previous
        cls.tmp.cleanup()

    def setUp(self):
        self.store = tempfile.TemporaryDirectory()
        self.addCleanup(self.store.cleanup)
        app.Handler.followups = self.followups = Followups(Path(self.store.name), FakeJudge(), app.bridge_fetch, start=False)
        FakeBridge.requests, FakeJudge.calls, FakeBridge.provider = [], 0, "multi"

    def request(self, path, method="GET", body=None, user="alice", **headers):
        if user is not None:
            headers["X-WorkAnywhere-User"] = user
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        conn.request(method, path, body, headers)
        response = conn.getresponse()
        result = response.status, json.loads(response.read() or b"null")
        conn.close()
        return result

    def threads(self, user="alice", path="/api/codex/projects"):
        status, data = self.request(path, user=user)
        self.assertEqual(status, 200)
        return {t["id"]: t.get("followup") for t in data["projects"][0]["threads"]}

    def done(self, payload, user="alice", path=f"/api/codex/threads/{THREAD}/followup", **headers):
        headers = {"Origin": app.ALLOWED_ORIGIN, "Content-Type": "application/json", **headers}
        body = payload if isinstance(payload, (str, bytes)) else json.dumps(payload)
        return self.request(path, "POST", body, user, **headers)

    def judged(self, user="alice", path="/api/codex/projects"):
        self.threads(user, path)
        self.followups.drain()
        return self.threads(user, path)

    def test_listing_carries_followup_once_judged(self):
        self.assertEqual(self.threads(), {THREAD: None, RUNNING: None})
        self.followups.drain()
        self.assertIn((f"/threads/{THREAD}?limit=20", "secret"), FakeBridge.requests)
        shown = self.threads()
        self.assertEqual(shown[THREAD]["kind"], "confirm")
        self.assertIsNone(shown[RUNNING])
        self.assertEqual(FakeJudge.calls, 1)

    def test_done_hides_it_for_that_login_only(self):
        rev = self.judged()[THREAD]["rev"]
        self.assertEqual(self.done({"rev": rev}), (200, {"ok": True}))
        self.assertIsNone(self.threads()[THREAD])
        # Another login on the same bridge still sees it, and so does this login on a different rev.
        self.assertEqual(self.threads("gina", "/api/codex/projects?machine=217")[THREAD]["rev"], rev)
        self.assertEqual(self.done({"rev": "older"}, **{"Content-Type": "application/json; charset=utf-8"})[0], 200)
        self.assertEqual(self.threads()[THREAD]["rev"], rev)
        # Without an Origin header, as on the other POST routes.
        self.assertEqual(self.request(f"/api/codex/threads/{THREAD}/followup", "POST", json.dumps({"rev": rev}), "alice",
                                      **{"Content-Type": "application/json"})[0], 200)
        self.assertIsNone(self.threads()[THREAD])

    def test_done_is_per_machine(self):
        rev = self.judged("gina", "/api/codex/projects?machine=217")[THREAD]["rev"]
        self.assertEqual(self.done({"rev": rev}, "gina", f"/api/codex/threads/{THREAD}/followup?machine=218")[0], 200)
        self.assertEqual(self.threads("gina", "/api/codex/projects?machine=217")[THREAD]["rev"], rev)
        self.assertEqual(self.done({"rev": rev}, "gina", f"/api/codex/threads/{THREAD}/followup?machine=217")[0], 200)
        self.assertIsNone(self.threads("gina", "/api/codex/projects?machine=217")[THREAD])

    def test_rejects_invalid_requests(self):
        for payload in ("{", "[]", '"r"', {}, {"rev": ""}, {"rev": "r" * 65}, {"rev": 1}, {"rev": None},
                        {"rev": "r", "pad": "x" * 2048}):
            self.assertEqual(self.done(payload)[0], 400, payload)
        self.assertEqual(self.done({"rev": "r"}, Origin="https://evil.example")[0], 403)
        self.assertEqual(self.done({"rev": "r"}, **{"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.done({"rev": "r"}, user=None)[0], 401)
        self.assertEqual(self.done({"rev": "r"}, user="mallory")[0], 401)
        self.assertEqual(self.done({"rev": "r"}, "gina", f"/api/codex/threads/{THREAD}/followup?machine=219"),
                         (404, {"error": "没有这台机器", "machines": [{"id": "217", "label": "217"}, {"id": "218", "label": "218"}]}))
        self.assertEqual(self.done({"rev": "r"}, path="/api/codex/threads/not-a-thread/followup")[0], 404)
        self.assertEqual(self.done({"rev": "r"}, "carol")[0], 503)
        self.assertEqual(self.followups.done.get("alice"), {})
        self.assertEqual(self.followups.done.get("gina"), {})

    def test_offline_machine_lists_as_before(self):
        status, data = self.request("/api/codex/projects", user="bob")
        self.assertEqual(status, 503)
        self.assertNotIn("projects", data)
        self.followups.drain()
        self.assertEqual(FakeBridge.requests, [])

    def test_desktop_workspace_is_never_judged(self):
        # The admin's Windows Codex Desktop workspace: its listing says 'codex', or nothing at all.
        for provider in ("codex", None):
            with self.subTest(provider=provider):
                FakeBridge.provider, FakeBridge.requests = provider, []
                self.assertEqual(self.judged(), {THREAD: None, RUNNING: None})
                status, data = self.request("/api/codex/projects")
                self.assertEqual(status, 200)
                self.assertFalse(any("followup" in t for t in data["projects"][0]["threads"]))
                self.assertEqual(FakeBridge.requests, [("/projects", "secret")] * 3, "no history read to judge")
                self.assertEqual(FakeJudge.calls, 0)
        # The same sessions on a CLI listing are judged.
        FakeBridge.provider = "multi"
        self.assertEqual(self.judged()[THREAD]["kind"], "confirm")

    def test_without_config_the_feature_is_off(self):
        app.Handler.followups = None
        self.assertEqual(self.threads(), {THREAD: None, RUNNING: None})
        status, data = self.request("/api/codex/projects")
        self.assertFalse(any("followup" in t for t in data["projects"][0]["threads"]))
        self.assertEqual(self.done({"rev": "r"}), (404, {"error": "Not found"}))
        self.assertEqual(FakeBridge.requests, [("/projects", "secret")] * 2)


if __name__ == "__main__":
    unittest.main()
