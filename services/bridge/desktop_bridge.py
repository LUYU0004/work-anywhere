"""Expose this Windows user's Codex projects and threads through an SSH-only tunnel.

The HTTP listener binds to loopback. The server-side API holds a separate bridge token;
the browser never receives it. Codex runs on this computer, beside its existing files.
"""

import hmac
import json
import os
import queue
import re
import sqlite3
import subprocess
import sys
from collections import deque
from contextlib import closing
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from image_attachments import attachment_prompt, MAX_REQUEST_BYTES
from file_preview import PreviewError, preview_file, normalize_message_links
from change_monitor import ChangeMonitor, codex_last_message_ms

HOME = Path.home()
CODEX_HOME = Path(os.environ.get("CODEX_HOME", HOME / ".codex"))
CHAT_ROOT = HOME / ".workanywhere-chat"
TOKEN_FILE = Path(os.environ.get("VOICEIDE_BRIDGE_TOKEN_FILE", HOME / ".config" / "voice-ide" / "bridge-token"))
PATHS_FILE = HOME / ".config" / "voice-ide" / "bridge-paths.json"
PATHS = json.loads(PATHS_FILE.read_text(encoding="utf-8")) if PATHS_FILE.exists() else {}
CODEX = PATHS.get("codex", "codex")
GIT = PATHS.get("git", "git")
SSH_KEY = Path(os.environ.get("VOICEIDE_BRIDGE_SSH_KEY", HOME / ".ssh" / "voiceide_bridge"))
SERVER = os.environ.get("VOICEIDE_BRIDGE_SERVER", "47.250.220.160")
PORT = 18997
UUID = re.compile(r"^[0-9a-f-]{36}$")
JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()
QUEUE_DIR = HOME / '.config' / 'voice-ide' / 'pending'
QUEUE_WORKERS = set()
THREAD_CACHE: dict[str, dict] = {}
THREAD_CACHE_AT = 0.0
THREAD_CACHE_LOCK = threading.Lock()
MODEL_CACHE = None
MODEL_CACHE_AT = 0.0
MODEL_LOCK = threading.Lock()


def watched_thread_ids():
    with THREAD_CACHE_LOCK:
        return list(THREAD_CACHE)


def job_revisions():
    with JOBS_LOCK:
        return {key: (job['status'], len(job['events'])) for key, job in JOBS.items()}


MONITOR = ChangeMonitor(CODEX_HOME, watched_thread_ids, job_revisions)


def cancel_waiting_job(job_id):
    """Cancel only bridge-owned waiting work, atomically against dispatch."""
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            return 404, {'error': '排队指令不存在或跟踪记录已失效'}
        if job['status'] == 'cancelled':
            return 200, {'job_id': job_id, 'thread_id': job['thread_id'], 'status': 'cancelled'}
        if job['status'] != 'waiting':
            return 409, {'error': '指令已开始投递或执行，未取消'}
        # Remove persistence first: failure must not hide a job that can run after restart.
        (QUEUE_DIR / (job_id + '.json')).unlink(missing_ok=True)
        job.update(status='cancelled', finished_at=time.time())
        return 200, {'job_id': job_id, 'thread_id': job['thread_id'], 'status': 'cancelled'}


def claim_waiting_job(job_id):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job or job['status'] != 'waiting':
            return None
        pending = QUEUE_DIR / (job_id + '.json')
        sending = QUEUE_DIR / (job_id + '.sending.json')
        pending.replace(sending)
        job['status'] = 'queued'
        return sending


