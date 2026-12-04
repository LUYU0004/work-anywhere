"""Single-project Claude Code bridge. Private loopback API, per-device token."""
import hmac
import json
import os
from pathlib import Path
import re
import signal
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import native_sessions
from claude_account import ClaudeAccount
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs

CONFIG = json.loads(Path(os.environ['WORKANYWHERE_CONFIG']).read_text())
ROOT = Path(CONFIG['project_root']).resolve()
STATE_FILE = Path(CONFIG['state_file'])
TOKEN = Path(CONFIG['token_file']).read_text().strip()
PROJECT_ID = str(uuid.uuid5(uuid.NAMESPACE_URL, str(ROOT)))
MULTI = CONFIG.get('multi_provider', False)
GEMINI = CONFIG.get('gemini_enabled', False)
LOCK = threading.Condition(threading.RLock())
STATE = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {'threads': {}, 'jobs': {}, 'revision': 0}
for _item in STATE['threads'].values():
    _item.setdefault('provider', 'claude')
    _item.setdefault('cwd', str(ROOT))
    _item.setdefault('native_id', _item['id'])
MODELS = [{'id': 'default', 'name': 'Claude Code 默认'}, {'id': 'sonnet', 'name': 'Claude Sonnet'}, {'id': 'opus', 'name': 'Claude Opus'}, {'id': 'haiku', 'name': 'Claude Haiku'}]
ACCOUNT = ClaudeAccount(CONFIG['claude'], str(ROOT))


def save():
    STATE['revision'] += 1
    temporary = STATE_FILE.with_suffix('.tmp')
    temporary.write_text(json.dumps(STATE, ensure_ascii=False), encoding='utf-8')
    temporary.chmod(0o600)
    temporary.replace(STATE_FILE)
    LOCK.notify_all()


def project_id(provider, cwd):
    return PROJECT_ID if provider == 'claude' and cwd == str(ROOT) else str(uuid.uuid5(uuid.NAMESPACE_URL, provider + ':' + cwd))


def catalog():
    roots = {('claude', str(ROOT))}
    if MULTI:
        roots.add(('codex', str(ROOT)))
    if GEMINI:
        roots.add(('gemini', str(ROOT)))
    for entry in CONFIG.get('projects', []):
        root = native_sessions.allowed_root(entry.get('root'))
        if root and Path(root).is_dir():
            for provider in entry.get('providers', ['claude']):
                if provider == 'claude' or (provider == 'codex' and MULTI) or (provider == 'gemini' and GEMINI):
                    roots.add((provider, root))
    for item in STATE['threads'].values():
        roots.add((item.get('provider', 'claude'), item.get('cwd', str(ROOT))))
    return {project_id(provider, cwd): {'id': project_id(provider, cwd), 'provider': provider, 'root': cwd,
            'name': Path(cwd).name, 'threads': []} for provider, cwd in sorted(roots)}


def model_catalog():
    result = ACCOUNT.models or [{**m, 'provider': 'claude'} for m in MODELS]
    return result + (native_sessions.models() if MULTI else []) + ([{'id': 'default', 'name': 'Gemini 默认', 'provider': 'gemini'}] + CONFIG.get('gemini_models', []) if GEMINI else [])


def snapshot():
    projects = catalog()
    for item in STATE['threads'].values():
        provider = item.get('provider', 'claude')
        cwd = item.get('cwd', str(ROOT))
        jobs = [j for j in STATE['jobs'].values() if j['thread_id'] == item['id']]
        active = item.get('external_active', False) or any(j['status'] in ('running', 'waiting') for j in jobs)
        thread = {k: item[k] for k in ('id', 'title', 'updated_at', 'model')}
        if item.get('archived'):
            thread['title'] += ' · 已归档'
        thread.update(provider=provider, status={'type': 'active' if active else 'idle'},
                      queued_count=sum(j['status'] == 'waiting' for j in jobs), cwd=cwd)
        projects[project_id(provider, cwd)]['threads'].append(thread)
    for project in projects.values():
        project['threads'].sort(key=lambda t: t['updated_at'], reverse=True)
    return {'provider': 'multi' if MULTI else 'claude', 'device': CONFIG['device_name'], 'online': True,
            'providers': [{'id': 'claude', 'name': 'Claude Code', 'ready': True}, {'id': 'codex', 'name': 'Codex', 'ready': MULTI},
                          {'id': 'gemini', 'name': 'Gemini' if GEMINI else 'Gemini · 待登录', 'ready': GEMINI}], 'projects': list(projects.values())}


