import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import team_share


class FakeMachineNames:
    def get(self, login):
        return {"default": "我的电脑"} if login == "wanli" else {}


class DummyHandler(team_share.TeamShareMixin):
    allowed_origin = "https://example.test"

    def __init__(self, user, store, body=None, own=None):
        self._user = user
        self.team_store = store
        self.machine_names = FakeMachineNames()
        self._own = own if own is not None else ([{"id": "default", "label": "default"}] if user == "wanli" else [])
        raw = json.dumps(body).encode("utf-8") if body is not None else b""
        self.rfile = io.BytesIO(raw)
        self.headers = {"Content-Type": "application/json", "Content-Length": str(len(raw))}
        self.last = None

    def workspace(self):
        return (self._user, {})

    def own_machines(self):
        return list(self._own)

    def send_json(self, status, data):
        self.last = (status, data)
        return status, data


class TeamShareTests(unittest.TestCase):
    def test_store_lifecycle_and_host_invisibility(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = team_share.TeamShareStore(Path(tmp) / "team.sqlite3")
            share = store.upsert_share("wanli", "default", "yuhao", ["gemini"], "Wanli Gemini")
            self.assertEqual(share["host_user"], "wanli")
            self.assertEqual(share["guest_user"], "yuhao")
            self.assertEqual(share["providers"], ["gemini"])
            self.assertEqual(share["project_name"], "wa-team-yuhao")
            self.assertTrue(share["machine_id"].startswith("team-"))

            # Thread & job ownership isolation
            tid = "11111111-1111-4111-8111-111111111111"
            other_tid = "22222222-2222-4222-8222-222222222222"
            jid = "a" * 32
            store.record_thread(tid, share, "gemini")
            store.record_job(jid, share, tid)

            self.assertTrue(store.owns_thread("yuhao", share["id"], tid))
            self.assertFalse(store.owns_thread("jianguo", share["id"], tid))
            self.assertFalse(store.owns_thread("yuhao", share["id"], other_tid))
            self.assertTrue(store.owns_job("yuhao", share["id"], jid))
            self.assertFalse(store.owns_job("jianguo", share["id"], jid))

            # Host completely hides guest threads and sandbox project
            self.assertIn(tid, store.host_hidden_thread_ids("wanli", "default"))
            self.assertIn("wa-team-yuhao", store.host_hidden_project_names("wanli", "default"))

            # Revoke share: guest loses access immediately, host STILL hides historical guest threads/folder
            self.assertTrue(store.revoke_share("wanli", share["id"]))
            self.assertIsNone(store.get_share_for_guest("yuhao", share["id"]))
            self.assertIn(tid, store.host_hidden_thread_ids("wanli", "default"))
            self.assertIn("wa-team-yuhao", store.host_hidden_project_names("wanli", "default"))

    def test_api_grant_list_and_revoke(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = team_share.TeamShareStore(Path(tmp) / "team.sqlite3")
            known = {"wanli": {}, "yuhao": {}, "jianguo": {}}
            with patch.object(DummyHandler, "_team_known_users", return_value=known):
                # Cannot share to self
                h = DummyHandler("wanli", store, {"guest_user": "wanli", "host_machine": "default", "providers": ["gemini"]})
                self.assertTrue(h.team_post("/api/team/shares"))
                self.assertEqual(h.last[0], 400)

                # Valid share
                h = DummyHandler("wanli", store, {"guest_user": "yuhao", "host_machine": "default", "providers": ["gemini", "codex"], "label": "Wanli Team"})
                self.assertTrue(h.team_post("/api/team/shares"))
                self.assertEqual(h.last[0], 200)
                share_id = h.last[1]["share"]["id"]
                self.assertEqual(len(h.last[1]["outgoing"]), 1)

                # Guest sees it in incoming
                g = DummyHandler("yuhao", store)
                self.assertTrue(g.team_get("/api/team/shares"))
                self.assertEqual(g.last[0], 200)
                self.assertEqual(len(g.last[1]["incoming"]), 1)
                self.assertEqual(g.last[1]["incoming"][0]["label"], "Wanli Team")

                # Guest cannot revoke host's share
                g_rev = DummyHandler("yuhao", store, {})
                self.assertTrue(g_rev.team_post(f"/api/team/shares/{share_id}/revoke"))
                self.assertEqual(g_rev.last[0], 404)

                # Host revokes share
                h_rev = DummyHandler("wanli", store, {})
                self.assertTrue(h_rev.team_post(f"/api/team/shares/{share_id}/revoke"))
                self.assertEqual(h_rev.last[0], 200)
                self.assertEqual(len(h_rev.last[1]["outgoing"]), 0)


if __name__ == "__main__":
    unittest.main()