def queue_worker(thread_id):
    with JOBS_LOCK:
        if thread_id in QUEUE_WORKERS:
            return
        QUEUE_WORKERS.add(thread_id)
    try:
        owns_worker = True
        previous_signature = None
        last_check = 0
        while True:
            with JOBS_LOCK:
                waiting = sorted((j for j in JOBS.values() if j['thread_id'] == thread_id and j['status'] == 'waiting'), key=lambda j: j['started_at'])
                if not waiting:
                    QUEUE_WORKERS.discard(thread_id)
                    owns_worker = False
                    return
                job = waiting[0]
            try:
                with closing(sqlite3.connect(f"file:{CODEX_HOME / 'thread_history_1.sqlite'}?mode=ro", uri=True, timeout=2)) as db:
                    signature = db.execute('SELECT turn_id,status,completed_at FROM thread_turns WHERE thread_id=? ORDER BY rollout_ordinal DESC LIMIT 1', (thread_id,)).fetchone()
                if signature != previous_signature or time.monotonic() - last_check > 15:
                    previous_signature, last_check = signature, time.monotonic()
                    result = subprocess.run([sys.executable, str(Path(__file__).with_name('desktop_send.py'))],
                        input=json.dumps({'action': 'statuses', 'thread_id': thread_id}).encode(),
                        capture_output=True, timeout=7, creationflags=subprocess.CREATE_NO_WINDOW)
                    state = next((t['status'] for t in json.loads(result.stdout).get('threads', []) if t['id'] == thread_id), None)
                    if state in (None, 'notLoaded') and signature:
                        state = recorded_runtime(signature[1], signature[2])
                    if state in ('idle', 'notLoaded'):
                        sending_file = claim_waiting_job(job['id'])
                        if sending_file is None:
                            continue
                        run_turn(job['id'], thread_id, job['cwd'], job['input_text'])
                        sending_file.unlink(missing_ok=True)
                        previous_signature = None
                time.sleep(1)
            except (OSError, ValueError, sqlite3.Error, subprocess.TimeoutExpired):
                time.sleep(3)
    finally:
        if owns_worker:
            with JOBS_LOCK:
                QUEUE_WORKERS.discard(thread_id)


def restore_queue():
    QUEUE_DIR.mkdir(parents=True, exist_ok=True)
    for path in QUEUE_DIR.glob('*.json'):
        try:
            job = json.loads(path.read_text(encoding='utf-8'))
            if path.name.endswith('.sending.json'):
                job.update(status='failed', error='上次投递状态不确定，请查看电脑会话后再决定是否重发')
            JOBS[job['id']] = job
        except (OSError, ValueError, KeyError):
            continue
    for thread_id in {j['thread_id'] for j in JOBS.values() if j['status'] == 'waiting'}:
        threading.Thread(target=queue_worker, args=(thread_id,), daemon=True).start()


def rpc(method: str, params: dict) -> dict:
    process = subprocess.Popen([CODEX, "app-server", "--stdio"],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                               errors="replace", bufsize=1, creationflags=subprocess.CREATE_NO_WINDOW)
    output: queue.Queue[dict] = queue.Queue()

    def read() -> None:
        assert process.stdout is not None
        for line in process.stdout:
            try:
                output.put(json.loads(line))
            except json.JSONDecodeError:
                pass

    threading.Thread(target=read, daemon=True).start()
    assert process.stdin is not None
    try:
        for message in (
            {"id": 1, "method": "initialize", "params": {"clientInfo": {
                "name": "working996", "title": "Working 996", "version": "0.1.0"}}},
            {"method": "initialized"},
        ):
            process.stdin.write(json.dumps(message) + "\n")
            process.stdin.flush()
        while True:
            response = output.get(timeout=15)
            if response.get("id") == 1:
                if "error" in response:
                    raise RuntimeError(str(response["error"]))
                break
        process.stdin.write(json.dumps({"id": 2, "method": method, "params": params}) + "\n")
        process.stdin.flush()
        while True:
            response = output.get(timeout=20)
            if response.get("id") == 2:
                if "error" in response:
                    raise RuntimeError(str(response["error"]))
                return response.get("result", {})
    finally:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()


