"""Offline smoke test for the CLI boundary; no model request is made."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from codex_runner import run_task


@unittest.skipIf(os.name == "nt", "The fake executable uses a Unix shebang")
class RunnerTest(unittest.TestCase):
    def test_confirmed_task_reaches_cli_and_events_are_saved(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            repo = base / "project"
            repo.mkdir()
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            (repo / "README.md").write_text("Demo\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "README.md"], check=True)
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=Test", "-c",
                            "user.email=test@example.invalid", "commit", "-qm", "init"], check=True)
            registry = base / "registry.json"
            registry.write_text(json.dumps({"demo": str(repo)}), encoding="utf-8")
            fake = base / "codex"
            fake.write_text("#!/usr/bin/env python3\n"
                            "import json, pathlib, sys\n"
                            "assert sys.argv[1] == 'exec'\n"
                            "cwd = pathlib.Path(sys.argv[sys.argv.index('-C') + 1])\n"
                            "(cwd / 'received.txt').write_text(sys.stdin.read())\n"
                            "print(json.dumps({'type':'thread.started','thread_id':'test-thread'}), flush=True)\n"
                            "print(json.dumps({'type':'turn.completed'}), flush=True)\n",
                            encoding="utf-8")
            fake.chmod(0o755)

            result = run_task(project_id="demo", task="请修复登录页面", registry=registry,
                              runtime=base / "runtime", codex_binary=str(fake),
                              timeout_seconds=10)
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["codex_thread_id"], "test-thread")
            self.assertEqual((Path(result["worktree"]) / "received.txt").read_text(),
                             "请修复登录页面")
            artifact = base / "runtime" / "artifacts" / result["task_id"]
            self.assertEqual(len(artifact.joinpath("events.jsonl").read_text().splitlines()), 2)
            self.assertTrue(result["branch"].startswith("codex/task-"))


if __name__ == "__main__":
    unittest.main()
