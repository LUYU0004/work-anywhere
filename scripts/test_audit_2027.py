"""Regression tests for the 2027-01 backend audit fixes."""
import base64
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for sub in ('services/bridge', 'services/api'):
    sys.path.insert(0, str(ROOT / sub))

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/l9sAAAAASUVORK5CYII=')


def load_bridge():
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    (root / 'token').write_text('test-token')
    config = {'project_root': str(root), 'project_name': 'mat_llm', 'device_name': '217',
              'state_file': str(root / 'state.json'), 'token_file': str(root / 'token'), 'claude': 'claude'}
    (root / 'config.json').write_text(json.dumps(config))
    with patch.dict(os.environ, WORKANYWHERE_CONFIG=str(root / 'config.json')):
        spec = importlib.util.spec_from_file_location('bridge_audit_test', ROOT / 'services/bridge/claude_bridge.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module, tmp


class BridgeCoreAudit(unittest.TestCase):
    def setUp(self):
        self.b, self.tmp = load_bridge()
        self.addCleanup(self.tmp.cleanup)

    def test_prune_jobs_keeps_forward_delivery_receipts(self):
        b = self.b
        for index in range(b.MAX_FINISHED_JOBS + 5):
            b.STATE['jobs'][f'{index:032x}'] = {'id': f'{index:032x}', 'status': 'completed', 'created_at': index,
                                                 'thread_id': 't'}
        receipt = {'id': 'f' * 32, 'status': 'completed', 'created_at': 0, 'thread_id': 't',
                   '_forward_delivery': {'intent': 'x'}}
        b.STATE['jobs'][receipt['id']] = receipt
        b.prune_jobs()
        self.assertIn(receipt['id'], b.STATE['jobs'])
        self.assertLessEqual(len(b.STATE['jobs']), b.MAX_FINISHED_JOBS + 1)

    def test_codex_project_registrations_cache_invalidates_when_db_changes(self):
        b = self.b
        codex_home = Path(self.tmp.name) / 'codex'
        codex_home.mkdir()
        project = Path(self.tmp.name) / 'proj'
        project.mkdir()
        db = codex_home / 'state_5.sqlite'
        def write(project_id, name):
            with sqlite3.connect(db) as conn:
                conn.executescript("""
                    CREATE TABLE IF NOT EXISTS projects (id TEXT, name TEXT, position INTEGER);
                    CREATE TABLE IF NOT EXISTS project_roots (project_id TEXT, path TEXT, position INTEGER);
                """)
                conn.execute('DELETE FROM project_roots')
                conn.execute('DELETE FROM projects')
                conn.execute('INSERT INTO projects VALUES (?,?,0)', (project_id, name))
                conn.execute('INSERT INTO project_roots VALUES (?,?,0)', (project_id, str(project)))
        resolved = str(project.resolve())
        with patch.dict(os.environ, CODEX_HOME=str(codex_home)):
            write('p1', 'first')
            self.assertEqual(b.codex_project_registrations({resolved})[Path(resolved)], ('p1', 'first'))
            write('p2', 'second')
            # mtime granularity on some filesystems: bump size so the stat key changes
            with sqlite3.connect(db) as conn:
                conn.execute('INSERT INTO projects VALUES (?,?,1)', ('p3', 'pad'))
            self.assertEqual(b.codex_project_registrations({resolved})[Path(resolved)], ('p2', 'second'))


class AttachmentAudit(unittest.TestCase):
    def test_store_recreates_schema_after_database_replaced(self):
        from attachment_store import AttachmentStore
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        store = AttachmentStore(Path(tmp.name) / 'assets')
        item = {'id': 'a' * 32, 'name': 'x.png', 'data': 'data:image/png;base64,' + base64.b64encode(PNG).decode()}
        store.prepare('', [item])
        store.database.unlink()
        for suffix in ('-wal', '-shm'):
            Path(str(store.database) + suffix).unlink(missing_ok=True)
        store.prepare('', [item])  # must not raise "no such table: assets"

    def test_too_many_file_attachments_rejected(self):
        from image_attachments import decode_attachments
        files = [{'name': f'f{i}.txt', 'data': 'data:text/plain;base64,' + base64.b64encode(b'x').decode()}
                 for i in range(21)]
        with self.assertRaises(ValueError):
            decode_attachments([], files)


class RelaysAudit(unittest.TestCase):
    def test_remove_terminates_process_even_if_save_fails(self):
        from relays import Relays
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        relays = Relays(Path(tmp.name) / 'relays.json', port=lambda: 10000)
        class Proc:
            def __init__(self): self.terminated = False
            def poll(self): return None
            def terminate(self): self.terminated = True
        proc = Proc()
        relays.items['d1'] = {'id': 'd1', 'label': 'x', 'user': 'u', 'host': 'h', 'port': 22,
                              'remote_port': 20000, 'local_port': 10000, 'token': 't', 'added_at': 0}
        relays.procs['d1'] = proc
        def fail(): raise OSError('disk full')
        relays.save = fail
        with self.assertRaises(OSError):
            relays.remove('d1')
        self.assertTrue(proc.terminated)


class ReleaseAudit(unittest.TestCase):
    def test_prepared_restore_reports_nothing_recovered(self):
        import test_release_updates as ru
        case = ru.Fixture()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.install.prepare(case.new, case.manifest)
        self.assertIsNone(case.install.restore())


class DesktopSendAudit(unittest.TestCase):
    def test_fork_action_is_an_explicit_error_not_a_keyerror(self):
        script = ROOT / 'services/bridge/desktop_send.py'
        result = subprocess.run([sys.executable, str(script)],
                                input=json.dumps({'action': 'fork', 'thread_id': 't', 'title': 'x'}).encode(),
                                capture_output=True, timeout=20)
        data = json.loads(result.stdout.decode('utf-8'))
        self.assertNotIn("'text'", data.get('error', ''))
        self.assertIn('不支持', data.get('error', ''))


class InboxAudit(unittest.TestCase):
    def test_known_users_cache_refreshes_when_file_changes(self):
        import inbox
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / 'workspaces.json'
        path.write_text(json.dumps({'alice': {'a': 1}}))
        with patch.object(inbox, 'WORKSPACES_FILE', path):
            self.assertEqual(list(inbox._known_users()), ['alice'])
            path.write_text(json.dumps({'alice': {'a': 1}, 'bob': {'b': 2}}))
            self.assertEqual(sorted(inbox._known_users()), ['alice', 'bob'])


if __name__ == '__main__':
    unittest.main()