def model_catalog() -> dict:
    global MODEL_CACHE, MODEL_CACHE_AT
    with MODEL_LOCK:
        if MODEL_CACHE is not None and time.monotonic() - MODEL_CACHE_AT < 600:
            return MODEL_CACHE
        models, cursor = [], None
        while True:
            result = rpc('model/list', {'cursor': cursor} if cursor else {})
            models.extend({'id': m['model'], 'name': m.get('displayName') or m['model']}
                          for m in result.get('data', []) if not m.get('hidden'))
            cursor = result.get('nextCursor')
            if not cursor:
                break
        MODEL_CACHE, MODEL_CACHE_AT = {'models': models}, time.monotonic()
        return MODEL_CACHE


def project_roots() -> list[dict]:
    db = CODEX_HOME / "state_5.sqlite"
    connection = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    try:
        rows = connection.execute("SELECT p.id,p.name,r.path FROM projects p "
                                  "JOIN project_roots r ON r.project_id=p.id ORDER BY p.position,r.position")
        items = [{"id": row[0], "name": row[1], "root": str(Path(row[2]).resolve())}
                 for row in rows]
        if CHAT_ROOT.is_dir():
            chat_root = str(CHAT_ROOT.resolve())
            if not any(p["root"].lower() == chat_root.lower() for p in items):
                items.append({
                    "id": str(uuid.uuid5(uuid.NAMESPACE_URL, "workanywhere-chat:" + chat_root.lower())),
                    "name": "普通对话",
                    "root": chat_root,
                    "plain_chat": True,
                })
        return items
    finally:
        connection.close()


