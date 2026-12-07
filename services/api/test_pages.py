import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

import app


class PageTests(unittest.TestCase):
    """The admin's desktop workspace keeps index.html, which he maintains; CLI workspaces get cli.html."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        token = root / "token"
        token.write_text("secret", encoding="ascii")
        machine = {"bridge_port": 18999, "bridge_token_file": str(token)}
        cls.previous = app.WORKSPACES, app.ROOT
        app.WORKSPACES = root / "workspaces.json"
        app.WORKSPACES.write_text(json.dumps({app.OWNER_USER: machine, "jonty": {"machines": [{"id": "217", **machine}]},
                                              "pinned": {**machine, "page": "index"}, "chosen": {**machine, "page": "cli"}}))
        app.ROOT = root
        (root / "apps" / "mobile").mkdir(parents=True)
        (root / "apps" / "mobile" / "index.html").write_text("<!doctype html>desktop", encoding="utf-8")
        cls.cli = root / "apps" / "mobile" / "cli.html"
        cls.server = app.ApiHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        app.WORKSPACES, app.ROOT = cls.previous
        cls.tmp.cleanup()

    def page(self, user):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        conn.request("GET", "/", headers={"X-WorkAnywhere-User": user})
        response = conn.getresponse()
        body = response.read().decode("utf-8")
        conn.close()
        return response.status, body

    def test_each_workspace_gets_its_page(self):
        self.cli.write_text("<!doctype html>cli", encoding="utf-8")
        self.addCleanup(self.cli.unlink)
        self.assertEqual(self.page(app.OWNER_USER), (200, "<!doctype html>desktop"))
        self.assertEqual(self.page("jonty"), (200, "<!doctype html>cli"))
        self.assertEqual(self.page("pinned"), (200, "<!doctype html>desktop"))
        self.assertEqual(self.page("chosen"), (200, "<!doctype html>cli"))

    def test_without_cli_page_everyone_gets_index(self):
        self.assertEqual(self.page("jonty"), (200, "<!doctype html>desktop"))

    def test_page_kind(self):
        self.assertEqual(app.workspace_page(app.OWNER_USER, {}), "index")
        self.assertEqual(app.workspace_page("jonty", {}), "cli")
        self.assertEqual(app.workspace_page(app.OWNER_USER, {"page": "cli"}), "cli")
        self.assertEqual(app.workspace_page("jonty", {"page": "other"}), "cli")


if __name__ == "__main__":
    unittest.main()
