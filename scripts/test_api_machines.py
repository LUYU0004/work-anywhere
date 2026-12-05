import importlib.util
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
THREAD = '0f6c7d9e-1a2b-4c3d-8e9f-0a1b2c3d4e5f'
JOB = 'a' * 32


class FakeBridge:
    """A bridge that answers every request with its own name and records what it was asked."""

    def __init__(self, name, token_file):
        self.name, self.token = name, Path(token_file).read_text().strip()
        self.seen = []
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self):
                bridge.seen.append((self.command, self.path, self.headers.get('X-Voiceide-Bridge-Token')))
                if self.command == 'POST':
                    self.rfile.read(int(self.headers.get('Content-Length', '0')))
                if self.path.startswith('/events'):
                    body, kind = ('event: ready\ndata: {"bridge": "%s"}\n\n' % bridge.name).encode(), 'text/event-stream'
                else:
                    body, kind = json.dumps({'bridge': bridge.name, 'device': bridge.name, 'projects': []}).encode(), 'application/json'
                self.send_response(200)
                self.send_header('Content-Type', kind)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = reply
            do_POST = reply

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def closed_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


class MachineRoutingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.token217, self.token218 = root / 'token-217', root / 'token-218'
        self.token217.write_text('secret-217\n')
        self.token218.write_text('secret-218\n')
        self.b217, self.b218 = FakeBridge('217', self.token217), FakeBridge('218', self.token218)
        self.workspaces = root / 'workspaces.json'
        self.use({'jontyhuang': {'machines': [self.machine('217'), self.machine('218')]}})
        with patch.dict(os.environ, VOICEIDE_WORKSPACES=str(self.workspaces)):
            spec = importlib.util.spec_from_file_location('api_machines_test', ROOT / 'services/api/app.py')
            self.app = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.app)
        self.api = self.app.ApiHTTPServer(('127.0.0.1', 0), self.app.Handler)
        threading.Thread(target=self.api.serve_forever, daemon=True).start()

    def tearDown(self):
        self.api.shutdown()
        self.api.server_close()
        self.b217.close()
        self.b218.close()
        self.tmp.cleanup()

    def machine(self, name, **changes):
        bridge, token = (self.b217, self.token217) if name == '217' else (self.b218, self.token218)
        return {'id': name, 'label': name, 'bridge_port': bridge.port, 'bridge_token_file': str(token), **changes}

    def use(self, workspaces):
        self.workspaces.write_text(json.dumps(workspaces), encoding='utf-8')

    def call(self, path, payload=None, user='jontyhuang'):
        """Return (status, raw body text) the way nginx would forward the request."""
        headers = {'X-WorkAnywhere-User': user}
        body = None
        if payload is not None:
            body = json.dumps(payload).encode()
            headers['Content-Type'] = 'application/json'
        request = urllib.request.Request(f'http://127.0.0.1:{self.api.server_address[1]}{path}', data=body, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, response.read().decode('utf-8')
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode('utf-8')

    def call_json(self, path, payload=None, user='jontyhuang'):
        status, text = self.call(path, payload, user)
        return status, json.loads(text)

    def test_old_format_is_one_machine_called_default(self):
        self.use({'solo': {'bridge_port': self.b217.port, 'bridge_token_file': str(self.token217)}})
        status, data = self.call_json('/api/codex/projects', user='solo')
        self.assertEqual(status, 200)
        self.assertEqual(data['bridge'], '217')
        self.assertEqual(data['machines'], [{'id': 'default', 'label': 'default'}])
        self.assertEqual(data['machine'], 'default')

    def test_without_machine_the_first_machine_answers(self):
        status, data = self.call_json('/api/codex/projects')
        self.assertEqual(status, 200)
        self.assertEqual(data['bridge'], '217')
        self.assertEqual(data['machines'], [{'id': '217', 'label': '217'}, {'id': '218', 'label': '218'}])
        self.assertEqual(data['machine'], '217')
        self.assertEqual(self.b218.seen, [])

    def test_machine_parameter_routes_every_read(self):
        for path in ('/api/codex/projects', '/api/codex/usage', '/api/codex/models',
                     f'/api/codex/threads/{THREAD}?limit=5', f'/api/codex/jobs/{JOB}?after=0'):
            status, data = self.call_json(path + ('&' if '?' in path else '?') + 'machine=218')
            self.assertEqual((status, data['bridge']), (200, '218'), path)
        self.assertEqual(self.b217.seen, [])
        self.assertEqual([seen[1] for seen in self.b218.seen],
                         ['/projects', '/usage', '/models', f'/threads/{THREAD}?limit=5', f'/jobs/{JOB}?after=0'])
        self.assertTrue(all(seen[2] == 'secret-218' for seen in self.b218.seen), 'each bridge gets its own token')

    def test_machine_parameter_routes_both_submissions(self):
        task = {'confirmed': True, 'text': 'hello'}
        for path in (f'/api/codex/projects/{THREAD}/threads?machine=218', f'/api/codex/threads/{THREAD}/turns?machine=218'):
            status, data = self.call_json(path, task)
            self.assertEqual((status, data['bridge']), (200, '218'), path)
        self.assertEqual([seen[:2] for seen in self.b218.seen],
                         [('POST', f'/projects/{THREAD}/threads'), ('POST', f'/threads/{THREAD}/turns')])
        self.assertEqual(self.b217.seen, [])

    def test_stop_goes_to_the_machine_that_runs_the_task(self):
        status, data = self.call_json(f'/api/codex/threads/{THREAD}/stop?machine=218', {})
        self.assertEqual((status, data['bridge']), (200, '218'))
        self.assertEqual([seen[:2] for seen in self.b218.seen], [('POST', f'/threads/{THREAD}/stop')])
        self.assertEqual(self.b217.seen, [])
        # Same guards as sending a message: JSON only, and only from the page's own origin.
        request = urllib.request.Request(f'http://127.0.0.1:{self.api.server_address[1]}/api/codex/threads/{THREAD}/stop',
                                         data=b'{}', headers={'X-WorkAnywhere-User': 'jontyhuang', 'Content-Type': 'text/plain'})
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=10)
        self.assertEqual(caught.exception.code, 415)
        request.add_header('Content-Type', 'application/json')
        request.add_header('Origin', 'https://evil.example')
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=10)
        self.assertEqual(caught.exception.code, 403)
        self.assertEqual(len(self.b218.seen) + len(self.b217.seen), 1, 'refused stops never reach a bridge')

    def test_machine_parameter_routes_live_events(self):
        status, text = self.call(f'/api/codex/events?thread={THREAD}&machine=218')
        self.assertEqual(status, 200)
        self.assertIn('"bridge": "218"', text)
        self.assertEqual(self.b218.seen[0][1], f'/events?thread={THREAD}')
        self.assertEqual(self.b217.seen, [])

    def test_unknown_or_malformed_machine_is_404_with_the_list(self):
        listing = [{'id': '217', 'label': '217'}, {'id': '218', 'label': '218'}]
        for path in ('/api/codex/projects?machine=219', '/api/codex/projects?machine=..%2F217',
                     f'/api/codex/events?thread={THREAD}&machine=219'):
            status, data = self.call_json(path)
            self.assertEqual(status, 404, path)
            self.assertEqual(data, {'error': '没有这台机器', 'machines': listing}, path)
        status, data = self.call_json(f'/api/codex/threads/{THREAD}/turns?machine=219', {'confirmed': True, 'text': 'hi'})
        self.assertEqual((status, data['machines']), (404, listing))
        self.assertEqual(self.b217.seen + self.b218.seen, [])

    def test_offline_machine_is_503_with_the_list(self):
        self.use({'jontyhuang': {'machines': [self.machine('217'), self.machine('218', bridge_port=closed_port())]}})
        status, data = self.call_json('/api/codex/projects?machine=218')
        self.assertEqual(status, 503)
        self.assertEqual(data['machine'], '218')
        self.assertEqual([m['id'] for m in data['machines']], ['217', '218'])

    def test_answers_never_show_ports_or_token_paths(self):
        for path in ('/api/codex/projects', '/api/codex/projects?machine=218', '/api/codex/projects?machine=219'):
            status, text = self.call(path)
            for secret in (str(self.b217.port), str(self.b218.port), str(self.token217), str(self.token218), 'bridge_port', 'secret-'):
                self.assertNotIn(secret, text, path)

    def test_bad_entries_are_skipped_and_the_first_duplicate_wins(self):
        self.use({'jontyhuang': {'machines': [
            self.machine('217', id='bad id!'),
            self.machine('217', bridge_port=80),
            self.machine('217', bridge_token_file=None),
            'not a machine',
            self.machine('218', label=None),
            self.machine('217', id='218'),
        ]}})
        status, data = self.call_json('/api/codex/projects')
        self.assertEqual(status, 200)
        self.assertEqual(data['machines'], [{'id': '218', 'label': '218'}], 'label falls back to id')
        self.assertEqual(data['bridge'], '218')

    def test_no_valid_machine_waits_for_a_computer(self):
        self.use({'jontyhuang': {'machines': [self.machine('217', bridge_port='18998')]}})
        status, data = self.call_json('/api/codex/projects')
        self.assertEqual((status, data['error']), (503, '此工作区尚未绑定电脑'))
        status, text = self.call('/')
        self.assertEqual(status, 200)
        self.assertIn('等待绑定你的电脑', text)


if __name__ == '__main__':
    unittest.main()