def match_project(cwd: str, projects: list[dict]) -> dict | None:
    if not cwd:
        return None
    path = Path(cwd)
    direct = [(len(project["root"]), project) for project in projects
              if path == Path(project["root"]) or Path(project["root"]) in path.parents]
    if direct:
        return max(direct, key=lambda item: item[0])[1]
    if not path.exists():
        if ".codex\\worktrees\\" in cwd.lower():
            by_name = [project for project in projects
                       if Path(project["root"]).name.lower() == path.name.lower()]
            return by_name[0] if len(by_name) == 1 else None
        return None
    possible = [path]
    try:
        common = subprocess.run([GIT, "-C", str(path), "rev-parse", "--git-common-dir"],
                                capture_output=True, text=True, timeout=3, check=True,
                                creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip()
        possible.append((path / common).resolve().parent)
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        pass
    matches = [(len(project["root"]), project) for project in projects
               if any(candidate == Path(project["root"])
                      or Path(project["root"]) in candidate.parents for candidate in possible)]
    return max(matches, default=(0, None), key=lambda item: item[0])[1]


def recorded_runtime(status: str, completed_at: int | None) -> str | None:
    if status == 'inProgress' and completed_at is None:
        return 'active'
    if status in ('completed', 'failed', 'interrupted') and completed_at is not None:
        return 'idle'
    return None


def apply_recorded_runtime(projects: list[dict], private_threads: dict) -> None:
    """Use explicit turn records for CLI chats absent from desktop runtime state."""
    with closing(sqlite3.connect(f"file:{CODEX_HOME / 'thread_history_1.sqlite'}?mode=ro", uri=True, timeout=2)) as db:
        has_message_times = 'created_at_ms' in {r[1] for r in db.execute('PRAGMA table_info(thread_items)')}
        for project in projects:
            for entry in project['threads']:
                if has_message_times:
                    stamp = codex_last_message_ms(db, entry['id'])
                    if stamp:
                        entry['last_message_at'] = private_threads[entry['id']]['last_message_at'] = stamp / 1000
                # The owning desktop's loaded state is authoritative.
                if entry.get('status', {}).get('type') not in (None, 'notLoaded'):
                    continue
                row = db.execute('SELECT status,started_at,completed_at FROM thread_turns '
                    'WHERE thread_id=? ORDER BY rollout_ordinal DESC LIMIT 1', (entry['id'],)).fetchone()
                if not row:
                    continue
                status, started_at, completed_at = row
                runtime = recorded_runtime(status, completed_at)
                if runtime is None:
                    # An interrupted read without a recorded end is not proof of termination.
                    continue
                entry['status'] = {'type': runtime}
                entry['status_source'] = 'turn_record'
                entry['updated_at'] = max(entry.get('updated_at') or 0, completed_at or started_at or 0)
                private_threads[entry['id']].update(entry)


def threads_snapshot(include_cwd: bool = False) -> dict:
    global THREAD_CACHE, THREAD_CACHE_AT
    projects = project_roots()
    public = [{"id": p["id"], "name": p["name"], "threads": []} for p in projects]
    by_id = {p["id"]: p for p in public}
    private_threads = {}
    cwd_cache: dict[str, dict | None] = {}
    cursor = None
    for _ in range(10):
        params = {"limit": 100, "archived": False, "currentAccountOnly": True,
                  "sourceKinds": ["cli", "vscode", "exec", "appServer"],
                  "sortKey": "updated_at", "sortDirection": "desc"}
        if cursor:
            params["cursor"] = cursor
        result = rpc("thread/list", params)
        for thread in result.get("data", []):
            cwd = thread.get("cwd") or ""
            if cwd not in cwd_cache:
                cwd_cache[cwd] = match_project(cwd, projects)
            project = cwd_cache[cwd]
            if not project:
                continue
            title = thread.get("name") or thread.get("preview") or "未命名任务"
            if not thread.get("name") and "## My request:" in title:
                title = title.split("## My request:")[-1].strip()
            entry = {
                "id": thread["id"], "title": title.strip() if thread.get("name") else title.strip()[:140],
                "updated_at": thread.get("updatedAt"), "status": thread.get("status"),
                "can_accept_input": thread.get("canAcceptDirectInput", True),
                "model": thread.get("model"),
            }
            if include_cwd:
                entry["cwd"] = thread.get("cwd")
            by_id[project["id"]]["threads"].append(entry)
            private_threads[thread["id"]] = {**entry, "cwd": thread.get("cwd")}
        cursor = result.get("nextCursor")
        if not cursor:
            break
    # A separate app-server sees every desktop thread as notLoaded. Ask the owning
    # desktop for runtime state so active work is not mistaken for completion.
    if private_threads:
        try:
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("desktop_send.py"))],
                input=json.dumps({"action": "statuses", "thread_id": next(iter(private_threads))}).encode(),
                capture_output=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW)
            states = {t["id"]: t for t in json.loads(result.stdout).get("threads", [])}
            for project in public:
                for entry in project["threads"]:
                    state = states.get(entry["id"])
                    if state:
                        entry["status"] = {"type": state["status"]}
                        entry["desktop_unread"] = state["unread"]
                        entry["updated_at"] = state["updated_at"] or entry["updated_at"]
                        private_threads[entry["id"]].update(entry)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
    try:
        apply_recorded_runtime(public, private_threads)
    except (OSError, sqlite3.Error):
        pass
    with THREAD_CACHE_LOCK:
        THREAD_CACHE = private_threads
        THREAD_CACHE_AT = time.monotonic()
    with JOBS_LOCK:
        for project in public:
            for entry in project['threads']:
                entry['queued_count'] = sum(j['thread_id'] == entry['id'] and j['status'] == 'waiting' for j in JOBS.values())
                entry['can_cancel_queued'] = True
    return {"projects": public, "online": True, "image_paste": True, "file_attachments": True}


def visible_thread(thread_id: str) -> dict | None:
    with THREAD_CACHE_LOCK:
        if time.monotonic() - THREAD_CACHE_AT < 20 and thread_id in THREAD_CACHE:
            return THREAD_CACHE[thread_id]
    for project in threads_snapshot(include_cwd=True)["projects"]:
        for thread in project["threads"]:
            if thread["id"] == thread_id:
                return thread
    return None


