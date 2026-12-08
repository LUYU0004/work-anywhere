"""Opt-in, three-turn real agy check: bridge -> CLI -> bridge. Uses only a scratch project.

Run with --run. Existing conversations and the running bridge are never modified.
The only conversation deleted is the new one created by this probe.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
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
        parser.error('Pass --run to make three real Gemini requests')
    config = json.loads((Path.home() / '.config/workanywhere/config.json').read_text())
    native_id = None
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix='workanywhere-gemini-roundtrip-') as temp:
        scratch = Path(temp)
        (scratch / 'token').write_text('probe-only-token')
        cfg = {**config, 'project_root': str(scratch), 'state_file': str(scratch / 'state.json'),
               'token_file': str(scratch / 'token'), 'multi_provider': True, 'gemini_enabled': True}
        (scratch / 'config.json').write_text(json.dumps(cfg))
        with patch.dict(os.environ, WORKANYWHERE_CONFIG=str(scratch / 'config.json')):
            spec = importlib.util.spec_from_file_location('gemini_probe_bridge', ROOT / 'services/bridge/claude_bridge.py')
            bridge = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(bridge)
        web_marker, cli_marker = 'WEB_' + uuid.uuid4().hex[:12], 'CLI_' + uuid.uuid4().hex[:12]
        def execute(text, thread_id=None):
            result = bridge.post_turn(thread_id, {'text': text, 'confirmed': True},
                                      {'provider': 'gemini', 'root': str(scratch)})
            bridge.execute(bridge.STATE['jobs'][result['job_id']])
            job = bridge.STATE['jobs'][result['job_id']]
            if job['status'] != 'completed':
                raise RuntimeError('Probe bridge turn failed: ' + job.get('error', job['status']))
            return result, bridge.STATE['threads'][result['thread_id']]
        try:
            first, item = execute('Integration check only. Do not use tools, read or modify files, or run commands. '
                                  'Remember the exact token ' + web_marker + ' for later turns. Reply only READY.')
            native_id = item['native_id']
            assert bridge.gemini_cli_resume(item)['session_id'] == native_id
            print('Bridge created a resumable native conversation.', flush=True)
            message = ('Integration check only. Do not use tools or run commands. Reply with the exact WEB_ token '
                       'from the previous turn. Also remember this new token for later: ' + cli_marker)
            command = [cfg['gemini'], '--conversation', native_id, '--input-format', 'stream-json',
                       '--output-format', 'stream-json', '--log-file', str(scratch / 'cli.log')]
            cli = subprocess.run(command, cwd=scratch, input=json.dumps({'event': 'user', 'message': {
                'role': 'user', 'content': message}}) + '\n', text=True, capture_output=True, timeout=120)
            events = []
            for line in cli.stdout.splitlines():
                try:
                    events.append(json.loads(line))
                except ValueError:
                    pass
            result = next((e.get('result', {}) for e in reversed(events) if e.get('event') == 'result'), {})
            assert cli.returncode == 0 and result.get('status') == 'SUCCESS', 'CLI resume did not complete'
            assert web_marker in result.get('response', ''), 'CLI lost the bridge turn context'
            assert next(e['conversation_id'] for e in events if e.get('event') == 'init') == native_id
            print('CLI resumed the same native id and recalled the bridge message.', flush=True)
            # The production scanner ignores /tmp; this process restricts discovery to our one scratch project.
            with patch.object(bridge.native_sessions, 'allowed_root', side_effect=lambda value: str(scratch) if value and Path(value).resolve() == scratch else None):
                bridge.refresh_native()
            assert set(bridge.STATE['threads']) == {first['thread_id']}, 'Discovery split one native session into two web threads'
            history = bridge.native_sessions.history(item)
            assert any(m['role'] == 'user' and cli_marker in m.get('text', '') for m in history), 'CLI message missing from web history'
            assert any(m['role'] == 'assistant' and web_marker in m.get('text', '') for m in history), 'CLI response missing from web history'
            last, item = execute('Integration check only. Do not use tools. Reply with both remembered tokens, WEB_ and CLI_, '
                                 'from the earlier two turns. Do not invent a token.', first['thread_id'])
            final = next(m['text'] for m in reversed(item['messages']) if m['role'] == 'assistant')
            assert web_marker in final and cli_marker in final, 'Returning to the bridge lost CLI context'
            assert item['native_id'] == native_id and last['thread_id'] == first['thread_id']
            print(json.dumps({'result': 'passed', 'seconds': round(time.monotonic()-started, 1),
                              'web_cli_web_same_native_id': True, 'both_markers_recalled': True,
                              'cli_messages_visible_in_web_history': True, 'web_thread_count': len(bridge.STATE['threads'])}), flush=True)
        finally:
            if native_id:
                cleanup = subprocess.run([cfg['gemini'], 'conversations', 'clean', '-y', native_id],
                                         cwd=scratch, capture_output=True, timeout=30)
                print('Probe conversation cleanup:', 'done' if cleanup.returncode == 0 else 'failed; retained for inspection', flush=True)


if __name__ == '__main__':
    main()
