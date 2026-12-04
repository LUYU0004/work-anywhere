import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from unittest.mock import patch


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / 'token').write_text('test-token')
        config = {'project_root': str(root), 'project_name': 'mat_llm', 'device_name': '217',
                  'state_file': str(root / 'state.json'), 'token_file': str(root / 'token'), 'claude': 'claude'}
        (root / 'config.json').write_text(json.dumps(config))
        with patch.dict(os.environ, WORKANYWHERE_CONFIG=str(root / 'config.json')):
            spec = importlib.util.spec_from_file_location('bridge_test', Path(__file__).resolve().parents[1] / 'services/bridge/claude_bridge.py')
            self.bridge = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.bridge)

    def tearDown(self):
        self.tmp.cleanup()

    def submit(self, tid=None, **kwargs):
        with self.bridge.LOCK:
            return self.bridge.submit(tid, {'text': 'hello', 'confirmed': True, **kwargs})

    def test_slow_history_does_not_block_projects(self):
        b = self.bridge
        new = self.submit()
        path = Path(self.tmp.name) / 'history.jsonl'
        path.write_text('')
        b.STATE['threads'][new['thread_id']]['native_path'] = str(path)
        entered, release, projects_done = threading.Event(), threading.Event(), threading.Event()
        responses, failures = {}, []
        def slow_history(item):
            entered.set()
            release.wait(5)
            return [{'id': 'native', 'role': 'assistant', 'text': 'hello'}]
        server = ThreadingHTTPServer(('127.0.0.1', 0), b.Handler)
        serving = threading.Thread(target=server.serve_forever, daemon=True)
        serving.start()
        def request(name, route, done=None):
            try:
                req = urllib.request.Request(f'http://127.0.0.1:{server.server_port}' + route,
                                             headers={'X-Voiceide-Bridge-Token': 'test-token'})
                with urllib.request.urlopen(req, timeout=5) as response:
                    responses[name] = json.load(response)
            except Exception as exc:
                failures.append(exc)
            finally:
                if done:
                    done.set()
        history = threading.Thread(target=request, args=('history', '/threads/' + new['thread_id']))
        projects = threading.Thread(target=request, args=('projects', '/projects', projects_done))
        try:
            with patch.object(b.native_sessions, 'history', side_effect=slow_history):
                history.start()
                self.assertTrue(entered.wait(2))
                projects.start()
                try:
                    self.assertTrue(projects_done.wait(1), 'history parsing held the global request lock')
                finally:
                    release.set()
                    history.join(5)
                    projects.join(5)
            self.assertFalse(failures)
            self.assertIn('projects', responses['projects'])
            self.assertEqual(responses['history']['messages'][0]['id'], 'native')
        finally:
            release.set()
            server.shutdown()
            server.server_close()
            serving.join(5)

    def test_queue_validation_and_project_scope(self):
        b = self.bridge
        new = self.submit()
        with self.assertRaises(RuntimeError):
            self.submit(new['thread_id'])
        queued = self.submit(new['thread_id'], mode='queue')
        self.assertEqual(queued['thread_id'], new['thread_id'])
        with self.assertRaises(KeyError):
            self.submit('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa')
        for value in [dict(confirmed=False), dict(model='arbitrary'), dict(text=''), dict(mode='bogus')]:
            with self.assertRaises(ValueError):
                self.submit(**value)
        with b.LOCK:
            snapshot = b.snapshot()
        self.assertEqual(len(snapshot['projects']), 1)
        self.assertEqual(snapshot['provider'], 'claude')
        self.assertEqual(snapshot['projects'][0]['threads'][0]['status']['type'], 'active')
        self.assertTrue(b.STATE_FILE.exists())

    def test_execution_and_resume(self):
        b = self.bridge
        new = self.submit()
        def process(*args, **kwargs):
            class Process:
                stdin = io.StringIO()
                stdout = io.StringIO('\n'.join(json.dumps(e) for e in [
                    {'type': 'system', 'subtype': 'init'},
                    {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'ok'}]}},
                    {'type': 'result', 'result': 'ok', 'is_error': False}]))
                def wait(self): return 0
            return Process()
        with patch.object(b.subprocess, 'Popen', side_effect=process) as run:
            b.execute(b.STATE['jobs'][new['job_id']])
            self.assertIn('--session-id', run.call_args.args[0])
            self.assertEqual(run.call_args.kwargs['cwd'], b.ROOT)
            again = self.submit(new['thread_id'])
            b.execute(b.STATE['jobs'][again['job_id']])
            self.assertIn('--resume', run.call_args.args[0])
        self.assertEqual(b.STATE['jobs'][again['job_id']]['status'], 'completed')
        messages = b.STATE['threads'][new['thread_id']]['messages']
        self.assertEqual(sum(m.get('phase') == 'final_answer' for m in messages), 2)
        self.assertEqual(messages[-1]['phase'], 'turn_completed')

    def test_failed_process_is_reported(self):
        b = self.bridge
        new = self.submit()
        with patch.object(b.subprocess, 'Popen', side_effect=OSError('cannot launch')):
            b.execute(b.STATE['jobs'][new['job_id']])
        self.assertEqual(b.STATE['jobs'][new['job_id']]['status'], 'failed')
        self.assertEqual(b.STATE['threads'][new['thread_id']]['messages'][-1]['phase'], 'turn_failed')

    def test_gemini_native_id_and_resume(self):
        b = self.bridge
        b.GEMINI = True
        b.CONFIG['gemini'] = 'agy'
        with b.LOCK:
            new = b.submit(None, {'text': 'hello', 'confirmed': True}, {'provider': 'gemini', 'root': str(b.ROOT)})
        def process(*args, **kwargs):
            class Process:
                stdin = io.StringIO()
                stdout = io.StringIO('\n'.join(json.dumps(e) for e in [
                    {'event': 'init', 'conversation_id': 'native-gemini-id'},
                    {'event': 'result', 'result': {'status': 'SUCCESS', 'response': 'ok\n'}}]))
                def wait(self): return 0
            return Process()
        with patch.object(b.subprocess, 'Popen', side_effect=process) as run:
            b.execute(b.STATE['jobs'][new['job_id']])
            self.assertNotIn('--conversation', run.call_args.args[0])
            again = self.submit(new['thread_id'])
            b.execute(b.STATE['jobs'][again['job_id']])
            self.assertIn('native-gemini-id', run.call_args.args[0])
        self.assertEqual(b.STATE['jobs'][again['job_id']]['status'], 'completed')
        self.assertEqual(b.STATE['threads'][new['thread_id']]['messages'][-2]['text'], 'ok')


if __name__ == '__main__':
    unittest.main()