def refresh_native():
    if not MULTI:
        return
    found = native_sessions.discover()
    if GEMINI:
        found += native_sessions.gemini_discover()
    with LOCK:
        by_native = {(item.get('provider', 'claude'), item.get('native_id', item['id'])): item for item in STATE['threads'].values()}
        changed = False
        for source in found:
            key = (source['provider'], source['native_id'])
            item = by_native.get(key)
            if item is None:
                item = {**source, 'messages': [], 'imported': True}
                STATE['threads'][item['id']] = item
                changed = True
            else:
                active = any(j['thread_id'] == item['id'] and j['status'] == 'running' for j in STATE['jobs'].values())
                for field in ['native_path', 'cwd', 'archived', 'external_active'] + (['updated_at', 'title', 'model'] if item.get('imported') and not active else []):
                    value = source[field]
                    if field == 'external_active' and active:
                        value = False
                    if item.get(field) != value:
                        item[field] = value
                        changed = True
        if changed:
            save()


def native_monitor():
    while True:
        try:
            refresh_native()
        except Exception as exc:
            print('Native history refresh failed:', type(exc).__name__, flush=True)
        time.sleep(4)


def account_monitor():
    while True:
        ACCOUNT.refresh()
        time.sleep(10)


def submit(thread_id, payload, project=None):
    if not isinstance(payload, dict) or payload.get('confirmed') is not True:
        raise ValueError('请确认任务内容')
    text = payload.get('text')
    model = payload.get('model') or 'default'
    if not isinstance(text, str) or not text.strip() or len(text.encode()) > 32000:
        raise ValueError('任务内容为空或过长')
    provider = STATE['threads'].get(thread_id, {}).get('provider', 'claude') if thread_id else (project or {}).get('provider', 'claude')
    if model not in {m['id'] for m in model_catalog() if m['provider'] == provider} or payload.get('mode', 'immediate') not in ('immediate', 'queue'):
        raise ValueError('无效模型或执行模式')
    if thread_id is not None and thread_id not in STATE['threads']:
        raise KeyError('会话不存在')
    if thread_id and STATE['threads'][thread_id].get('external_active'):
        raise RuntimeError('这条会话正在本机工具中运行，请等待完成后再续聊')
    if thread_id and payload.get('mode', 'immediate') == 'immediate' and any(
        j['thread_id'] == thread_id and j['status'] in ('running', 'waiting') for j in STATE['jobs'].values()
    ):
        raise RuntimeError('这条会话正在执行，请选择排队执行')
    if thread_id is None:
        cwd = (project or {}).get('root', str(ROOT))
        if not Path(cwd).is_dir():
            raise ValueError('项目目录已不存在，只能查看历史')
        thread_id = str(uuid.uuid4())
        STATE['threads'][thread_id] = {'id': thread_id, 'title': text.strip().splitlines()[0][:80],
                                     'updated_at': time.time(), 'model': model, 'resumable': False, 'messages': [], 'provider': provider, 'cwd': cwd}
    job_id = uuid.uuid4().hex
    STATE['jobs'][job_id] = {'id': job_id, 'thread_id': thread_id, 'status': 'waiting',
                             'input_text': text, 'model': model, 'created_at': time.time()}
    save()
    return {'job_id': job_id, 'thread_id': thread_id, 'status': 'waiting'}


