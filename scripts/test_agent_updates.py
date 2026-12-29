"""Tests for coding-agent version checks, confirmed background upgrades, API routing, and packaging."""
import base64
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'services/api'))
sys.path.insert(0, str(ROOT / 'services/bridge'))
sys.path.insert(0, str(ROOT / 'services/personal'))
sys.path.insert(0, str(ROOT / 'services/connect'))
sys.path.insert(0, str(ROOT / 'scripts'))

import agent_updates
from agent_updates import AgentUpdateManager, is_newer, parse_version
import workspace_routes
import wire
import build_installer


class VersionParsingTests(unittest.TestCase):
    def test_parses_all_cli_formats_and_compares_semver(self):
        self.assertEqual(parse_version('2.1.301 (Claude Code)'), '2.1.301')
        self.assertEqual(parse_version('codex-cli 0.177.3'), '0.177.3')
        self.assertEqual(parse_version('1.6.1\n'), '1.6.1')
        self.assertEqual(parse_version('v1.2.3-beta.1'), '1.2.3-beta.1')
        self.assertIsNone(parse_version('not-a-version'))
        self.assertIsNone(parse_version(None))
        self.assertTrue(is_newer('2.1.358', '2.1.301'))
        self.assertTrue(is_newer('0.180.0', '0.177.3'))
        self.assertTrue(is_newer('1.6.4', '1.6.1'))
        self.assertTrue(is_newer('1.2.3', '1.2.3-beta.1'))
        self.assertFalse(is_newer('1.2.3-beta.1', '1.2.3'))
        self.assertFalse(is_newer('2.1.301', '2.1.301'))
        self.assertFalse(is_newer('2.1.300', '2.1.301'))


