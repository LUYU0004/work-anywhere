"""Regression tests for bridge gzip, capabilities SWR, API static cache, and circuit breaker."""
import gzip
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'services' / 'bridge'))
sys.path.insert(0, str(ROOT / 'services' / 'api'))

import claude_account
import codex_native
import app as api_app


class PerfOverhaulTests(unittest.TestCase):
    def test_capabilities_stale_while_revalidate_returns_immediately(self):
        key = '/fake/codex-swr'
        stale_payload = {'codex': {'available': True, 'version': 'old', 'features': {}}}
        fresh_payload = {'codex': {'available': True, 'version': 'new', 'features': {}}}
        started = threading.Event()
        release = threading.Event()

        def slow_compute(_bin):
            started.set()
            release.wait(timeout=2)
            return fresh_payload

        with codex_native._CAP_LOCK:
            codex_native._CAP_CACHE[key] = (time.monotonic() - codex_native._CAP_TTL - 10, stale_payload)
            codex_native._CAP_REFRESHING.discard(key)
        try:
            with patch.object(codex_native, '_compute_capabilities', side_effect=slow_compute):
                t0 = time.monotonic()
                got = codex_native.probe_capabilities(key)
                elapsed = time.monotonic() - t0
                self.assertEqual(got, stale_payload)
                self.assertLess(elapsed, 0.25, 'stale capabilities must return immediately without blocking')
                self.assertTrue(started.wait(timeout=1), 'background refresh should start')
                release.set()
                deadline = time.monotonic() + 2
                while time.monotonic() < deadline:
                    if codex_native.probe_capabilities(key) == fresh_payload:
                        break
                    time.sleep(0.02)
                self.assertEqual(codex_native.probe_capabilities(key), fresh_payload)
        finally:
            with codex_native._CAP_LOCK:
                codex_native._CAP_CACHE.pop(key, None)
                codex_native._CAP_REFRESHING.discard(key)

    def test_api_static_file_cache_precompresses_and_invalidates_on_change(self):
        with tempfile.TemporaryDirectory() as td:
            sample = Path(td) / 'sample.html'
            sample.write_text('<html>' + ('hello work anywhere ' * 80) + '</html>', encoding='utf-8')
            body1, gz1, etag1 = api_app.Handler._load_static_cached(sample, 'text/html; charset=utf-8')
            self.assertIsNotNone(gz1)
            self.assertEqual(gzip.decompress(gz1), body1)
            self.assertLess(len(gz1), len(body1) // 2)
            # Second call hits memory cache without reading file
            with patch.object(Path, 'read_bytes', side_effect=AssertionError('should serve from cache')):
                body2, gz2, etag2 = api_app.Handler._load_static_cached(sample, 'text/html; charset=utf-8')
            self.assertEqual((body1, gz1, etag1), (body2, gz2, etag2))
            # Mutating file invalidates cache entry
            sample.write_text('<html>' + ('updated content ' * 90) + '</html>', encoding='utf-8')
            body3, gz3, etag3 = api_app.Handler._load_static_cached(sample, 'text/html; charset=utf-8')
            self.assertNotEqual(etag1, etag3)
            self.assertEqual(gzip.decompress(gz3), body3)

    def test_api_bridge_request_circuit_breaker_fast_fails_get_after_timeout(self):
        with tempfile.TemporaryDirectory() as td:
            tok = Path(td) / 'token'
            tok.write_text('secret-token', encoding='ascii')
            base = 'http://127.0.0.1:59991'
            with api_app._BRIDGE_CIRCUIT_LOCK:
                api_app._BRIDGE_CIRCUIT.pop(base, None)
            calls = []

            def timeout_urlopen(req, timeout=None):
                calls.append((req.get_method(), timeout))
                raise TimeoutError('simulated tunnel stall')

            try:
                with patch.object(api_app.urllib.request, 'urlopen', side_effect=timeout_urlopen):
                    code1, data1 = api_app.bridge_request('/projects', base=base, token_file=tok)
                    self.assertEqual(code1, 503)
                    self.assertFalse(data1['online'])
                    self.assertEqual(len(calls), 1, 'timed-out GET must not retry and double the hang')
                    # Second GET should fast-fail via circuit breaker without calling urlopen
                    code2, _ = api_app.bridge_request('/usage', base=base, token_file=tok)
                    self.assertEqual(code2, 503)
                    self.assertEqual(len(calls), 1, 'circuit breaker must short-circuit subsequent GETs')
                    # POST must still bypass the GET circuit breaker
                    code3, _ = api_app.bridge_request('/threads/1/stop', {}, base=base, token_file=tok)
                    self.assertEqual(code3, 503)
                    self.assertEqual(len(calls), 2, 'POST must bypass the GET circuit breaker')
            finally:
                with api_app._BRIDGE_CIRCUIT_LOCK:
                    api_app._BRIDGE_CIRCUIT.pop(base, None)

    def test_bridge_send_json_supports_gzip_compression(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tok = root / 'token'
            tok.write_text('tok123', encoding='ascii')
            cfg = root / 'config.json'
            cfg.write_text(json.dumps({
                'project_root': str(root),
                'project_name': 'demo',
                'device_name': 'test',
                'claude': '/bin/true',
                'state_file': str(root / 'state.json'),
                'token_file': str(tok),
                'port': 0,
            }), encoding='utf-8')
            with patch.dict(os.environ, {'WORKANYWHERE_CONFIG': str(cfg)}):
                spec = importlib.util.spec_from_file_location('claude_bridge_gzip_test', ROOT / 'services' / 'bridge' / 'claude_bridge.py')
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
            # Populate enough threads so /projects exceeds 1024 bytes
            for i in range(15):
                tid = f'00000000-0000-4000-8000-{i:012d}'
                mod.STATE['threads'][tid] = {
                    'id': tid, 'title': f'Long thread title number {i} for gzip test',
                    'provider': 'claude', 'cwd': str(root), 'model': 'default',
                    'resumable': False, 'messages': [], 'updated_at': time.time(),
                }
            server = mod.BridgeHTTPServer(('127.0.0.1', 0), mod.Handler)
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                url = f'http://127.0.0.1:{server.server_port}/projects'
                req_gz = urllib.request.Request(url, headers={'X-Voiceide-Bridge-Token': 'tok123', 'Accept-Encoding': 'gzip'})
                with urllib.request.urlopen(req_gz, timeout=5) as r:
                    self.assertEqual(r.headers.get('Content-Encoding'), 'gzip')
                    raw_gz = r.read()
                    parsed = json.loads(gzip.decompress(raw_gz))
                req_plain = urllib.request.Request(url, headers={'X-Voiceide-Bridge-Token': 'tok123'})
                with urllib.request.urlopen(req_plain, timeout=5) as r2:
                    self.assertIsNone(r2.headers.get('Content-Encoding'))
                    raw_plain = r2.read()
                self.assertLess(len(raw_gz), len(raw_plain))
                self.assertEqual(len(parsed['projects']), 1)
            finally:
                server.shutdown()
                server.server_close()

    def test_gemini_and_codex_account_persist_and_restore_usage(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            home = root / 'home'
            token_dir = home / '.gemini' / 'antigravity-cli'
            token_dir.mkdir(parents=True)
            tok_file = token_dir / 'antigravity-oauth-token'
            tok_file.write_text('v1', encoding='utf-8')
            g_state = root / 'gemini-usage.json'
            g1 = claude_account.GeminiAccount('/bin/true', str(root), home=home, state_file=g_state)
            g1.usage = {'rateLimitsByLimitId': {'g': {'primary': {'usedPercent': 12, 'windowDurationMins': 300}}}, 'stale': False}
            g1.usage_at = time.time()
            g1._save_usage()
            self.assertTrue(g_state.exists())
            # Same auth signature restores immediately without "读取中"
            g2 = claude_account.GeminiAccount('/bin/true', str(root), home=home, state_file=g_state)
            self.assertEqual(g2.usage['rateLimitsByLimitId']['g']['primary']['usedPercent'], 12)
            # Changing auth token file invalidates restored usage
            tok_file.write_text('v2-changed-size', encoding='utf-8')
            g3 = claude_account.GeminiAccount('/bin/true', str(root), home=home, state_file=g_state)
            self.assertEqual(g3.usage['rateLimitsByLimitId'], {})

            c_state = root / 'codex-usage.json'
            c1 = claude_account.CodexAccount(lambda: '/bin/true', state_file=c_state)
            c1.usage = {'rateLimitsByLimitId': {'codex': {'primary': {'usedPercent': 45, 'windowDurationMins': 10080}}}, 'stale': False}
            c1.usage_at = time.time()
            c1._save_usage()
            c2 = claude_account.CodexAccount(lambda: '/bin/true', state_file=c_state)
            self.assertEqual(c2.usage['rateLimitsByLimitId']['codex']['primary']['usedPercent'], 45)

    def test_index_html_dynamic_bundle_splitting_and_immutable_cache(self):
        import http.client
        import re
        from web_sessions import SessionStore

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            workspaces = root / 'workspaces.json'
            workspaces.write_text(json.dumps({'alice': {'bridge_port': 59999, 'bridge_token_file': str(root / 'tok')}}))
            (root / 'tok').write_text('tok', encoding='ascii')
            prev_ws = api_app.WORKSPACES
            prev_store = api_app.Handler.session_store
            prev_team = api_app.Handler.team_store
            prev_names = api_app.Handler.machine_names
            api_app.WORKSPACES = workspaces
            api_app.Handler.session_store = SessionStore(root / 'sessions.sqlite3')
            api_app.Handler.team_store = api_app.TeamShareStore(root / 'team.sqlite3')
            api_app.Handler.machine_names = api_app.MachineNames(root)
            server = api_app.ApiHTTPServer(('127.0.0.1', 0), api_app.Handler)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                conn = http.client.HTTPConnection(*server.server_address, timeout=10)
                headers = {'X-WorkAnywhere-User': 'alice', 'Accept-Encoding': 'gzip'}
                conn.request('GET', '/', headers=headers)
                r1 = conn.getresponse()
                raw_gz = r1.read()
                self.assertEqual(r1.status, 200)
                self.assertEqual(r1.getheader('Content-Encoding'), 'gzip')
                etag = r1.getheader('ETag')
                self.assertTrue(etag)
                html_text = gzip.decompress(raw_gz).decode('utf-8')
                orig_size = (ROOT / 'apps/mobile/index.html').stat().st_size
                self.assertLess(len(html_text.encode('utf-8')), orig_size // 4,
                                'slimmed HTML should shed >75% of inline CSS/JS')
                self.assertLess(len(raw_gz), 60_000, 'gzipped slim HTML should be under 60 KB')
                # Small boot scripts stay inline
                self.assertIn('<script id="connectionBootRecovery">', html_text)
                self.assertIn('<script id="themeBoot">', html_text)
                # Large bundles are extracted to content-hashed /assets/bundle-* URLs
                bundle_urls = re.findall(r'/assets/bundle-[0-9a-f]{16}\.(?:css|js)', html_text)
                self.assertGreaterEqual(len(bundle_urls), 4)
                self.assertIn('<script id="markdownBundled" src="/assets/bundle-', html_text)
                self.assertIn('<script id="uiLanguages" src="/assets/bundle-', html_text)
                # Reuse the SAME HTTP/1.1 connection for 304 on / and immutable 200+304 on a bundle
                conn.request('GET', '/', headers={**headers, 'If-None-Match': etag})
                r2 = conn.getresponse()
                self.assertEqual(r2.status, 304)
                self.assertEqual(r2.read(), b'')
                first_bundle = bundle_urls[0]
                conn.request('GET', first_bundle, headers=headers)
                r3 = conn.getresponse()
                b_raw = r3.read()
                self.assertEqual(r3.status, 200)
                self.assertEqual(r3.getheader('Content-Encoding'), 'gzip')
                self.assertIn('immutable', r3.getheader('Cache-Control') or '')
                b_etag = r3.getheader('ETag')
                self.assertGreater(len(gzip.decompress(b_raw)), 8192)
                conn.request('GET', first_bundle, headers={**headers, 'If-None-Match': b_etag})
                r4 = conn.getresponse()
                self.assertEqual(r4.status, 304)
                self.assertEqual(r4.read(), b'')
                conn.close()
            finally:
                server.shutdown()
                server.server_close()
                api_app.WORKSPACES = prev_ws
                api_app.Handler.session_store = prev_store
                api_app.Handler.team_store = prev_team
                api_app.Handler.machine_names = prev_names

    def test_session_store_caches_lookups_and_revokes_immediately(self):
        import sqlite3
        from web_sessions import SessionStore

        with tempfile.TemporaryDirectory() as td:
            now = [1_800_000_000.0]
            store = SessionStore(Path(td) / 'sessions.sqlite3', clock=lambda: now[0])
            token = store.create('alice', False)
            with patch.object(sqlite3, 'connect', side_effect=AssertionError('should hit memory cache')):
                self.assertEqual(store.user(token), 'alice')
                self.assertEqual(store.user(token), 'alice')
            # Revoking must invalidate cache immediately
            store.revoke(token)
            self.assertIsNone(store.user(token))
            # Expiry must also invalidate cache immediately without waiting for TTL
            token2 = store.create('bob', False)
            self.assertEqual(store.user(token2), 'bob')
            now[0] += 9 * 3600
            with patch.object(sqlite3, 'connect', side_effect=AssertionError('expired cache entry should fail without DB')):
                self.assertIsNone(store.user(token2))

    def test_bridge_http11_pool_reuses_connection_and_recovers_stale_socket(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        seen_ports = []
        close_next = [False]

        class KeepAliveBridge(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'
            def log_message(self, *args):
                pass
            def do_GET(self):
                seen_ports.append(self.client_address[1])
                if close_next[0]:
                    close_next[0] = False
                    self.close_connection = True
                    self.connection.close()
                    return
                body = json.dumps({'ok': True, 'n': len(seen_ports)}).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(('127.0.0.1', 0), KeepAliveBridge)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f'http://127.0.0.1:{srv.server_port}'
        with tempfile.TemporaryDirectory() as td:
            tok = Path(td) / 'tok'
            tok.write_text('secret', encoding='ascii')
            try:
                for _ in range(5):
                    code, data = api_app.bridge_request('/projects', base=base, token_file=tok)
                    self.assertEqual(code, 200)
                    self.assertTrue(data['ok'])
                self.assertEqual(len(set(seen_ports)), 1, f'expected 1 reused TCP connection, got ports {seen_ports}')
                # Simulate remote idle drop on the pooled socket; bridge_request must recover transparently
                close_next[0] = True
                code, data = api_app.bridge_request('/projects', base=base, token_file=tok)
                self.assertEqual(code, 200)
                self.assertTrue(data['ok'])
            finally:
                srv.shutdown()
                srv.server_close()

    def test_read_goals_sqlite_caches_by_file_signature(self):
        import sqlite3

        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            db = home / 'goals_1.sqlite'
            with sqlite3.connect(db) as con:
                con.execute(
                    'CREATE TABLE thread_goals (thread_id TEXT, objective TEXT, status TEXT, '
                    'token_budget INTEGER, tokens_used INTEGER, time_used_seconds INTEGER, '
                    'created_at_ms INTEGER, updated_at_ms INTEGER)'
                )
                con.execute("INSERT INTO thread_goals VALUES ('t1', 'ship fast', 'active', 0, 0, 0, 1000, 2000)")
                con.commit()
            first = codex_native.read_goals_sqlite(home)
            self.assertEqual(first['t1']['objective'], 'ship fast')
            with patch.object(codex_native.sqlite3, 'connect', side_effect=AssertionError('should hit goals cache')):
                second = codex_native.read_goals_sqlite(home)
            self.assertEqual(second['t1']['objective'], 'ship fast')
            # Mutating DB invalidates cache
            with sqlite3.connect(db) as con:
                con.execute("UPDATE thread_goals SET objective = 'ship even faster' WHERE thread_id = 't1'")
                con.commit()
            st = db.stat()
            os.utime(db, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
            third = codex_native.read_goals_sqlite(home)
            self.assertEqual(third['t1']['objective'], 'ship even faster')


if __name__ == '__main__':
    unittest.main()
