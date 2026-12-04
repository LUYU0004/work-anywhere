"""Check the private 996 site without printing its access code."""

import base64
import json
import sys
import urllib.error
import urllib.request

code = sys.stdin.readline().rstrip("\r\n")
if not code:
    raise SystemExit("Pass the access password on stdin")
auth = base64.b64encode(f"lipengwan267:{code}".encode()).decode()
for path in ("/", "/downloads/WorkAnywhere-iOS.zip",
             "/api/health", "/api/codex/projects"):
    request = urllib.request.Request("https://996.oridock.com" + path,
                                     headers={"Authorization": "Basic " + auth})
    with urllib.request.urlopen(request, timeout=30) as response:
        body = response.read()
        if path == "/":
            assert b"Work Anywhere" in body and b"/api/codex/projects" in body
            assert b"/api/codex/transcribe" not in body and b"/api/codex/threads/" in body
            assert "新建 Codex 任务".encode() in body and "新建云端任务".encode() not in body
        elif path == "/downloads/WorkAnywhere-iOS.zip":
            assert body.startswith(b"PK\x03\x04")
            assert "attachment" in response.headers.get("Content-Disposition", "")
        else:
            data = json.loads(body)
            if path == "/api/codex/projects":
                names = {project["name"] for project in data["projects"]}
                assert {"spark", "quant", "knowyou"}.issubset(names), names
                knowyou = next(project for project in data["projects"] if project["name"] == "knowyou")
                assert knowyou["threads"]
                project_id = knowyou["id"]
                thread_id = knowyou["threads"][0]["id"]
        print(path, response.status, len(body))

request = urllib.request.Request("https://996.oridock.com/api/codex/threads/" + thread_id,
                                 headers={"Authorization": "Basic " + auth})
with urllib.request.urlopen(request, timeout=15) as response:
    history = json.loads(response.read())
    assert history["messages"]
    print("/api/codex/threads/<id>", response.status, len(history["messages"]))

request = urllib.request.Request("https://996.oridock.com/api/codex/threads/" + thread_id + "?limit=3",
                                 headers={"Authorization": "Basic " + auth})
with urllib.request.urlopen(request, timeout=15) as response:
    recent = json.loads(response.read())
    assert recent["messages"] and all(message.get("id") for message in recent["messages"])
    print("recent_messages", response.status, len(recent["messages"]))

body = json.dumps({"text": "must not run", "confirmed": False}).encode()
request = urllib.request.Request("https://996.oridock.com/api/codex/threads/" + thread_id + "/turns",
                                 data=body, headers={"Authorization": "Basic " + auth,
                                                     "Content-Type": "application/json",
                                                     "Origin": "https://996.oridock.com"})
try:
    urllib.request.urlopen(request, timeout=15)
    raise AssertionError("Unconfirmed message was accepted")
except urllib.error.HTTPError as error:
    assert error.code == 400
    print("unconfirmed_turn", error.code)

request = urllib.request.Request("https://996.oridock.com/api/codex/projects/" + project_id + "/threads",
                                 data=body, headers={"Authorization": "Basic " + auth,
                                                     "Content-Type": "application/json",
                                                     "Origin": "https://996.oridock.com"})
try:
    urllib.request.urlopen(request, timeout=15)
    raise AssertionError("Unconfirmed new task was accepted")
except urllib.error.HTTPError as error:
    assert error.code == 400
    print("unconfirmed_new_task", error.code)

for path, data in (("/pcm-worklet.js", None), ("/api/codex/transcribe", b"")):
    request = urllib.request.Request("https://996.oridock.com" + path, data=data,
                                     headers={"Authorization": "Basic " + auth})
    try:
        urllib.request.urlopen(request, timeout=15)
        raise AssertionError("Removed audio route is still available: " + path)
    except urllib.error.HTTPError as error:
        assert error.code == 404
        print(path, error.code)