class AgentUpdateManagerTests(unittest.TestCase):
    def wait_until(self, predicate, timeout=4.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.02)
        self.fail('Condition not met before timeout')

    def test_automatic_check_and_confirmed_upgrade_flow(self):
        installed = {'claude': '2.1.301', 'codex': '0.177.3', 'gemini': '1.6.1'}
        latest = {'claude': '2.1.358', 'codex': '0.177.3', 'gemini': '1.6.4'}
        upgraded = []
        commands = []

        def run_cmd(args, stop_event, timeout):
            commands.append(args)
            if 'claude' in args[0]:
                installed['claude'] = '2.1.358'
            return 0, False

        manager = AgentUpdateManager(
            {p: (lambda p=p: f'/fake/bin/{p}') for p in ('claude', 'codex', 'gemini')},
            on_upgraded=upgraded.append,
            check_interval=3600,
            manual_cooldown=0,
            version_reader=lambda p, _b: installed[p],
            latest_fetcher=lambda p: latest[p],
            command_runner=run_cmd,
        )

        # Snapshot triggers non-blocking background version check.
        manager.snapshot()
        self.wait_until(lambda: not any(v['checking'] for v in manager.snapshot(auto_refresh=False)['providers'].values())
                        and manager.snapshot(auto_refresh=False)['providers']['claude']['checkedAt'] is not None)
        snap = manager.snapshot(auto_refresh=False)
        self.assertTrue(snap['supported'])
        self.assertTrue(snap['canUpgrade'])
        self.assertTrue(snap['updateAvailable'])
        self.assertEqual(snap['availableProviders'], ['claude', 'gemini'])
        self.assertEqual(snap['providers']['claude']['currentVersion'], '2.1.301')
        self.assertEqual(snap['providers']['claude']['latestVersion'], '2.1.358')
        self.assertTrue(snap['providers']['claude']['updateAvailable'])
        self.assertFalse(snap['providers']['codex']['updateAvailable'])
        self.assertEqual(commands, [], 'Version checks must never auto-upgrade')

        # Unconfirmed upgrade requests are rejected.
        self.assertEqual(manager.request({'action': 'upgrade', 'provider': 'claude', 'confirmed': False})[0], 400)
        self.assertEqual(manager.request({'action': 'upgrade', 'provider': 'claude'})[0], 400)
        self.assertEqual(manager.request({'action': 'upgrade', 'provider': 'unknown', 'confirmed': True})[0], 404)
        self.assertEqual(commands, [])

        # Confirmed upgrade runs in background and updates state.
        code, body = manager.request({'action': 'upgrade', 'provider': 'claude', 'confirmed': True})
        self.assertEqual(code, 200)
        self.wait_until(lambda: manager.snapshot(auto_refresh=False)['providers']['claude']['upgrade']['state'] == 'succeeded')
        done = manager.snapshot(auto_refresh=False)
        self.assertEqual(done['providers']['claude']['currentVersion'], '2.1.358')
        self.assertFalse(done['providers']['claude']['updateAvailable'])
        self.assertEqual(done['availableProviders'], ['gemini'])
        self.assertEqual(upgraded, ['claude'])
        self.assertEqual(commands, [['/fake/bin/claude', 'update']])

    def test_waits_until_idle_and_blocks_duplicate_upgrade(self):
        busy = {'codex': True}
        installed = {'codex': '0.177.3'}
        release_cmd = threading.Event()

        def run_cmd(_args, _stop, _timeout):
            release_cmd.wait(3)
            installed['codex'] = '0.180.0'
            return 0, False

        manager = AgentUpdateManager(
            {'codex': lambda: '/fake/bin/codex'},
            is_busy=lambda p: busy[p],
            idle_poll_interval=0.02,
            version_reader=lambda p, _b: installed[p],
            latest_fetcher=lambda _p: '0.180.0',
            command_runner=run_cmd,
        )
        manager.snapshot()
        self.wait_until(lambda: manager.snapshot(auto_refresh=False)['providers']['codex']['checkedAt'] is not None)

        code, body = manager.request({'action': 'upgrade', 'provider': 'codex', 'confirmed': True})
        self.assertEqual(code, 200)
        self.assertEqual(body['providers']['codex']['upgrade']['state'], 'waiting_idle')
        # Second concurrent upgrade is rejected with 409.
        self.assertEqual(manager.request({'action': 'upgrade', 'provider': 'codex', 'confirmed': True})[0], 409)

        # Once the running task finishes, upgrade starts automatically.
        busy['codex'] = False
        self.wait_until(lambda: manager.snapshot(auto_refresh=False)['providers']['codex']['upgrade']['state'] == 'upgrading')
        release_cmd.set()
        self.wait_until(lambda: manager.snapshot(auto_refresh=False)['providers']['codex']['upgrade']['state'] == 'succeeded')
        self.assertEqual(manager.snapshot(auto_refresh=False)['providers']['codex']['currentVersion'], '0.180.0')

    def test_cancel_while_waiting_idle_and_while_running_real_subprocess(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        script = Path(tmp.name) / 'fake_cli'
        script.write_text('#!' + sys.executable + '\nimport sys, time\nif "--version" in sys.argv:\n    print("1.0.0")\n    sys.exit(0)\ntime.sleep(30)\n')
        script.chmod(0o700)

        manager = AgentUpdateManager(
            {'claude': lambda: str(script)},
            latest_fetcher=lambda _p: '1.1.0',
            npm_fallback=lambda _p, _b: None,
        )
        manager.snapshot()
        self.wait_until(lambda: manager.snapshot(auto_refresh=False)['providers']['claude']['checkedAt'] is not None)
        code, body = manager.request({'action': 'upgrade', 'provider': 'claude', 'confirmed': True})
        self.assertEqual(code, 200)
        upgrade_id = body['providers']['claude']['upgrade']['id']
        self.wait_until(lambda: manager.snapshot(auto_refresh=False)['providers']['claude']['upgrade']['state'] == 'upgrading')

        cancel_code, cancel_body = manager.request({'action': 'cancel', 'provider': 'claude', 'id': upgrade_id})
        self.assertEqual(cancel_code, 200)
        self.wait_until(lambda: manager.snapshot(auto_refresh=False)['providers']['claude']['upgrade']['state'] == 'cancelled')
        self.assertEqual(manager.snapshot(auto_refresh=False)['providers']['claude']['currentVersion'], '1.0.0')

    def test_manual_upgrade_without_latest_version_and_sanitized_command(self):
        installed = {'codex': '0.177.3'}
        seen = []

        def run_cmd(args, _stop, _timeout):
            seen.append(args)
            if args[0] == 'npm':
                installed['codex'] = '0.180.0'
            return 0, False

        manager = AgentUpdateManager(
            {'codex': lambda: '/secret/home/node_modules/@openai/codex/bin/codex.js', 'gemini': lambda: '/opt/agy'},
            version_reader=lambda p, _b: installed.get(p, '1.6.4'),
            latest_fetcher=lambda _p: None,
            command_runner=run_cmd,
            npm_fallback=lambda p, _b: ['npm', 'install', '-g', '@openai/codex@latest'] if p == 'codex' else None,
        )
        manager.snapshot()
        self.wait_until(lambda: not any(v['checking'] for v in manager.snapshot(auto_refresh=False)['providers'].values())
                        and manager.snapshot(auto_refresh=False)['providers']['codex']['checkedAt'] is not None)
        snap = manager.snapshot(auto_refresh=False)
        codex_info = snap['providers']['codex']
        self.assertFalse(codex_info['updateAvailable'])
        self.assertTrue(codex_info['canManualUpgrade'])
        self.assertEqual(codex_info['manualCommand'], 'npm install -g @openai/codex@latest')
        self.assertNotIn('/secret/home', codex_info['manualCommand'])
        self.assertEqual(snap['providers']['gemini']['manualCommand'], 'agy update')
        self.assertIsNotNone(codex_info.get('checkError'))

        # Customer must still confirm explicitly before manual upgrade runs.
        self.assertEqual(manager.request({'action': 'upgrade', 'provider': 'codex', 'confirmed': False})[0], 400)
        self.assertEqual(seen, [])

        # Confirmed manual upgrade falls back to npm when primary exits 0 without changing version.
        code, _ = manager.request({'action': 'upgrade', 'provider': 'codex', 'confirmed': True})
        self.assertEqual(code, 200)
        self.wait_until(lambda: manager.snapshot(auto_refresh=False)['providers']['codex']['upgrade']['state'] == 'succeeded')
        done = manager.snapshot(auto_refresh=False)['providers']['codex']
        self.assertEqual(done['currentVersion'], '0.180.0')
        self.assertEqual(done['latestVersion'], '0.180.0')
        self.assertNotIn('checkError', done)
        self.assertEqual(seen, [['/secret/home/node_modules/@openai/codex/bin/codex.js', 'update'],
                                ['npm', 'install', '-g', '@openai/codex@latest']])

    def test_npm_fallback_uses_the_prefix_where_the_cli_is_installed(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        prefix = Path(tmp.name) / 'npm-global'
        binary = prefix / 'lib' / 'node_modules' / '@anthropic-ai' / 'claude-code' / 'bin' / 'claude.exe'
        binary.parent.mkdir(parents=True)
        binary.write_text('', encoding='utf-8')
        link = Path(tmp.name) / 'bin' / 'claude'
        link.parent.mkdir()
        link.symlink_to(binary)
        with patch('shutil.which', return_value='/usr/bin/npm'):
            command = agent_updates.npm_fallback_command('claude', link)
            self.assertEqual(command, ['/usr/bin/npm', 'install', '-g', '--prefix', str(prefix), '@anthropic-ai/claude-code@latest'])
            self.assertIsNone(agent_updates.npm_fallback_command('claude', str(Path(tmp.name) / 'other' / 'claude')))
        bundled_npm = prefix / 'bin' / 'npm'
        bundled_npm.parent.mkdir(parents=True, exist_ok=True)
        bundled_npm.write_text('', encoding='utf-8')
        with patch('shutil.which', return_value=None):
            self.assertEqual(agent_updates.npm_fallback_command('claude', str(binary)),
                             [str(bundled_npm), 'install', '-g', '--prefix', str(prefix), '@anthropic-ai/claude-code@latest'])

    def test_permission_failure_reason_is_exposed_without_local_paths(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        (home / '.claude').mkdir()
        (home / '.claude' / '.last-update-result.json').write_text(json.dumps({
            'outcome': 'failed', 'status': 'no_permissions', 'path': 'npm-global',
            'version_from': '2.1.337', 'version_to': '2.1.358'}), encoding='utf-8')
        note = agent_updates.claude_update_failure_hint(home)
        self.assertIn('权限', note)
        self.assertNotIn(str(home), note)

        installed = {'claude': '2.1.337'}
        manager = AgentUpdateManager(
            {'claude': lambda: '/fake/bin/claude'},
            version_reader=lambda p, _b: installed[p],
            latest_fetcher=lambda _p: '2.1.358',
            command_runner=lambda _a, _s, _t: (1, False),
            npm_fallback=lambda _p, _b: None,
        )
        with patch.object(agent_updates, 'claude_update_failure_hint', return_value=note):
            manager.snapshot()
            self.wait_until(lambda: manager.snapshot(auto_refresh=False)['providers']['claude']['checkedAt'] is not None)
            manager.request({'action': 'upgrade', 'provider': 'claude', 'confirmed': True})
            self.wait_until(lambda: manager.snapshot(auto_refresh=False)['providers']['claude']['upgrade']['state'] == 'failed')
            self.assertIn('权限', manager.snapshot(auto_refresh=False)['providers']['claude']['upgrade']['note'])

    def test_codex_standalone_layout_and_archive_install(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / '.local' / 'share' / 'workanywhere-codex'
        target = root / '0.177.4' / 'x86_64-unknown-linux-musl'
        (target / 'bin').mkdir(parents=True)
        (target / 'bin' / 'codex').write_bytes(b'old')
        (target / 'codex-package.json').write_text('{}', encoding='utf-8')
        link = Path(tmp.name) / 'bin' / 'codex'
        link.parent.mkdir()
        link.symlink_to(target / 'bin' / 'codex')
        layout = agent_updates.codex_standalone_layout(link)
        self.assertEqual(layout['root'], root)
        self.assertEqual(layout['target'], 'x86_64-unknown-linux-musl')
        self.assertIsNone(agent_updates.codex_standalone_layout('/usr/bin/codex'))
        package = agent_updates.codex_standalone_package('x86_64-unknown-linux-musl', '0.180.0')
        self.assertEqual(package['package_version'], '0.180.0-linux-x64')
        self.assertTrue(package['metadata_url'].endswith('/@openai/codex/0.180.0-linux-x64'))

        archive = Path(tmp.name) / 'codex.tgz'
        script = b'#!/bin/sh\necho codex-cli 0.180.0\n'
        with tarfile.open(archive, 'w:gz') as tar:
            info = tarfile.TarInfo('package/vendor/x86_64-unknown-linux-musl/bin/codex')
            info.size = len(script)
            info.mode = 0o755
            tar.addfile(info, io.BytesIO(script))
            metadata = b'{"version":"0.180.0","target":"x86_64-unknown-linux-musl"}'
            info = tarfile.TarInfo('package/vendor/x86_64-unknown-linux-musl/codex-package.json')
            info.size = len(metadata)
            tar.addfile(info, io.BytesIO(metadata))
        installed = Path(agent_updates.install_codex_archive(archive, layout, '0.180.0'))
        self.assertEqual(installed, root / '0.180.0' / 'x86_64-unknown-linux-musl' / 'bin' / 'codex')
        self.assertEqual(link.resolve(), installed)
        self.assertEqual(installed.read_bytes(), script)
        self.assertTrue(os.access(installed, os.X_OK))
        with self.assertRaises(ValueError):
            agent_updates.install_codex_archive(archive, layout, 'not-a-version')

    def make_codex_layout(self, tmp, version='0.177.4', target='x86_64-unknown-linux-musl'):
        root = Path(tmp) / '.local' / 'share' / 'workanywhere-codex'
        current = root / version / target
        (current / 'bin').mkdir(parents=True)
        (current / 'bin' / 'codex').write_bytes(b'old')
        (current / 'codex-package.json').write_text('{}', encoding='utf-8')
        link = Path(tmp) / 'bin' / 'codex'
        link.parent.mkdir(exist_ok=True)
        if link.is_symlink() or link.exists():
            link.unlink()
        link.symlink_to(current / 'bin' / 'codex')
        return agent_updates.codex_standalone_layout(link), link

    def test_codex_archive_rejects_unsafe_paths_and_expansion(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        layout, link = self.make_codex_layout(tmp.name)
        script = b'#!/bin/sh\necho codex-cli 0.180.0\n'

        def archive_with(name):
            archive = Path(tmp.name) / ('codex-' + str(abs(hash(name))) + '.tgz')
            with tarfile.open(archive, 'w:gz') as tar:
                info = tarfile.TarInfo(name)
                info.size = len(script)
                info.mode = 0o755
                tar.addfile(info, io.BytesIO(script))
            return archive

        traversal = archive_with('package/vendor/x86_64-unknown-linux-musl/../../escape')
        with self.assertRaises(ValueError):
            agent_updates.install_codex_archive(traversal, layout, '0.180.0')
        backslash = archive_with('package/vendor/x86_64-unknown-linux-musl/..\\..\\escape')
        with self.assertRaises(ValueError):
            agent_updates.install_codex_archive(backslash, layout, '0.180.0')
        self.assertEqual(link.resolve(), Path(tmp.name) / '.local' / 'share' / 'workanywhere-codex'
                         / '0.177.4' / 'x86_64-unknown-linux-musl' / 'bin' / 'codex')

        normal = archive_with('package/vendor/x86_64-unknown-linux-musl/bin/codex')
        with patch.object(agent_updates, 'MAX_CODEX_EXPANDED_BYTES', len(script) - 1):
            with self.assertRaises(ValueError):
                agent_updates.install_codex_archive(normal, layout, '0.180.0')

    def test_codex_upgrade_requires_integrity_and_https_tarball(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        layout, link = self.make_codex_layout(tmp.name)
        script = b'#!/bin/sh\necho codex-cli 0.180.0\n'
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode='w:gz') as tar:
            info = tarfile.TarInfo('package/vendor/x86_64-unknown-linux-musl/bin/codex')
            info.size = len(script)
            info.mode = 0o755
            tar.addfile(info, io.BytesIO(script))
            metadata = b'{"version":"0.180.0","target":"x86_64-unknown-linux-musl"}'
            info = tarfile.TarInfo('package/vendor/x86_64-unknown-linux-musl/codex-package.json')
            info.size = len(metadata)
            tar.addfile(info, io.BytesIO(metadata))
        archive_bytes = buffer.getvalue()
        tarball_url = 'https://registry.npmjs.org/@openai/codex/-/codex-0.180.0-linux-x64.tgz'

        class FakeResponse:
            def __init__(self, data):
                self.stream = io.BytesIO(data)

            def read(self, size=-1):
                return self.stream.read(size)

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        def upgrade(dist):
            metadata = json.dumps({'dist': dist}).encode('utf-8')

            def fake_open(request, timeout=None):
                if request.full_url == tarball_url:
                    return FakeResponse(archive_bytes)
                return FakeResponse(metadata)

            with patch.object(agent_updates, '_https_open', fake_open):
                return agent_updates.standalone_codex_upgrade('codex', link, '0.180.0', timeout=5)

        with self.assertRaisesRegex(ValueError, 'Missing package integrity'):
            upgrade({'tarball': tarball_url})
        with self.assertRaisesRegex(ValueError, 'Unsafe package tarball URL'):
            upgrade({'tarball': 'http://registry.npmjs.org/@openai/codex/-/codex-0.180.0-linux-x64.tgz',
                     'shasum': hashlib.sha1(archive_bytes).hexdigest()})
        with self.assertRaisesRegex(ValueError, 'Unsafe package tarball URL'):
            upgrade({'tarball': 'https://evil.example/codex.tgz',
                     'shasum': hashlib.sha1(archive_bytes).hexdigest()})
        with self.assertRaisesRegex(ValueError, 'Archive digest mismatch'):
            upgrade({'tarball': tarball_url,
                     'integrity': 'sha256-' + base64.b64encode(hashlib.sha256(b'wrong').digest()).decode()})
        with self.assertRaisesRegex(ValueError, 'Unsupported package integrity'):
            upgrade({'tarball': tarball_url, 'integrity': 'md5-abc'})

        self.assertTrue(upgrade({
            'tarball': tarball_url,
            'integrity': 'sha1-' + base64.b64encode(hashlib.sha1(b'wrong').digest()).decode() + ' '
                         + 'sha256-' + base64.b64encode(hashlib.sha256(archive_bytes).digest()).decode(),
        }))
        self.assertEqual(link.resolve().read_bytes(), script)
        self.assertIn('0.180.0', str(link.resolve()))

    def test_standalone_codex_fallback_and_failure_note(self):
        installed = {'codex': '0.177.4'}
        calls = []

        def standalone(_provider, binary, version, _stop, _timeout):
            calls.append((binary, version))
            installed['codex'] = version
            return True

        manager = AgentUpdateManager(
            {'codex': lambda: '/fake/bin/codex'},
            version_reader=lambda p, _b: installed[p],
            latest_fetcher=lambda _p: '0.180.0',
            command_runner=lambda _a, _s, _t: (1, False),
            npm_fallback=lambda _p, _b: None,
            standalone_upgrade=standalone,
        )
        manager.snapshot()
        self.wait_until(lambda: manager.snapshot(auto_refresh=False)['providers']['codex']['checkedAt'] is not None)
        manager.request({'action': 'upgrade', 'provider': 'codex', 'confirmed': True})
        self.wait_until(lambda: manager.snapshot(auto_refresh=False)['providers']['codex']['upgrade']['state'] == 'succeeded')
        self.assertEqual(calls, [('/fake/bin/codex', '0.180.0')])
        self.assertEqual(manager.snapshot(auto_refresh=False)['providers']['codex']['currentVersion'], '0.180.0')

        failing = AgentUpdateManager(
            {'codex': lambda: '/fake/bin/codex'},
            version_reader=lambda _p, _b: '0.177.4',
            latest_fetcher=lambda _p: '0.180.0',
            command_runner=lambda _a, _s, _t: (1, False),
            npm_fallback=lambda _p, _b: None,
            standalone_upgrade=lambda *_a: False,
        )
        hint = '升级失败：独立包安装的 Codex 未能自动更新，请检查网络、磁盘空间或安装目录权限后重试'
        with patch.object(agent_updates, 'codex_standalone_failure_hint', return_value=hint):
            failing.snapshot()
            self.wait_until(lambda: failing.snapshot(auto_refresh=False)['providers']['codex']['checkedAt'] is not None)
            failing.request({'action': 'upgrade', 'provider': 'codex', 'confirmed': True})
            self.wait_until(lambda: failing.snapshot(auto_refresh=False)['providers']['codex']['upgrade']['state'] == 'failed')
            note = failing.snapshot(auto_refresh=False)['providers']['codex']['upgrade']['note']
            self.assertIn('独立包', note)
            self.assertNotIn('/fake/bin', note)

    def test_upgrade_request_checks_busy_outside_manager_lock(self):
        seen = []
        holder = {}

        def is_busy(_provider):
            locked = not holder['manager'].lock.acquire(blocking=False)
            if not locked:
                holder['manager'].lock.release()
            seen.append(locked)
            return True

        manager = AgentUpdateManager(
            {'claude': lambda: '/fake/bin/claude'},
            is_busy=is_busy,
            idle_poll_interval=0.01,
            version_reader=lambda *_a: '1.0.0',
            latest_fetcher=lambda _p: '1.0.0',
            npm_fallback=lambda *_a: None,
        )
        holder['manager'] = manager
        manager.snapshot()
        self.wait_until(lambda: manager.snapshot(auto_refresh=False)['providers']['claude']['checkedAt'] is not None)
        code, body = manager.request({'action': 'upgrade', 'provider': 'claude', 'confirmed': True})
        self.assertEqual(code, 200)
        self.assertTrue(seen)
        self.assertFalse(any(seen), 'is_busy must not run while AgentUpdateManager.lock is held')
        manager.request({'action': 'cancel', 'provider': 'claude', 'id': body['providers']['claude']['upgrade']['id']})
        self.wait_until(lambda: manager.snapshot(auto_refresh=False)['providers']['claude']['upgrade']['state'] == 'cancelled')

    def test_npm_fallback_and_sanitized_failure(self):
        installed = {'codex': '0.177.3'}
        seen = []

        def run_cmd(args, _stop, _timeout):
            seen.append(args)
            if args[0] == 'npm':
                installed['codex'] = '0.180.0'
                return 0, False
            return 1, False

        manager = AgentUpdateManager(
            {'codex': lambda: '/fake/bin/codex'},
            version_reader=lambda p, _b: installed[p],
            latest_fetcher=lambda _p: '0.180.0',
            command_runner=run_cmd,
            npm_fallback=lambda _p, _b: ['npm', 'install', '-g', '@openai/codex@latest'],
        )
        manager.snapshot()
        self.wait_until(lambda: manager.snapshot(auto_refresh=False)['providers']['codex']['checkedAt'] is not None)
        manager.request({'action': 'upgrade', 'provider': 'codex', 'confirmed': True})
        self.wait_until(lambda: manager.snapshot(auto_refresh=False)['providers']['codex']['upgrade']['state'] == 'succeeded')
        self.assertEqual(seen, [['/fake/bin/codex', 'update'], ['npm', 'install', '-g', '@openai/codex@latest']])

        # Failure must never leak exception text or secrets.
        failing = AgentUpdateManager(
            {'gemini': lambda: '/fake/bin/agy'},
            version_reader=lambda _p, _b: '1.6.1',
            latest_fetcher=lambda _p: '1.6.4',
            command_runner=lambda _a, _s, _t: (_ for _ in ()).throw(RuntimeError('SECRET_TOKEN_XYZ')),
            npm_fallback=lambda _p, _b: None,
        )
        failing.request({'action': 'upgrade', 'provider': 'gemini', 'confirmed': True})
        self.wait_until(lambda: failing.snapshot(auto_refresh=False)['providers']['gemini']['upgrade']['state'] == 'failed')
        note = failing.snapshot(auto_refresh=False)['providers']['gemini']['upgrade']['note']
        self.assertNotIn('SECRET_TOKEN_XYZ', note)


class RouteAndPackagingTests(unittest.TestCase):
    def test_personal_and_connect_allow_agent_updates_routes(self):
        self.assertTrue(workspace_routes.allowed_route('GET', '/agent-updates'))
        self.assertTrue(workspace_routes.allowed_route('POST', '/agent-updates'))
        self.assertFalse(workspace_routes.allowed_route('DELETE', '/agent-updates'))
        self.assertTrue(wire.allowed('GET', '/api/codex/agent-updates?refresh=1'))
        self.assertTrue(wire.allowed('POST', '/api/codex/agent-updates?machine=local'))

    def test_installer_bundles_agent_updates_and_mobile_html(self):
        modules = dict(build_installer.bridge_modules())
        self.assertIn('agent_updates.py', modules)
        html = build_installer.mobile().decode('utf-8')
        self.assertIn('agentUpdatesDialog', html)
        self.assertIn('agentUpdateNotice', html)
        self.assertIn('agentManualFallback', html)
        for bridge_name in ('desktop_bridge.py', 'gemini_standalone_bridge.py', 'claude_bridge.py'):
            src = (ROOT / 'services/bridge' / bridge_name).read_text(encoding='utf-8')
            self.assertIn('AgentUpdateManager', src, bridge_name)
            self.assertIn('/agent-updates', src, bridge_name)


class ApiRoutingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        token_file = root / 'token'
        token_file.write_text('tok-1\n')
        self.seen = []

        seen = self.seen

        class FakeBridgeHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def handle_any(self):
                body = None
                if self.command == 'POST':
                    body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))) or b'null')
                seen.append((self.command, self.path, body))
                if self.path.startswith('/usage'):
                    payload = {
                        'usageByProvider': {},
                        'agentUpdates': {
                            'supported': True, 'canUpgrade': True, 'updateAvailable': True,
                            'availableProviders': ['claude'], 'providers': {'claude': {'updateAvailable': True}},
                        },
                    }
                else:
                    payload = {'supported': True, 'canUpgrade': True, 'providers': {}, 'echo': body}
                raw = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            do_GET = handle_any
            do_POST = handle_any

        self.bridge = ThreadingHTTPServer(('127.0.0.1', 0), FakeBridgeHandler)
        threading.Thread(target=self.bridge.serve_forever, daemon=True).start()
        self.addCleanup(self.bridge.server_close)
        self.addCleanup(self.bridge.shutdown)

        workspaces = root / 'workspaces.json'
        self.machine_217 = {
            'id': '217', 'label': 'Dev',
            'bridge_port': self.bridge.server_address[1],
            'bridge_token_file': str(token_file),
        }
        workspaces.write_text(json.dumps({
            'owner': {'machines': [self.machine_217]},
            'guest': {'machines': []},
        }))
        with patch.dict(os.environ, VOICEIDE_WORKSPACES=str(workspaces), VOICEIDE_PREFERENCES=str(root / 'prefs')):
            spec = importlib.util.spec_from_file_location('api_agent_updates_test', ROOT / 'services/api/app.py')
            self.app = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.app)
        self.api = self.app.ApiHTTPServer(('127.0.0.1', 0), self.app.Handler)
        threading.Thread(target=self.api.serve_forever, daemon=True).start()
        self.addCleanup(self.api.server_close)
        self.addCleanup(self.api.shutdown)

    def call(self, path, *, user='owner', method='GET', body=None, origin=None):
        url = f'http://127.0.0.1:{self.api.server_address[1]}{path}'
        headers = {'X-WorkAnywhere-User': user}
        data = None
        if origin is not None:
            headers['Origin'] = origin
        if body is not None:
            headers['Content-Type'] = 'application/json'
            data = json.dumps(body).encode()
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as res:
                return res.status, json.loads(res.read().decode())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode())

    def test_owner_and_guest_permissions_and_csrf(self):
        origin = self.app.ALLOWED_ORIGIN
        code, data = self.call('/api/codex/agent-updates?machine=217&refresh=1')
        self.assertEqual(code, 200)
        self.assertTrue(data['supported'])
        self.assertEqual(self.seen[-1], ('GET', '/agent-updates?refresh=1', None))
        # The page asks a machine for fresh quota when it is opened or refreshed; other reads stay cheap.
        code, data = self.call('/api/codex/usage?machine=217&refresh=1')
        self.assertEqual(code, 200)
        self.assertEqual(self.seen[-1], ('GET', '/usage?refresh=1', None))
        self.call('/api/codex/usage?machine=217')
        self.assertEqual(self.seen[-1], ('GET', '/usage', None))

        # Missing/bad Origin rejected on POST.
        self.assertEqual(self.call('/api/codex/agent-updates?machine=217', method='POST',
                                   body={'action': 'upgrade', 'provider': 'claude', 'confirmed': True})[0], 403)
        # Missing machine rejected on POST.
        self.assertEqual(self.call('/api/codex/agent-updates', method='POST', origin=origin,
                                   body={'action': 'upgrade', 'provider': 'claude', 'confirmed': True})[0], 400)
        # Unexpected key rejected on POST.
        self.assertEqual(self.call('/api/codex/agent-updates?machine=217', method='POST', origin=origin,
                                   body={'action': 'upgrade', 'provider': 'claude', 'confirmed': True, 'cmd': 'bad'})[0], 400)
        # Valid owner POST forwarded cleanly.
        code, data = self.call('/api/codex/agent-updates?machine=217', method='POST', origin=origin,
                               body={'action': 'upgrade', 'provider': 'claude', 'confirmed': True})
        self.assertEqual(code, 200)
        self.assertEqual(self.seen[-1], ('POST', '/agent-updates',
                                         {'action': 'upgrade', 'provider': 'claude', 'confirmed': True}))

        # Shared machine guest cannot view upgrade capability or trigger upgrades.
        shared_machine = {
            'id': 'team-remote', 'label': 'Shared',
            'base': f'http://127.0.0.1:{self.bridge.server_address[1]}',
            'token_file': Path(self.machine_217['bridge_token_file']),
            'shared_share': {'id': 'remote', 'owner': 'owner', 'providers': ['codex']},
        }
        with patch.object(self.app.Handler, 'shared_machines', return_value=[shared_machine]):
            code, _ = self.call('/api/codex/usage?machine=team-remote', user='guest')
            self.assertEqual(code, 403)
            code, guest_get = self.call('/api/codex/agent-updates?machine=team-remote', user='guest')
            self.assertEqual(code, 200)
            self.assertFalse(guest_get['canUpgrade'])
            code, _ = self.call('/api/codex/agent-updates?machine=team-remote', user='guest', method='POST',
                                origin=origin, body={'action': 'upgrade', 'provider': 'codex', 'confirmed': True})
            self.assertEqual(code, 403)


if __name__ == '__main__':
    unittest.main()