def execute(job):
    thread_id = job['thread_id']
    with LOCK:
        item = STATE['threads'][thread_id]
        job['status'] = 'running'
        item['updated_at'] = time.time()
        item['model'] = job['model']
        item['messages'].append({'id': job['id'] + ':user', 'role': 'user', 'text': job['input_text']})
        resume = item['resumable']
        save()
    provider = item.get('provider', 'claude')
    native_id = item.get('native_id', thread_id)
    cwd = Path(item.get('cwd', str(ROOT)))
    result = None
    process = None
    timer = None
    try:
        if provider == 'codex':
            command = [native_sessions.codex_binary(), 'exec']
            if resume:
                command += ['resume', native_id]
            command += ['--json', '--skip-git-repo-check', '--dangerously-bypass-approvals-and-sandbox']
            if job['model'] != 'default':
                command += ['--model', job['model']]
            command += ['-']
        elif provider == 'gemini':
            command = [CONFIG['gemini'], '-p', job['input_text'], '--output-format', 'stream-json', '--dangerously-skip-permissions']
            if resume:
                command += ['--conversation', native_id]
            if job['model'] != 'default':
                command += ['--model', job['model']]
        else:
            command = [CONFIG['claude'], '-p', '--output-format', 'stream-json', '--verbose',
                       '--permission-mode', 'bypassPermissions', '--resume' if resume else '--session-id', native_id]
            if job['model'] != 'default':
                command += ['--model', job['model']]
        process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, text=True, encoding='utf-8', start_new_session=True)
        def expire():
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
        timer = threading.Timer(1800, expire)
        timer.daemon = True
        timer.start()
        if provider != 'gemini':
            process.stdin.write(job['input_text'])
        process.stdin.close()
        for line in process.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if provider == 'gemini':
                if event.get('event') == 'init':
                    with LOCK:
                        item['native_id'] = event['conversation_id']
                        item['resumable'] = True
                        save()
                elif event.get('event') == 'result':
                    value = event.get('result', {})
                    result = {'is_error': value.get('status') != 'SUCCESS', 'result': value.get('response', '').strip()}
                continue
            if provider == 'codex':
                kind = event.get('type')
                if kind == 'thread.started':
                    with LOCK:
                        item['native_id'] = event['thread_id']
                        item['resumable'] = True
                        save()
                elif kind == 'item.completed' and event.get('item', {}).get('type') == 'agent_message':
                    with LOCK:
                        item['messages'].append({'id': job['id'] + ':' + event['item']['id'], 'role': 'assistant',
                                                 'phase': 'final_answer', 'text': event['item'].get('text', '')[:30000]})
                        item['updated_at'] = time.time()
                        save()
                elif kind == 'turn.completed':
                    result = {'is_error': False}
                elif kind in ('turn.failed', 'error'):
                    result = {'is_error': True}
                continue
            if event.get('type') == 'system' and event.get('subtype') == 'init':
                with LOCK:
                    item['resumable'] = True
                    save()
            if event.get('type') == 'assistant':
                text = '\n'.join(part.get('text', '') for part in event.get('message', {}).get('content', []) if part.get('type') == 'text')
                if text:
                    with LOCK:
                        item['messages'].append({'id': job['id'] + ':' + str(uuid.uuid4()), 'role': 'assistant',
                                                 'phase': 'commentary', 'text': text[:30000]})
                        item['updated_at'] = time.time()
                        save()
            if event.get('type') == 'result':
                result = event
        code = process.wait()
        if code or not result or result.get('is_error'):
            raise RuntimeError('AI 执行未成功，请检查设备上的登录、额度或任务权限后重试')
        with LOCK:
            final = result.get('result', '')
            last = next((m for m in reversed(item['messages']) if m['id'].startswith(job['id']) and m['role'] == 'assistant'), None)
            if last and (not final or last['text'] == final):
                last['phase'] = 'final_answer'
            elif final:
                item['messages'].append({'id': job['id'] + ':final', 'role': 'assistant', 'phase': 'final_answer', 'text': final[:30000]})
            job['status'] = 'completed'
            item['resumable'] = True
    except Exception as exc:
        with LOCK:
            job['status'] = 'failed'
            job['error'] = str(exc)[:250] if isinstance(exc, RuntimeError) else 'AI 进程启动失败，请检查桥接服务'
    finally:
        if timer:
            timer.cancel()
        with LOCK:
            item['updated_at'] = time.time()
            item['messages'].append({'id': job['id'] + ':end', 'role': 'system',
                                     'phase': 'turn_completed' if job['status'] == 'completed' else 'turn_failed',
                                     'text': '本轮已完成' if job['status'] == 'completed' else job.get('error', '执行失败'),
                                     'completed_at': time.time()})
            save()