def history(thread_id: str, cursor: str | None, limit: int = 20) -> dict:
    params = {"threadId": thread_id, "limit": limit, "itemsView": "full"}
    if cursor:
        params["cursor"] = cursor
    result = rpc("thread/turns/list", params)
    messages = []
    unconfirmed_end_ids = []
    for turn in reversed(result.get("data", [])):
        for item in turn.get("items", []):
            message_id = f"{turn['id']}:{item['id']}" if item.get("id") else None
            if item.get("type") == "userMessage":
                content = "\n".join(part.get("text", "") for part in item.get("content", [])
                                    if part.get("type") == "text")
                if content:
                    messages.append({"id": message_id, "role": "user", "text": content[:30000]})
            elif (item.get("type") == "functionCallOutput"
                  and item.get("namespace") == "codex_app"
                  and item.get("name") == "send_message_to_thread"):
                # The desktop app records same-thread mobile submissions as forwarded input.
                output = item.get("output", "")
                prefix = f"<codex_delegation>\n  <source_thread_id>{thread_id}</source_thread_id>\n  <input>"
                suffix = "</input>\n</codex_delegation>"
                if isinstance(output, str) and output.startswith(prefix) and output.endswith(suffix):
                    content = output[len(prefix):-len(suffix)]
                    if content:
                        messages.append({"id": message_id, "role": "user", "text": content})
            elif item.get("type") == "agentMessage":
                text = item.get("text", "")
                if text or item.get('questions'):
                    messages.append({"id": message_id, "role": "assistant", "phase": item.get("phase"),
                                     "text": text[:30000], 'questions': item.get('questions') or []})
        ending = {"completed": "本轮已完成", "failed": "本轮执行失败", "interrupted": "本轮已中断"}.get(turn.get("status"))
        # A read-only app-server can report a live desktop turn as interrupted.
        # Its status alone is not proof of an ending; require a recorded end time.
        if ending and turn.get("completedAt") is not None:
            messages.append({"id": f"{turn['id']}:end", "role": "system", "text": ending,
                             "phase": "turn_" + turn["status"], "completed_at": turn.get("completedAt")})
        else:
            unconfirmed_end_ids.append(f"{turn['id']}:end")
    return {"messages": messages, "next_cursor": result.get("nextCursor"),
            "unconfirmed_end_ids": unconfirmed_end_ids}


def run_turn(job_id: str, thread_id: str | None, cwd: str, prompt: str) -> None:
    with JOBS_LOCK:
        job = JOBS[job_id]
        job["status"] = "running"
    try:
        request = {'thread_id': thread_id, 'text': prompt}
        if job.get('model'):
            request['model'] = job['model']
        if not thread_id:
            # Desktop creation registers project membership and sidebar visibility.
            with THREAD_CACHE_LOCK:
                anchor = next(iter(THREAD_CACHE), None)
            if not anchor:
                raise RuntimeError('请先在电脑 Codex 中打开一条会话后再新建')
            request.update(action='create', thread_id=anchor, cwd=cwd)
        result = subprocess.run(
            [sys.executable, str(Path(__file__).with_name('desktop_send.py'))],
            input=json.dumps(request).encode('utf-8'),
            capture_output=True, timeout=25, creationflags=subprocess.CREATE_NO_WINDOW)
        response = json.loads(result.stdout.decode('utf-8'))
        if not response.get('delivered'):
            raise RuntimeError(response.get('error') or 'Codex 桌面未确认接收')
        with JOBS_LOCK:
            job.update(status='delivered', thread_id=response.get('thread_id') or thread_id,
                       finished_at=time.time())
    except Exception as exc:
        message = ('等待桌面确认超时，请先查看电脑会话是否已收到，再决定是否重发'
                   if isinstance(exc, subprocess.TimeoutExpired) else str(exc))
        with JOBS_LOCK:
            job.update(status='failed', error=message, finished_at=time.time())


