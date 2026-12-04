"""Read the Linux user's native Claude/Codex sessions without modifying their stores."""
import json
from collections import OrderedDict
from contextlib import closing
from pathlib import Path
import sqlite3
import threading
import time
import uuid
from datetime import datetime
from urllib.parse import urlsplit, unquote

HOME = Path.home()
CACHE = {}
HISTORY_CACHE = OrderedDict()
HISTORY_CACHE_LOCK = threading.Lock()
HISTORY_CACHE_LIMIT = 8
HISTORY_CACHE_BYTES = 8 * 1024 * 1024


def timestamp(value):
    try:
        if isinstance(value, (int, float)):
            return value / 1000 if value > 1e12 else value
        return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()
    except (ValueError, TypeError, AttributeError):
        return 0


def allowed_root(value):
    if not value:
        return None
    root = Path(value).resolve()
    # Only the connected Unix user's home projects; exclude temporary agent scratchpads.
    return str(root) if root.is_relative_to(HOME) else None


def text_parts(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return '\n'.join(p.get('text', '') for p in content if isinstance(p, dict) and p.get('type') in ('text', 'input_text', 'output_text'))
    return ''


def claude_metadata(path):
    stat = path.stat()
    signature = (stat.st_mtime_ns, stat.st_size)
    cached = CACHE.get(str(path))
    if cached and cached[0] == signature:
        return dict(cached[1])
    cwd = None
    title = None
    with path.open(encoding='utf-8') as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get('isSidechain'):
                continue
            cwd = cwd or allowed_root(row.get('cwd'))
            if row.get('type') == 'user' and not row.get('isMeta'):
                text = text_parts(row.get('message', {}).get('content'))
                if text and not text.startswith(('<local-command', '<command-name', '<system-reminder')):
                    title = title or text.strip().splitlines()[0][:100]
            if cwd and title:
                break
    if not cwd or not title:
        return None
    value = {'id': path.stem, 'native_id': path.stem, 'provider': 'claude', 'cwd': cwd,
             'title': title, 'updated_at': stat.st_mtime, 'model': 'default', 'resumable': True,
             'native_path': str(path), 'archived': False}
    CACHE[str(path)] = (signature, value)
    return dict(value)


def discover():
    found = []
    seen_claude = set()
    for path in (HOME / '.claude/projects').glob('*/*.jsonl'):
        seen_claude.add(str(path))
        try:
            uuid.UUID(path.stem)
            item = claude_metadata(path)
            if item:
                item['external_active'] = time.time() - item['updated_at'] < 12
                found.append(item)
        except (OSError, ValueError):
            continue
    for stale in list(CACHE):
        if stale not in seen_claude:
            CACHE.pop(stale, None)
    state = HOME / '.codex/state_5.sqlite'
    if state.exists():
        try:
            with closing(sqlite3.connect(state.as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
                db.row_factory = sqlite3.Row
                for row in db.execute('SELECT id,cwd,title,updated_at,model,archived,source,rollout_path FROM threads'):
                    cwd = allowed_root(row['cwd'])
                    # Hide spawned helper threads; include all user conversations, including archived ones.
                    if not cwd or 'subagent' in (row['source'] or ''):
                        continue
                    found.append({'id': row['id'], 'native_id': row['id'], 'provider': 'codex', 'cwd': cwd,
                                  'title': row['title'] or 'Codex 会话', 'updated_at': timestamp(row['updated_at']),
                                  'model': row['model'] or 'default', 'resumable': True, 'archived': bool(row['archived']),
                                  'native_path': row['rollout_path'], 'external_active': False})
        except (OSError, sqlite3.Error):
            pass
        history_db = HOME / '.codex/thread_history_1.sqlite'
        if history_db.exists():
            try:
                with closing(sqlite3.connect(history_db.as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
                    active = {r[0] for r in db.execute("SELECT DISTINCT thread_id FROM thread_turns WHERE status='inProgress' AND completed_at IS NULL")}
                for item in found:
                    if item['provider'] == 'codex':
                        item['external_active'] = item['id'] in active
            except (OSError, sqlite3.Error):
                pass
    return found


def history(item):
    # SQLite-backed histories (including Gemini's live bridge messages) must be
    # read afresh. File histories can reuse parsed messages while unchanged.
    path = Path(item.get('native_path', ''))
    if item['provider'] not in ('claude', 'codex') or not path.is_file():
        return _read_history(item)
    def signature():
        stat = path.stat()
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns
    key = (item['provider'], item.get('native_id'), str(path))
    stamp = signature()
    with HISTORY_CACHE_LOCK:
        cached = HISTORY_CACHE.get(key)
        if cached and cached[0] == stamp:
            HISTORY_CACHE.move_to_end(key)
            return cached[1]
    messages = _read_history(item)
    # Do not cache a partial snapshot if the CLI appended while we were reading.
    if signature() == stamp:
        weight = sum(4 * (len(m.get('text', '')) + len(m['id'])) + 512 for m in messages)
        with HISTORY_CACHE_LOCK:
            HISTORY_CACHE.pop(key, None)
            if weight <= HISTORY_CACHE_BYTES:
                HISTORY_CACHE[key] = (stamp, messages, weight)
            while (len(HISTORY_CACHE) > HISTORY_CACHE_LIMIT or
                   sum(entry[2] for entry in HISTORY_CACHE.values()) > HISTORY_CACHE_BYTES):
                HISTORY_CACHE.popitem(last=False)
    return messages


def _read_history(item):
    if item['provider'] == 'gemini':
        return gemini_history(item)
    if item['provider'] == 'claude':
        path = Path(item['native_path'])
        nodes = {}
        last = None
        with path.open(encoding='utf-8') as handle:
            for line in handle:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get('isSidechain') or not row.get('uuid'):
                    continue
                nodes[row['uuid']] = row
                if row.get('type') in ('user', 'assistant'):
                    last = row['uuid']
        # Follow the current leaf's parent chain so rewound branches are not duplicated.
        chain = []
        visited = set()
        while last and last in nodes and last not in visited:
            visited.add(last)
            row = nodes[last]
            chain.append(row)
            last = row.get('parentUuid')
        messages = []
        for row in reversed(chain):
            role = row.get('type')
            if role not in ('user', 'assistant') or row.get('isMeta'):
                continue
            text = text_parts(row.get('message', {}).get('content'))
            if not text:
                continue
            phase = 'final_answer' if row.get('message', {}).get('stop_reason') == 'end_turn' else 'commentary'
            messages.append({'id': row['uuid'], 'role': role, 'text': text[:30000], 'phase': phase if role == 'assistant' else None})
        return messages
    rollout = Path(item.get('native_path', ''))
    if rollout.is_file():
        return codex_rollout(rollout, item['native_id'])
    dbpath = HOME / '.codex/thread_history_1.sqlite'
    with closing(sqlite3.connect(dbpath.as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
        items = {}
        for turn, raw in db.execute('SELECT turn_id,item_json FROM thread_items WHERE thread_id=? ORDER BY rollout_ordinal', (item['native_id'],)):
            row = json.loads(raw)
            typ = row.get('type')
            if typ not in ('userMessage', 'agentMessage'):
                continue
            text = text_parts(row.get('content')) if typ == 'userMessage' else row.get('text', '')
            if text:
                items.setdefault(turn, []).append({'id': turn + ':' + row['id'], 'role': 'user' if typ == 'userMessage' else 'assistant',
                                                  'text': text[:30000], 'phase': row.get('phase')})
        result = []
        for turn, status, completed in db.execute('SELECT turn_id,status,completed_at FROM thread_turns WHERE thread_id=? ORDER BY rollout_ordinal', (item['native_id'],)):
            result.extend(items.get(turn, []))
            if completed is not None and status in ('completed', 'failed', 'interrupted'):
                result.append({'id': turn + ':end', 'role': 'system', 'phase': 'turn_' + status,
                               'text': {'completed': '本轮已完成', 'failed': '本轮执行失败', 'interrupted': '本轮已中断'}[status], 'completed_at': completed})
        return result


def codex_rollout(path, session_id):
    records = []
    user_events = False
    phases = {}
    with path.open(encoding='utf-8') as handle:
        for index, line in enumerate(handle):
            try:
                row = json.loads(line)
            except ValueError:
                continue
            payload = row.get('payload', {})
            typ = payload.get('type')
            message_id = session_id + ':line:' + str(index)
            if row.get('type') == 'response_item' and typ in ('message', 'agent_message'):
                role = payload.get('role', 'assistant' if typ == 'agent_message' else '')
                text = text_parts(payload.get('content'))
                if role in ('user', 'assistant') and text:
                    records.append({'id': message_id, 'role': role, 'text': text[:30000], '_source': 'response', 'phase': payload.get('phase')})
            elif row.get('type') == 'event_msg' and typ == 'user_message':
                user_events = True
                if payload.get('message'):
                    records.append({'id': message_id, 'role': 'user', 'text': payload['message'][:30000], '_source': 'event'})
            elif row.get('type') == 'event_msg' and typ == 'agent_message':
                phases[payload.get('message', '')[:30000]] = payload.get('phase')
            elif row.get('type') == 'event_msg' and typ == 'task_complete':
                final = payload.get('last_agent_message')
                if isinstance(final, str) and final:
                    last = next((r for r in reversed(records) if r['role'] == 'assistant'), None)
                    if last and last['text'] == final[:30000]:
                        last['phase'] = 'final_answer'
                    else:
                        records.append({'id': message_id + ':final', 'role': 'assistant', 'text': final[:30000], 'phase': 'final_answer'})
                records.append({'id': message_id + ':end', 'role': 'system', 'text': '本轮已完成',
                                'phase': 'turn_completed', 'completed_at': payload.get('completed_at')})
    result = []
    for record in records:
        source = record.pop('_source', '')
        if user_events and record['role'] == 'user' and source == 'response':
            continue
        if record['role'] == 'assistant' and not record.get('phase'):
            record['phase'] = phases.get(record['text']) or 'final_answer'
        result.append(record)
    return result


def models():
    result = [{'id': 'default', 'name': 'Codex 默认', 'provider': 'codex'}]
    try:
        data = json.loads((HOME / '.codex/models_cache.json').read_text())
        for model in data.get('models', []):
            if model.get('slug') and model.get('visibility', 'list') == 'list':
                result.append({'id': model['slug'], 'name': model.get('display_name') or model['slug'], 'provider': 'codex'})
    except (OSError, ValueError):
        pass
    return result


def codex_binary():
    binaries = list(HOME.glob('.vscode-server/extensions/openai.chatgpt-*/bin/linux-x86_64/codex'))
    if not binaries:
        raise RuntimeError('未找到 Codex CLI')
    return str(max(binaries, key=lambda p: p.stat().st_mtime))


def gemini_discover():
    found = {}
    # Desktop and CLI share IDs, but have separate on-disk stores.
    for directory in ['antigravity', 'antigravity-cli']:
        base = HOME / '.gemini' / directory
        path = base / 'conversation_summaries.db'
        if not path.exists():
            continue
        try:
            with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
                db.row_factory = sqlite3.Row
                for row in db.execute('SELECT * FROM conversation_summaries'):
                    if row['parent_conversation_id'] or row['nesting_depth']:
                        continue
                    native = base / 'conversations' / (row['conversation_id'] + '.db')
                    if not native.exists():
                        continue
                    roots = [allowed_root(unquote(urlsplit(uri).path)) for uri in json.loads(row['workspace_uris'])]
                    cwd = next((root for root in roots if root), None)
                    if not cwd:
                        continue
                    value = {'id': row['conversation_id'], 'native_id': row['conversation_id'], 'provider': 'gemini',
                             'cwd': cwd, 'title': row['title'] or 'Gemini 会话', 'updated_at': timestamp(row['last_modified_time']),
                             'model': 'default', 'resumable': True, 'native_path': str(native), 'archived': False,
                             'external_active': row['status'] in ('CASCADE_RUN_STATUS_RUNNING', 'CASCADE_RUN_STATUS_PENDING')}
                    previous = found.get(value['id'])
                    if previous is None or previous['updated_at'] < value['updated_at']:
                        found[value['id']] = value
        except (OSError, ValueError, sqlite3.Error):
            continue
    return list(found.values())


def gemini_history(item):
    path = Path(item['native_path']).parent.parent / 'conversation_summaries.db'
    records = []
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
        rows = db.execute('SELECT user_body,agent_body,user_step_byte_offsets,agent_step_byte_offsets FROM conversations_fts WHERE conversation_id=? ORDER BY CAST(chunk_index AS INTEGER)', (item['native_id'],))
        for user, assistant, user_offsets, assistant_offsets in rows:
            for role, body, offsets in [('user', user, user_offsets), ('assistant', assistant, assistant_offsets)]:
                raw = (body or '').encode('utf-8')
                positions = json.loads(offsets or '[]')
                for index, (step, start) in enumerate(positions):
                    end = positions[index + 1][1] if index + 1 < len(positions) else len(raw)
                    text = raw[start:end].decode('utf-8').strip()
                    if text:
                        records.append({'id': item['id'] + ':step:' + str(step), 'role': role, 'text': text[:30000], 'phase': 'final_answer' if role == 'assistant' else None, '_step': step})
    records.sort(key=lambda r: r.pop('_step'))
    # CLI turns are kept by the bridge when its search index has not been populated yet.
    # Match bridge user prompts against the tail of indexed records so repeating a short
    # prompt like "继续" never truncates earlier turns in the conversation.
    own = item.get('messages', [])
    own_users = [m['text'].strip() for m in own if m['role'] == 'user' and m.get('text')]
    if own_users and records:
        record_user_positions = [(i, m['text'].strip()) for i, m in enumerate(records) if m['role'] == 'user']
        cut = len(records)
        max_k = min(len(own_users), len(record_user_positions))
        for k in range(max_k, 0, -1):
            tail_texts = [t for _, t in record_user_positions[-k:]]
            if tail_texts == own_users[:k]:
                cut = record_user_positions[-k][0]
                break
        records = records[:cut]
    return records + own
