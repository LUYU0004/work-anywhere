"""Bounded, account-scoped model reads for the Windows mixed bridge."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
from threading import Lock
import time

import codex_native


def revision(path):
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


class WindowsCodexModels:
    def __init__(self, home, configured_binary, catalog_entry):
        self.home = home
        self.configured_binary = configured_binary
        self.catalog_entry = catalog_entry
        self.lock = Lock()
        self.snapshot = None

    def identity(self):
        auth = revision(self.home / 'auth.json')
        binary = Path(codex_native.resolve_binary(self.configured_binary)).resolve(strict=True)
        return binary, revision(binary), auth, tuple(
            revision(path) if path.exists() else None
            for path in (self.home / 'config.toml', self.home / 'models_cache.json')
        )

    def cli_catalog(self, binary, deadline):
        def visible(extra):
            timeout = min(6, deadline - time.monotonic())
            if timeout <= 0:
                raise TimeoutError('Codex model budget expired')
            result = subprocess.run([str(binary), 'debug', 'models', *extra], capture_output=True,
                                    encoding='utf-8', timeout=timeout, check=True,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            rows = json.loads(result.stdout)['models']
            return {row['slug']: row for row in rows if isinstance(row, dict)
                    and row.get('visibility') == 'list' and isinstance(row.get('slug'), str) and row['slug']}

        configured, bundled = visible([]), visible(['--bundled'])
        if not configured or not bundled or configured.keys() == bundled.keys():
            raise ValueError('Cannot distinguish the configured Codex catalog from bundled defaults')
        return [self.catalog_entry(row) for row in configured.values()]

    def native_catalog(self, binary, deadline):
        cursor = None
        seen = set()
        models = []
        while True:
            timeout = min(6, deadline - time.monotonic())
            if timeout <= 0:
                raise TimeoutError('Codex model budget expired')
            result = codex_native.rpc_call(str(binary), 'model/list', {'cursor': cursor} if cursor else {},
                                           timeout=timeout)
            models.extend(self.catalog_entry(row) for row in result['data'] if not row.get('hidden'))
            cursor = result.get('nextCursor')
            if cursor is None:
                return models
            if not isinstance(cursor, str) or not cursor or cursor in seen:
                raise ValueError('Invalid Codex model cursor')
            seen.add(cursor)

    def read(self):
        unavailable = {'models': [], 'codex_model_source': 'unavailable'}
        deadline = time.monotonic() + 12
        if not self.lock.acquire(timeout=12):
            return unavailable
        errors = (OSError, KeyError, AttributeError, ValueError, TypeError, subprocess.SubprocessError,
                  codex_native.CodexRpcError)
        try:
            key = self.identity()
            if self.snapshot and self.snapshot[0] == key and time.monotonic() - self.snapshot[1] < 60:
                return deepcopy(self.snapshot[2])
            try:
                models = self.cli_catalog(key[0], deadline)
                source = 'configured_cli'
            except errors:
                models = self.native_catalog(key[0], deadline)
                source = 'native'
            if not models or key != self.identity():
                return unavailable
            result = {'models': models, 'codex_model_source': source}
            self.snapshot = key, time.monotonic(), result
            return deepcopy(result)
        except errors:
            return unavailable
        finally:
            self.lock.release()
