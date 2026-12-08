"""Opt-in four-call acceptance probe in a temporary HOME; never changes a user's conversations."""
import argparse
from contextlib import closing
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import time
import uuid
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', action='store_true')
    args = parser.parse_args()
    if not args.run:
        parser.error('Pass --run to make four real Gemini calls')
    actual_home = Path.home()
    config = json.loads((actual_home / '.config/workanywhere/config.json').read_text())
    binary = config['gemini']
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix='wa-native-import-acceptance-') as temp:
        home = Path(temp)
        cli_store = home / '.gemini/antigravity-cli'
        cli_store.mkdir(parents=True)
        token = cli_store / 'antigravity-oauth-token'
        shutil.copyfile(actual_home / '.gemini/antigravity-cli' / token.name, token)
        token.chmod(0o600)
        project = home / 'project'
        project.mkdir()
        desktop_marker = 'DESKTOP_' + uuid.uuid4().hex[:12]
        cli_marker = 'CLI_' + uuid.uuid4().hex[:12]
        marker_file = project / 'probe.txt'
        marker_file.write_text(desktop_marker)
        env = {**os.environ, 'HOME': str(home), 'AGY_CLI_DISABLE_AUTO_UPDATE': '1'}
        def cli_turn(prompt, session_id=None):
            command = [binary, '--input-format', 'stream-json', '--output-format', 'stream-json', '--dangerously-skip-permissions']
            if session_id:
                command += ['--conversation', session_id]
            result = subprocess.run(command, input=json.dumps({'event': 'user', 'message': {'role': 'user', 'content': prompt}}) + '\n',
                                    cwd=project, env=env, capture_output=True, text=True, timeout=150)
            events = []
            for line in result.stdout.splitlines():
                try:
                    events.append(json.loads(line))
                except ValueError:
                    pass
            final = next((e['result'] for e in reversed(events) if e.get('event') == 'result'), {})
            assert result.returncode == 0 and final.get('status') == 'SUCCESS', 'CLI probe failed'
            return next(e['conversation_id'] for e in events if e.get('event') == 'init'), final.get('response', '')
        source_id, _ = cli_turn('Integration check. Read only ' + str(marker_file) + ' using a file-reading tool. '
                                'Remember its exact token for future turns. Do not change files or run any other task. Reply only READY.')
        # A native desktop fixture: the same SQLite/protobuf format, in the separate desktop store.
        desktop = home / '.gemini/antigravity'
        (desktop / 'conversations').mkdir(parents=True)
        with closing(sqlite3.connect(cli_store / 'conversation_summaries.db')) as src, closing(sqlite3.connect(desktop / 'conversation_summaries.db')) as dst:
            src.row_factory = sqlite3.Row
            dst.execute(src.execute("SELECT sql FROM sqlite_master WHERE name='conversation_summaries'").fetchone()[0])
            row = dict(src.execute('SELECT * FROM conversation_summaries WHERE conversation_id=?', (source_id,)).fetchone())
            row['app_data_dir'] = 'antigravity'
            dst.execute('INSERT INTO conversation_summaries VALUES (' + ','.join('?' for _ in row) + ')', list(row.values()))
            dst.commit()
        source_db = desktop / 'conversations' / (source_id + '.db')
        with closing(sqlite3.connect(cli_store / 'conversations' / (source_id + '.db'))) as src, closing(sqlite3.connect(source_db)) as dst:
            src.backup(dst)
        shutil.copytree(cli_store / 'brain' / source_id, desktop / 'brain' / source_id)
        original_hash = hashlib.sha256(source_db.read_bytes()).hexdigest()
        marker_file.unlink()  # future recall must come from the imported context, not a file
        subprocess.run([binary, 'conversations', 'clean', '-y', source_id], env=env, cwd=project, capture_output=True, check=True, timeout=30)
        (home / 'token').write_text('probe-only')
        cfg = {**config, 'project_root': str(project), 'state_file': str(home / 'state.json'),
               'token_file': str(home / 'token'), 'multi_provider': True, 'gemini_enabled': True}
        (home / 'config.json').write_text(json.dumps(cfg))
        with patch.dict(os.environ, HOME=str(home), WORKANYWHERE_CONFIG=str(home / 'config.json'), AGY_CLI_DISABLE_AUTO_UPDATE='1'):
            spec = importlib.util.spec_from_file_location('native_import_probe_bridge', ROOT / 'services/bridge/claude_bridge.py')
            bridge = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(bridge)
            bridge.STATE['threads'][source_id] = {'id': source_id, 'native_id': source_id, 'native_path': str(source_db),
                'provider': 'gemini', 'cwd': str(project), 'desktop_only': True, 'title': 'Native import acceptance',
                'model': 'default', 'updated_at': 1, 'resumable': True, 'messages': []}
            def web_turn(text, thread=None):
                payload = {'text': text, 'confirmed': True}
                if thread is None:
                    payload['continue_from'] = source_id
                accepted = bridge.post_turn(thread, payload, {'provider': 'gemini', 'root': str(project)})
                bridge.execute(bridge.STATE['jobs'][accepted['job_id']])
                job = bridge.STATE['jobs'][accepted['job_id']]
                assert job['status'] == 'completed', job.get('error', 'bridge failed')
                item = bridge.STATE['threads'][accepted['thread_id']]
                answer = next(m['text'] for m in reversed(item['messages']) if m['role'] == 'assistant')
                return item, answer
            item, answer = web_turn('Do not use tools or read files. Return the exact DESKTOP_ token from the earlier file-reading turn.')
            assert desktop_marker in answer, 'Native import lost original tool-result context'
            imported_id, web_id = item['native_id'], item['id']
            assert imported_id != source_id and item['gemini_import']['steps'] > 0
            print('Native import recalled the original tool result after its file was removed.', flush=True)
            same_id, answer = cli_turn('No tools or file reads. Return the remembered DESKTOP_ token. Also remember ' + cli_marker, imported_id)
            assert same_id == imported_id and desktop_marker in answer
            bridge.refresh_native()
            item, answer = web_turn('No tools or file reads. Return both the DESKTOP_ and CLI_ tokens from earlier turns.', web_id)
            assert desktop_marker in answer and cli_marker in answer
            history = bridge.native_sessions.history(item)
            assert any(m['role'] == 'command' and 'probe.txt' in m.get('text', '') for m in history), 'Original tool history disappeared'
            assert any(m['role'] == 'user' and cli_marker in m.get('text', '') for m in history), 'CLI turn missing from web history'
            assert item['id'] == web_id and item['native_id'] == imported_id
            assert len(bridge.STATE['threads']) == 2, 'One desktop record plus one continuation expected'
            assert hashlib.sha256(source_db.read_bytes()).hexdigest() == original_hash, 'Desktop original changed'
            print(json.dumps({'result': 'passed', 'seconds': round(time.monotonic()-started, 1),
                              'imported_steps': item['gemini_import']['steps'], 'tool_context_recalled': True,
                              'original_tool_history_visible': True, 'web_cli_web_same_id': True,
                              'desktop_original_unchanged': True}), flush=True)


if __name__ == '__main__':
    main()