def worker():
    while True:
        with LOCK:
            job = next((j for j in STATE['jobs'].values() if j['status'] == 'waiting'), None)
            if not job:
                LOCK.wait(5)
                continue
        execute(job)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def authorized(self):
        return hmac.compare_digest(self.headers.get('X-Voiceide-Bridge-Token', ''), TOKEN)

    def send_json(self, code, value):
        body = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.authorized():
            return self.send_json(403, {'error': 'Forbidden'})
        url = urlsplit(self.path)
        if url.path == '/events':
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-cache')
            self.end_headers()
            revision = -1
            try:
                while True:
                    with LOCK:
                        if revision == STATE['revision']:
                            LOCK.wait(8)
                        changed = revision != STATE['revision']
                        revision = STATE['revision']
                    self.wfile.write(b'event: changes\ndata: {"projects":true,"history":true,"jobs":true}\n\n' if changed else b': keepalive\n\n')
                    self.wfile.flush()
            except (OSError, ConnectionError):
                pass
            self.close_connection = True
            return
        match = re.fullmatch(r'/threads/([0-9a-f-]{36})', url.path)
        if match:
            with LOCK:
                source = STATE['threads'].get(match[1])
                item = {**source, 'messages': [dict(m) for m in source['messages']]} if source else None
            if item is None:
                return self.send_json(404, {'error': 'Not found'})
            try:
                query = parse_qs(url.query)
                cursor = int(query['cursor'][0]) if 'cursor' in query else None
                limit = int(query.get('limit', ['20'])[0])
                if (cursor is not None and cursor < 0) or not 1 <= limit <= 20:
                    raise ValueError()
            except ValueError:
                return self.send_json(400, {'error': 'Invalid cursor'})
            messages = item['messages']
            # Parsing large transcripts and writing to slow clients must never
            # hold the state lock needed by jobs, events and other requests.
            if item.get('native_path') and Path(item['native_path']).exists():
                try:
                    native = native_sessions.history(item)
                    if native:
                        messages = native
                except (OSError, ValueError):
                    pass
            end = min(len(messages), cursor) if cursor is not None else len(messages)
            start = max(0, end - limit * 10)
            return self.send_json(200, {'messages': messages[start:end], 'next_cursor': str(start) if start else None})
        data = None
        with LOCK:
            if url.path == '/projects':
                data = snapshot()
            elif url.path == '/models':
                data = {'models': model_catalog()}
            elif url.path == '/usage':
                data = {'usageByProvider': {'claude': ACCOUNT.usage}}
            match = re.fullmatch(r'/jobs/([0-9a-f]{32})', url.path)
            if match and match[1] in STATE['jobs']:
                job = STATE['jobs'][match[1]]
                data = {**job, 'events': [], 'next': 0}
        if data is not None:
            return self.send_json(200, data)
        return self.send_json(404, {'error': 'Not found'})

    def do_POST(self):
        if not self.authorized():
            return self.send_json(403, {'error': 'Forbidden'})
        new_match = re.fullmatch(r'/projects/([0-9a-f-]{36})/threads', self.path)
        with LOCK:
            project = catalog().get(new_match[1]) if new_match else None
        create = project is not None
        match = re.fullmatch(r'/threads/([0-9a-f-]{36})/turns', self.path)
        if not create and not match:
            return self.send_json(404, {'error': 'Not found'})
        if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
            return self.send_json(415, {'error': 'JSON required'})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 1 <= length <= 34000:
                raise ValueError('Invalid length')
            payload = json.loads(self.rfile.read(length))
            with LOCK:
                response = submit(None if create else match[1], payload, project)
        except (ValueError, TypeError) as exc:
            return self.send_json(400, {'error': str(exc)})
        except KeyError:
            return self.send_json(404, {'error': '会话不存在'})
        except RuntimeError as exc:
            return self.send_json(409, {'error': str(exc)})
        return self.send_json(202, response)


if __name__ == '__main__':
    os.umask(0o077)
    with LOCK:
        for job in STATE['jobs'].values():
            if job['status'] == 'running':
                job.update(status='failed', error='桥接重启中断了任务，请查看结果后再决定是否重试')
        save()
    refresh_native()
    threading.Thread(target=native_monitor, daemon=True).start()
    threading.Thread(target=account_monitor, daemon=True).start()
    threading.Thread(target=worker, daemon=True).start()
    ThreadingHTTPServer(('127.0.0.1', CONFIG.get('port', 18998)), Handler).serve_forever()
