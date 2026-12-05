"""Exercise the production Nginx auth routes with disposable credentials.

Requires Docker, openssl and Python 3.10+. Set PLAYWRIGHT_MODULE to also run
mobile/desktop browser checks. Only temporary files and a disposable local
Nginx container are used; no cloud service or real credentials are accessed.
"""
import base64
import http.client
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'services/api'))
import app
from web_sessions import COOKIE_NAME, SessionStore


class TestHandler(app.Handler):
    def log_message(self, *args):
        pass

    def handle(self):
        try:
            super().handle()
        except ConnectionError:
            pass  # Browser close/reload intentionally cancels in-flight reads.


def port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def main():
    with tempfile.TemporaryDirectory(prefix='workanywhere-auth-test-') as directory:
        fixture = Path(directory)
        fixture.chmod(0o755)
        tls_port, http_port = port(), port()
        origin = f'https://localhost:{tls_port}'
        workspaces = fixture / 'workspaces.json'
        workspaces.write_text(json.dumps({'alice': {'bridge_port': port(), 'bridge_token_file': str(fixture / 'token')},
                                         'bob': {}, app.OWNER_USER: {}, '测试': {}}))
        (fixture / 'token').write_text('synthetic-test-token')
        app.WORKSPACES = workspaces
        app.REGISTRY = fixture / 'registry.json'
        app.REGISTRY.write_text('{}')
        app.Handler.session_store = SessionStore(fixture / 'sessions.sqlite3')
        app.Handler.allowed_origin = origin
        server = app.ApiHTTPServer(('127.0.0.1', 0), TestHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        password = 'test-only-password'
        hashed = subprocess.check_output(['openssl', 'passwd', '-apr1', '-stdin'],
                                         input=(password + '\n').encode()).decode().strip()
        (fixture / 'htpasswd').write_text(''.join(f'{name}:{hashed}\n' for name in ['alice', 'bob', app.OWNER_USER, '测试']))
        (fixture / 'htpasswd').chmod(0o644)
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                        '-subj', '/CN=localhost', '-keyout', str(fixture / 'key.pem'),
                        '-out', str(fixture / 'cert.pem')], check=True, capture_output=True)
        site = (ROOT / 'deploy/996.nginx').read_text()
        for old, new in [('listen 80;', f'listen 127.0.0.1:{http_port};'),
                         ('listen [::]:80;', ''), ('listen 443 ssl;', f'listen 127.0.0.1:{tls_port} ssl;'),
                         ('listen [::]:443 ssl;', ''),
                         ('/etc/letsencrypt/live/996.oridock.com/fullchain.pem', '/fixture/cert.pem'),
                         ('/etc/letsencrypt/live/996.oridock.com/privkey.pem', '/fixture/key.pem'),
                         ('/etc/nginx/voiceide.htpasswd', '/fixture/htpasswd'),
                         ('127.0.0.1:18996', f'127.0.0.1:{server.server_port}'),
                         ('rate=10r/m', 'rate=1000r/s')]:
            site = site.replace(old, new)
        (fixture / 'site.conf').write_text(site)
        (fixture / 'nginx.conf').write_text('events {}\nhttp { access_log off; include /fixture/site.conf; }\n')
        container = 'workanywhere-auth-test-' + uuid.uuid4().hex[:8]
        def request(path, method='GET', payload=None, headers=None):
            conn = http.client.HTTPSConnection('localhost', tls_port, timeout=10,
                                               context=ssl._create_unverified_context())
            conn.request(method, path, json.dumps(payload) if payload is not None else None, headers or {})
            res = conn.getresponse()
            result = res.status, dict(res.getheaders()), res.read()
            conn.close()
            return result
        def basic(user, secret=password):
            return 'Basic ' + base64.b64encode(f'{user}:{secret}'.encode()).decode()
        def login(user, remember=True, secret=password):
            return request('/api/auth/login', 'POST', {'remember': remember},
                           {'Origin': origin, 'Content-Type': 'application/json', 'Authorization': basic(user, secret)})
        try:
            subprocess.run(['docker', 'run', '--rm', '-d', '--name', container, '--network', 'host',
                            '--memory', '128m', '--cpus', '1', '-v', f'{fixture}:/fixture:ro',
                            'nginx:stable-alpine', 'nginx', '-c', '/fixture/nginx.conf', '-g', 'daemon off;'],
                           check=True, capture_output=True)
            for _ in range(50):
                try:
                    request('/login')
                    break
                except OSError:
                    time.sleep(.1)
            else:
                raise AssertionError('Nginx did not start')
            subprocess.run(['docker', 'exec', container, 'nginx', '-t', '-c', '/fixture/nginx.conf'], check=True)
            assert request('/')[0] == 303
            assert request('/api/health', headers={'X-WorkAnywhere-User': app.OWNER_USER})[0] == 401
            for path in ('/api/auth/verify', '/_workanywhere_session'):
                assert request(path)[0] == 404
            status, headers, _ = login('alice', secret='wrong')
            assert status == 403, status
            status, headers, _ = login('alice')
            assert status == 200 and 'Max-Age=2592000' in headers['Set-Cookie']
            alice_cookie = headers['Set-Cookie'].split(';')[0]
            assert request('/api/health', headers={'Cookie': alice_cookie})[0] == 200
            # Cookie identity wins over supplied Basic credentials and user headers.
            assert request('/api/projects', headers={'Cookie': alice_cookie,
                'Authorization': basic(app.OWNER_USER), 'X-WorkAnywhere-User': app.OWNER_USER})[0] == 403
            assert request('/api/health', headers={'Cookie': alice_cookie, 'Authorization': basic('bob', 'wrong')})[0] == 200
            status, headers, _ = login('bob', remember=False)
            assert status == 200 and 'Max-Age=' not in headers['Set-Cookie']
            bob_cookie = headers['Set-Cookie'].split(';')[0]
            assert 'bob 的工作区' in request('/', headers={'Cookie': bob_cookie})[2].decode()
            status, headers, _ = login('测试')
            assert status == 200
            assert '测试 的工作区' in request('/', headers={'Cookie': headers['Set-Cookie'].split(';')[0]})[2].decode()
            # Legacy explicit Basic remains usable without cookies.
            assert request('/api/health', headers={'Authorization': basic('alice')})[0] == 200
            assert request('/api/health', headers={'Authorization': basic('alice', 'wrong')})[0] == 401
            assert request('/api/codex/projects/11111111-1111-1111-1111-111111111111/threads',
                'POST', {'confirmed': True, 'text': 'synthetic test'},
                {'Content-Type': 'application/json', 'Authorization': basic('bob')})[0] == 503
            # The old cached Basic password must not undo a browser logout.
            browser_cookie = '__Host-workanywhere-browser=1'
            assert request('/api/health', headers={'Cookie': browser_cookie, 'Authorization': basic('alice')})[0] == 401
            status, _, _ = request('/api/auth/logout', 'POST', {}, {'Cookie': alice_cookie,
                'Origin': origin, 'Content-Type': 'application/json'})
            assert status == 200
            assert request('/api/health', headers={'Cookie': alice_cookie})[0] == 401
            print('Nginx integration: cookie/Basic routing, identity isolation, Unicode accounts, logout, spoofing checks passed', flush=True)
            if os.environ.get('PLAYWRIGHT_MODULE'):
                subprocess.run(['node', str(ROOT / 'scripts/test_web_login.cjs')], check=True, cwd=ROOT,
                               env={**os.environ, 'LOGIN_TEST_ORIGIN': origin, 'LOGIN_TEST_PASSWORD': password})
        except Exception:
            subprocess.run(['docker', 'logs', '--tail', '20', container])
            raise
        finally:
            subprocess.run(['docker', 'rm', '-f', container], capture_output=True)
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == '__main__':
    main()