class Handler(BaseHTTPRequestHandler):
    def authorized(self) -> bool:
        expected = TOKEN_FILE.read_text(encoding="ascii").strip()
        supplied = self.headers.get("X-Voiceide-Bridge-Token", "")
        return hmac.compare_digest(expected, supplied)

    def send_json(self, code: int, data: dict) -> None:
        body = json.dumps(normalize_message_links(data), ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if not self.authorized():
            return self.send_json(403, {"error": "Forbidden"})
        url = urlsplit(self.path)
        try:
            if url.path == '/events':
                thread_id = parse_qs(url.query).get('thread', [''])[0]
                if thread_id and (not UUID.fullmatch(thread_id) or not visible_thread(thread_id)):
                    return self.send_json(404, {'error': 'Thread unavailable'})
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.send_header('Cache-Control', 'no-cache')
                self.send_header('X-Accel-Buffering', 'no')
                self.end_headers()
                inbox = MONITOR.subscribe(thread_id)
                try:
                    self.wfile.write(b'event: ready\ndata: {}\n\n')
                    self.wfile.flush()
                    while True:
                        try:
                            changes = inbox.get(timeout=10)
                            body = ('event: changes\ndata: ' + json.dumps(changes) + '\n\n').encode()
                        except queue.Empty:
                            body = b': keepalive\n\n'
                        self.wfile.write(body)
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionError, OSError):
                    pass
                finally:
                    MONITOR.unsubscribe(inbox)
                    self.close_connection = True
                return
            if url.path == "/usage":
                usage = rpc("account/rateLimits/read", {})
                return self.send_json(200, {"rateLimits": usage.get("rateLimits"),
                    "rateLimitsByLimitId": usage.get("rateLimitsByLimitId"), "checkedAt": time.time()})
            if url.path == "/models":
                return self.send_json(200, model_catalog())
            if url.path == "/projects":
                return self.send_json(200, threads_snapshot())
            file_match = re.fullmatch(r"/threads/([0-9a-f-]{36})/file", url.path)
            if file_match:
                thread = visible_thread(file_match[1])
                if not thread:
                    return self.send_json(404, {"error": "会话不存在"})
                try:
                    if not thread.get('cwd') or not Path(thread['cwd']).is_dir():
                        raise PreviewError(409, '会话缺少有效的项目工作目录')
                    project = match_project(thread['cwd'], project_roots())
                    if not project:
                        return self.send_json(403, {"error": "会话项目不可用"})
                    return self.send_json(200, preview_file(parse_qs(url.query).get('path', [''])[0], thread['cwd'], project['root']))
                except PreviewError as exc:
                    return self.send_json(exc.status, {"error": str(exc)})
            match = re.fullmatch(r"/threads/([0-9a-f-]{36})", url.path)
            if match and visible_thread(match.group(1)):
                cursor = parse_qs(url.query).get("cursor", [None])[0]
                requested = parse_qs(url.query).get("limit", ["20"])[0]
                if not requested.isdecimal() or not 1 <= int(requested) <= 20:
                    return self.send_json(400, {"error": "Invalid limit"})
                data = history(match.group(1), cursor, int(requested))
                with JOBS_LOCK:
                    data['queued_instructions'] = [
                        {'id': job['id'], 'preview': job['input_text']}
                        for job in sorted(JOBS.values(), key=lambda job: job.get('started_at', 0))
                        if job['thread_id'] == match[1] and job['status'] == 'waiting']
                return self.send_json(200, data)
            match = re.fullmatch(r"/jobs/([0-9a-f]{32})", url.path)
            if match:
                after = parse_qs(url.query).get("after", ["0"])[0]
                if not after.isdecimal() or len(after) > 8:
                    return self.send_json(400, {"error": "Invalid cursor"})
                with JOBS_LOCK:
                    job = JOBS.get(match.group(1))
                    if not job:
                        return self.send_json(404, {"error": "Job not found"})
                    offset = min(int(after), len(job["events"]))
                    data = {k: job.get(k) for k in ("id", "thread_id", "status", "final_message", "error")}
                    if job["status"] in ("waiting", "failed"):
                        data["input_text"] = job.get("input_text", "")
                    data["events"] = job["events"][offset:offset + 100]
                    data["next"] = offset + len(data["events"])
                return self.send_json(200, data)
        except Exception as exc:
            return self.send_json(503, {"error": str(exc)[:300]})
        return self.send_json(404, {"error": "Not found"})

    def do_POST(self) -> None:
        if not self.authorized():
            return self.send_json(403, {"error": "Forbidden"})
        cancel_match = re.fullmatch(r"/jobs/([0-9a-f]{32})/cancel", self.path)
        if cancel_match:
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self.send_json(415, {"error": "JSON required"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 1 <= length <= 1024 or not isinstance(json.loads(self.rfile.read(length)), dict):
                    raise ValueError()
            except (ValueError, TypeError):
                return self.send_json(400, {"error": "无效取消请求"})
            try:
                code, data = cancel_waiting_job(cancel_match[1])
                return self.send_json(code, data)
            except OSError:
                return self.send_json(503, {"error": "无法移除排队记录，指令尚未取消，请重试"})
        rename_match = re.fullmatch(r"/threads/([0-9a-f-]{36})/rename", self.path)
        if rename_match:
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self.send_json(415, {"error": "JSON required"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 1 <= length <= 4096:
                    raise ValueError()
                payload = json.loads(self.rfile.read(length))
                title = payload.get("title")
                if (not isinstance(title, str) or not title.strip() or len(title) > 200
                        or re.search(r"[\x00-\x1f\x7f]", title)):
                    raise ValueError()
                title = title.strip()
            except (ValueError, TypeError, AttributeError):
                return self.send_json(400, {"error": "请输入 1 至 200 字的单行会话名称"})
            try:
                thread_id = rename_match.group(1)
                if not visible_thread(thread_id):
                    return self.send_json(404, {"error": "Thread unavailable"})
                result = subprocess.run(
                    [sys.executable, str(Path(__file__).with_name("desktop_send.py"))],
                    input=json.dumps({"action": "rename", "thread_id": thread_id, "title": title}).encode("utf-8"),
                    capture_output=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
                response = json.loads(result.stdout)
                if result.returncode or response.get("renamed") is not True:
                    raise RuntimeError(response.get("error") or "桌面未确认保存名称，请稍后重试")
            except subprocess.TimeoutExpired:
                return self.send_json(503, {"error": "保存名称超时，请刷新核对后重试"})
            except (OSError, ValueError, RuntimeError, AttributeError) as exc:
                return self.send_json(503, {"error": str(exc)[:300] or "无法保存名称，请稍后重试"})
            return self.send_json(200, {"ok": True, "title": title})
        quick_chat = self.path == "/quick-chat"
        new_match = re.fullmatch(r"/projects/([0-9a-f-]{36})/threads", self.path)
        continue_match = re.fullmatch(r"/threads/([0-9a-f-]{36})/turns", self.path)
        if not quick_chat and not new_match and not continue_match:
            return self.send_json(404, {"error": "Not found"})
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            return self.send_json(415, {"error": "JSON required"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > MAX_REQUEST_BYTES:
                return self.send_json(413, {"error": "请求过大（上限 32 MiB）"})
            if length < 1:
                raise ValueError("Invalid length")
            payload = json.loads(self.rfile.read(length))
            prompt = payload["text"]
            model = payload.get("model") or None
            if model is not None and (not isinstance(model, str) or not re.fullmatch(r"[a-zA-Z0-9._:-]{1,100}", model)):
                raise ValueError("Invalid model")
            mode = payload.get('mode', 'immediate')
            if mode not in ('immediate', 'queue'):
                raise ValueError('Invalid delivery mode')
            if payload.get("confirmed") is not True or not isinstance(prompt, str):
                raise ValueError("Confirmation required")
            if (not prompt.strip() and not payload.get("images") and not payload.get("files")) or len(prompt.encode("utf-8")) > 32000:
                raise ValueError("Invalid text")
            if quick_chat:
                CHAT_ROOT.mkdir(parents=True, exist_ok=True)
                cwd = str(CHAT_ROOT.resolve())
                thread_id = None
            elif new_match:
                project = next((p for p in project_roots() if p["id"] == new_match.group(1)), None)
                if not project or not Path(project["root"]).is_dir():
                    return self.send_json(404, {"error": "Project unavailable"})
                cwd = project["root"]
                thread_id = None
            else:
                thread = visible_thread(continue_match.group(1))
                if not thread or not Path(thread["cwd"]).exists():
                    return self.send_json(404, {"error": "Thread or workspace unavailable"})
                cwd = thread["cwd"]
                thread_id = continue_match.group(1)
        except (ValueError, KeyError, TypeError):
            return self.send_json(400, {"error": "Invalid task"})
        if model:
            try:
                if model not in {m['id'] for m in model_catalog()['models']}:
                    return self.send_json(400, {'error': '所选模型已不可用，请刷新模型列表后重试'})
            except Exception:
                return self.send_json(503, {'error': '无法核对 Codex 模型，请稍后重试'})
        with JOBS_LOCK:
            if thread_id is None and any(job['thread_id'] is None and job["status"] in ("queued", "running") for job in JOBS.values()):
                return self.send_json(409, {"error": "Another local Codex task is running"})
            try:
                prompt = attachment_prompt(prompt, payload.get("images"), HOME / ".config" / "voice-ide" / "images", payload.get("files"))
            except ValueError as exc:
                return self.send_json(400, {"error": str(exc)})
            except OSError:
                return self.send_json(503, {"error": "图片保存失败，请稍后重试"})
            job_id = uuid.uuid4().hex
            JOBS[job_id] = {"id": job_id, "thread_id": thread_id,
                            "status": 'waiting' if mode == 'queue' and thread_id else 'queued',
                            "events": [], "started_at": time.time(), "input_text": prompt, 'cwd': cwd, 'model': model}
            if JOBS[job_id]['status'] == 'waiting':
                try:
                    QUEUE_DIR.mkdir(parents=True, exist_ok=True)
                    target = QUEUE_DIR / (job_id + '.json')
                    temporary = target.with_suffix('.tmp')
                    temporary.write_text(json.dumps(JOBS[job_id], ensure_ascii=False), encoding='utf-8')
                    temporary.replace(target)
                except OSError:
                    del JOBS[job_id]
                    return self.send_json(503, {'error': '无法保存排队指令，请重试'})
        if mode == 'queue' and thread_id:
            threading.Thread(target=queue_worker, args=(thread_id,), daemon=True).start()
        else:
            threading.Thread(target=run_turn, args=(job_id, thread_id, cwd, prompt), daemon=True).start()
        return self.send_json(202, {"job_id": job_id, "status": JOBS[job_id]['status']})

    def log_message(self, format: str, *args: object) -> None:
        pass


def keep_tunnel() -> None:
    command = ["ssh", "-N", "-R", f"127.0.0.1:{PORT}:127.0.0.1:{PORT}",
               "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=15",
               "-o", "ServerAliveCountMax=3", "-o", "BatchMode=yes",
               "-o", "StrictHostKeyChecking=yes", "-i", str(SSH_KEY),
               f"voiceidebridge@{SERVER}"]
    while True:
        try:
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       creationflags=subprocess.CREATE_NO_WINDOW)
            process.wait()
        except OSError:
            pass
        time.sleep(5)


class DesktopBridgeHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


if __name__ == "__main__":
    TOKEN_FILE.read_text(encoding="ascii")
    restore_queue()
    threading.Thread(target=keep_tunnel, daemon=True).start()
    DesktopBridgeHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
