"""End-to-end private preview smoke test; runs one read-only Codex task."""

import base64
import json
import sys
import time
import urllib.request

base = "https://996.oridock.com"
code = sys.stdin.readline().rstrip("\r\n")
if not code:
    raise SystemExit("Pass the access password on stdin")
auth = base64.b64encode(f"lipengwan267:{code}".encode()).decode()


def request(path: str, payload: dict | None = None) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode() if payload else None
    headers = {"Authorization": "Basic " + auth}
    if body:
        headers.update({"Content-Type": "application/json", "Origin": base})
    req = urllib.request.Request(base + path, data=body, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.loads(response.read())


task = request("/api/tasks", {"project_id": "voice-ide", "confirmed": True,
                              "task": "请只读 README.md，用一句话概括这个项目。不要修改文件。"})
task_id = task["task_id"]
print("task_id", task_id, flush=True)
for _ in range(45):
    status = request("/api/tasks/" + task_id)
    if status["status"] in ("completed", "failed", "timed_out", "cancelled"):
        break
    time.sleep(2)
else:
    raise RuntimeError("Task did not finish within 90 seconds")

events = request("/api/tasks/" + task_id + "/events")
diff = request("/api/tasks/" + task_id + "/diff")
print("status", status["status"], "events", len(events["events"]), flush=True)
print("final_message", status.get("final_message", ""), flush=True)
assert status["status"] == "completed", status
assert status.get("last_event") == "turn.completed"
assert not diff["files"].strip() and not diff["diff"].strip()
