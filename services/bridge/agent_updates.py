"""Automatic coding-agent version checks and user-confirmed background upgrades.

Never auto-upgrades a CLI without explicit user confirmation (`confirmed=True`).
Never returns raw CLI stdout/stderr, environment variables, or local paths.
"""
import base64
import binascii
import hashlib
import hmac
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import secrets
import shutil
import signal
import subprocess
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request


PROVIDERS = ('claude', 'codex', 'gemini')
NPM_PACKAGES = {
    'claude': '@anthropic-ai/claude-code',
    'codex': '@openai/codex',
}
AGY_MANIFEST_BASE = 'https://antigravity-cli-auto-updater-974169037036.us-central1.run.app/manifests'
CODEX_PACKAGE_BASE = 'https://registry.npmjs.org/@openai/codex'
CODEX_TARGETS = {
    'x86_64-unknown-linux-musl': 'linux-x64',
    'aarch64-unknown-linux-musl': 'linux-arm64',
    'x86_64-apple-darwin': 'darwin-x64',
    'aarch64-apple-darwin': 'darwin-arm64',
    'x86_64-pc-windows-msvc': 'win32-x64',
    'aarch64-pc-windows-msvc': 'win32-arm64',
}
MAX_CODEX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_CODEX_EXPANDED_BYTES = 1024 * 1024 * 1024
MAX_REMOTE_BYTES = 262144
_INTEGRITY_ALGORITHMS = {'sha512': hashlib.sha512, 'sha384': hashlib.sha384, 'sha256': hashlib.sha256}
_INTEGRITY_STRENGTH = {'sha256': 1, 'sha384': 2, 'sha512': 3}
VERSION_RE = re.compile(r'\bv?(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)\b')
ACTIVE_UPGRADE_STATES = ('waiting_idle', 'upgrading')


def parse_version(value):
    """Extract a normalized semver string (e.g. '2.1.301') from CLI output or JSON."""
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 256:
        return None
    match = VERSION_RE.search(cleaned)
    if not match:
        return None
    version = match.group(1)
    return version if len(version) <= 64 and version.isascii() else None


def version_key(version):
    """Comparable sort key for normalized semver strings. Final releases sort after prereleases."""
    parsed = parse_version(version)
    if not parsed:
        return None
    core, _, pre = parsed.partition('-')
    parts = tuple(int(part) for part in core.split('.'))
    if not pre:
        return (parts, 1, ())
    pre_parts = tuple((0, int(tok)) if tok.isdigit() else (1, tok) for tok in pre.split('.'))
    return (parts, 0, pre_parts)


def is_newer(latest, current):
    """True when both versions parse and `latest` is strictly newer than `current`."""
    latest_key = version_key(latest)
    current_key = version_key(current)
    return bool(latest_key and current_key and latest_key > current_key)


def agy_platform():
    system = platform.system().lower()
    os_name = {'linux': 'linux', 'darwin': 'darwin', 'windows': 'windows'}.get(system)
    if not os_name:
        return None
    machine = platform.machine().lower()
    if machine in ('x86_64', 'amd64'):
        arch = 'amd64'
    elif machine in ('arm64', 'aarch64'):
        arch = 'arm64'
    else:
        return None
    return f'{os_name}_{arch}'


def latest_url(provider):
    if provider in NPM_PACKAGES:
        return f'https://registry.npmjs.org/{NPM_PACKAGES[provider]}/latest'
    if provider == 'gemini':
        plat = agy_platform()
        return f'{AGY_MANIFEST_BASE}/{plat}.json' if plat else None
    return None


def read_installed_version(provider, binary, timeout=8):
    args = [str(binary), '--log-file', os.devnull, '--version'] if provider == 'gemini' else [str(binary), '--version']
    run = subprocess.run(
        args,
        cwd=os.path.expanduser('~'),
        env={**os.environ, 'NO_COLOR': '1'},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        timeout=timeout,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    if run.returncode != 0:
        return None
    return parse_version(run.stdout) or parse_version(run.stderr)


def fetch_latest_version(provider, timeout=8):
    url = latest_url(provider)
    if not url:
        return None
    req = urllib.request.Request(url, headers={'User-Agent': 'workanywhere', 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        raw = response.read(MAX_REMOTE_BYTES + 1)
    if len(raw) > MAX_REMOTE_BYTES:
        raise ValueError('Version metadata too large')
    payload = json.loads(raw.decode('utf-8'))
    if not isinstance(payload, dict):
        return None
    return parse_version(payload.get('version'))


def npm_global_prefix(binary):
    """Return the npm prefix that contains an installed package, e.g. ~/.npm-global for its lib/node_modules."""
    if not binary:
        return None
    try:
        resolved = Path(str(binary)).resolve().as_posix()
    except OSError:
        return None
    for marker in ('/lib/node_modules/', '/node_modules/'):
        index = resolved.find(marker)
        if index > 0:
            return resolved[:index]
    return None


def npm_fallback_command(provider, binary):
    """If Claude/Codex is installed via npm, return the matching global npm update command.

    Use the prefix that actually holds the binary instead of npm's configured default
    (which may be a root-owned /usr when the CLI was installed with an explicit prefix).
    """
    package = NPM_PACKAGES.get(provider)
    if not package or not binary:
        return None
    try:
        resolved = Path(str(binary)).resolve().as_posix()
    except OSError:
        return None
    if f'node_modules/{package}' not in resolved:
        return None
    prefix = npm_global_prefix(binary)
    npm_bin = shutil.which('npm')
    if not npm_bin and prefix:
        candidate = Path(prefix) / 'bin' / 'npm'
        npm_bin = str(candidate) if candidate.is_file() else None
    if not npm_bin:
        return None
    command = [npm_bin, 'install', '-g']
    if prefix:
        command += ['--prefix', prefix]
    command.append(f'{package}@latest')
    return command


def codex_standalone_layout(binary):
    """Recognise the unpacked CLI at <root>/workanywhere-codex/<version>/<target>/bin/codex."""
    if not binary:
        return None
    try:
        resolved = Path(str(binary)).resolve()
    except OSError:
        return None
    target_dir = resolved.parent.parent
    version_dir = target_dir.parent
    root = version_dir.parent
    if resolved.name not in ('codex', 'codex.exe') or resolved.parent.name != 'bin':
        return None
    if target_dir.name not in CODEX_TARGETS or root.name != 'workanywhere-codex':
        return None
    if not (target_dir / 'codex-package.json').is_file():
        return None
    return {'binary': Path(str(binary)), 'resolved': resolved, 'root': root,
            'version': version_dir.name, 'target': target_dir.name, 'target_dir': target_dir}


def codex_standalone_package(target, version):
    version = parse_version(version)
    platform_tag = CODEX_TARGETS.get(target)
    if not version or not platform_tag:
        return None
    package_version = f'{version}-{platform_tag}'
    return {'version': version, 'package_version': package_version,
            'metadata_url': f'{CODEX_PACKAGE_BASE}/{package_version}',
            'tarball_url': f'{CODEX_PACKAGE_BASE}/-/codex-{package_version}.tgz'}


def _npm_integrity(value):
    """Parse npm SRI integrity metadata and return the strongest (algorithm, digest)."""
    if not isinstance(value, str):
        return None
    best = None
    for token in value.split():
        token = token.split('?', 1)[0]
        algorithm, separator, encoded = token.partition('-')
        algorithm = algorithm.lower()
        hasher = _INTEGRITY_ALGORITHMS.get(algorithm)
        if not separator or hasher is None or not encoded:
            continue
        try:
            digest = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            continue
        if len(digest) != hasher().digest_size:
            continue
        if best is None or _INTEGRITY_STRENGTH[algorithm] > _INTEGRITY_STRENGTH[best[0]]:
            best = (algorithm, digest)
    return best


class _HttpsRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlsplit(newurl)
        if parsed.scheme != 'https' or not parsed.hostname:
            raise ValueError('Refusing insecure redirect')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _https_open(request, timeout):
    opener = urllib.request.build_opener(_HttpsRedirectHandler)
    return opener.open(request, timeout=timeout)


def _validate_registry_url(url, metadata_url):
    parsed = urllib.parse.urlsplit(url)
    expected = urllib.parse.urlsplit(metadata_url)
    if (parsed.scheme != 'https' or parsed.hostname != expected.hostname
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443)):
        raise ValueError('Unsafe package tarball URL')


def install_codex_archive(archive, layout, version):
    """Extract a platform tarball's vendor directory into the standalone layout and repoint ~/.local/bin/codex."""
    version = parse_version(version)
    if not version:
        raise ValueError('invalid version')
    root, target, link = layout['root'], layout['target'], layout['binary']
    prefix = f'package/vendor/{target}/'
    staging = Path(tempfile.mkdtemp(prefix='.codex-install-', dir=str(root)))
    try:
        dest = staging / 'target'
        dest.mkdir(mode=0o700)
        dest_resolved = dest.resolve()
        expanded = 0
        with tarfile.open(archive, 'r:gz') as tar:
            for member in tar.getmembers():
                if not member.name.startswith(prefix):
                    continue
                relative = member.name[len(prefix):]
                if (not relative or '\x00' in relative or '\\' in relative
                        or relative.startswith('/') or re.match(r'^[A-Za-z]:', relative)):
                    raise ValueError('unsafe archive path')
                parts = PurePosixPath(relative).parts
                if '..' in parts or not parts:
                    raise ValueError('unsafe archive path')
                output = dest.joinpath(*parts)
                if member.isdir():
                    output.mkdir(parents=True, exist_ok=True, mode=0o700)
                    continue
                if not member.isfile():
                    raise ValueError('unsupported archive entry')
                if member.size < 0:
                    raise ValueError('unsafe archive entry')
                expanded += member.size
                if expanded > MAX_CODEX_EXPANDED_BYTES:
                    raise ValueError('Archive expands too large')
                output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                resolved = output.resolve()
                if resolved != dest_resolved and dest_resolved not in resolved.parents:
                    raise ValueError('unsafe archive path')
                source = tar.extractfile(member)
                with open(output, 'wb') as stream:
                    shutil.copyfileobj(source, stream)
                os.chmod(output, 0o700 if member.mode & 0o111 else 0o600)
        binary_name = 'codex.exe' if target.endswith('windows-msvc') else 'codex'
        installed_binary = dest / 'bin' / binary_name
        if not installed_binary.is_file():
            raise ValueError('missing codex binary')
        for directory in [dest, *[path for path in dest.rglob('*') if path.is_dir()]]:
            os.chmod(directory, 0o700)
        version_root = root / version
        version_root.mkdir(mode=0o700, exist_ok=True)
        final = version_root / target
        if final.exists():
            shutil.rmtree(final)
        os.replace(dest, final)
        if not link.is_symlink():
            raise RuntimeError('Codex launcher is not a symlink')
        temporary = link.with_name(link.name + '.update-' + secrets.token_hex(4))
        os.symlink(str(final / 'bin' / binary_name), temporary)
        try:
            os.replace(temporary, link)
        finally:
            if temporary.is_symlink() or temporary.exists():
                temporary.unlink(missing_ok=True)
        return final / 'bin' / binary_name
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def standalone_codex_upgrade(provider, binary, version, stop_event=None, timeout=300):
    """Download and install the matching Codex platform package for an unpacked install."""
    if provider != 'codex':
        return False
    layout = codex_standalone_layout(binary)
    package = codex_standalone_package(layout['target'], version) if layout else None
    if not package:
        return False
    deadline = time.monotonic() + timeout

    def remaining(minimum=1):
        return max(minimum, deadline - time.monotonic())

    request = urllib.request.Request(package['metadata_url'], headers={'User-Agent': 'workanywhere', 'Accept': 'application/json'})
    with _https_open(request, timeout=min(15, remaining())) as response:
        raw = response.read(MAX_REMOTE_BYTES + 1)
    if len(raw) > MAX_REMOTE_BYTES:
        raise ValueError('Version metadata too large')
    metadata = json.loads(raw.decode('utf-8'))
    dist = metadata.get('dist') if isinstance(metadata, dict) else None
    if not isinstance(dist, dict):
        raise ValueError('Missing package metadata')
    tarball = dist.get('tarball') if isinstance(dist.get('tarball'), str) else package['tarball_url']
    _validate_registry_url(tarball, package['metadata_url'])
    integrity = dist.get('integrity') if isinstance(dist.get('integrity'), str) else ''
    parsed_integrity = _npm_integrity(integrity) if integrity else None
    if integrity and parsed_integrity is None:
        raise ValueError('Unsupported package integrity')
    if parsed_integrity is not None:
        algorithm, expected = parsed_integrity
    else:
        shasum = dist.get('shasum')
        if not isinstance(shasum, str) or not re.fullmatch(r'[0-9a-fA-F]{40}', shasum):
            raise ValueError('Missing package integrity')
        algorithm, expected = 'sha1', bytes.fromhex(shasum)
    staging = Path(tempfile.mkdtemp(prefix='.codex-download-', dir=str(layout['root'])))
    try:
        archive = staging / 'codex.tgz'
        hasher = hashlib.new(algorithm)
        download = urllib.request.Request(tarball, headers={'User-Agent': 'workanywhere'})
        total = 0
        with _https_open(download, timeout=min(30, remaining())) as response, open(archive, 'wb') as out:
            while True:
                if stop_event is not None and stop_event.is_set():
                    raise TimeoutError('Upgrade cancelled')
                if time.monotonic() >= deadline:
                    raise TimeoutError('Upgrade timed out')
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_CODEX_ARCHIVE_BYTES:
                    raise ValueError('Archive too large')
                hasher.update(chunk)
                out.write(chunk)
        if not hmac.compare_digest(hasher.digest(), expected):
            raise ValueError('Archive digest mismatch')
        install_codex_archive(archive, layout, package['version'])
        return True
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def codex_standalone_failure_hint(binary):
    if codex_standalone_layout(binary):
        return '升级失败：独立包安装的 Codex 未能自动更新，请检查网络、磁盘空间或安装目录权限后重试'
    return None


def claude_update_failure_hint(home=None):
    """Translate Claude's own last update status into a short user-facing reason without local paths."""
    path = (Path(home) / '.claude/.last-update-result.json') if home else (Path.home() / '.claude/.last-update-result.json')
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get('outcome') != 'failed':
        return None
    if data.get('status') == 'no_permissions':
        return '升级失败：没有写入安装目录的权限，请检查 npm 全局目录的 prefix 配置后重试'
    return None


def manual_upgrade_command(provider, binary=None):
    """Return a sanitized, copyable manual upgrade command without exposing local paths."""
    package = NPM_PACKAGES.get(provider)
    if package and binary:
        try:
            resolved = Path(str(binary)).resolve().as_posix()
            if f'node_modules/{package}' in resolved:
                return f'npm install -g {package}@latest'
        except OSError:
            pass
    if provider == 'claude':
        return 'claude update'
    if provider == 'codex':
        return 'codex update'
    if provider == 'gemini':
        return 'agy update'
    return None


def primary_upgrade_command(provider, binary):
    if provider == 'gemini':
        return [str(binary), '--log-file', os.devnull, 'update']
    return [str(binary), 'update']


def run_cancellable_command(args, stop_event, timeout):
    """Run a background upgrade command cleanly with timeout and cancellation support."""
    kwargs = {
        'cwd': os.path.expanduser('~'),
        'env': {**os.environ, 'NO_COLOR': '1', 'CI': '1'},
        'stdin': subprocess.DEVNULL,
        'stdout': subprocess.DEVNULL,
        'stderr': subprocess.DEVNULL,
    }
    if os.name == 'posix':
        kwargs['start_new_session'] = True
    else:
        kwargs['creationflags'] = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    process = subprocess.Popen(args, **kwargs)
    deadline = time.monotonic() + timeout
    try:
        while True:
            code = process.poll()
            if code is not None:
                return code, False
            if stop_event.is_set():
                return None, True
            if time.monotonic() >= deadline:
                raise TimeoutError('Upgrade timed out')
            stop_event.wait(0.25)
    finally:
        if process.poll() is None:
            if os.name == 'posix':
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                process.kill()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass


class AgentUpdateManager:
    """Tracks installed/latest coding-agent versions and runs confirmed background upgrades."""

    def __init__(
        self,
        binaries,
        *,
        is_busy=None,
        on_upgraded=None,
        check_interval=21600,
        manual_cooldown=15,
        upgrade_timeout=300,
        idle_wait_timeout=1800,
        idle_poll_interval=1.0,
        version_reader=None,
        latest_fetcher=None,
        command_runner=None,
        npm_fallback=None,
        standalone_upgrade=None,
    ):
        self.binaries = dict(binaries)
        self.is_busy = is_busy or (lambda _provider: False)
        self.on_upgraded = on_upgraded or (lambda _provider: None)
        self.check_interval = check_interval
        self.manual_cooldown = manual_cooldown
        self.upgrade_timeout = upgrade_timeout
        self.idle_wait_timeout = idle_wait_timeout
        self.idle_poll_interval = idle_poll_interval
        self.version_reader = version_reader or read_installed_version
        self.latest_fetcher = latest_fetcher or fetch_latest_version
        self.command_runner = command_runner or run_cancellable_command
        self.npm_fallback = npm_fallback or npm_fallback_command
        self.standalone_upgrade = standalone_upgrade or standalone_codex_upgrade
        self.lock = threading.Lock()
        self.states = {}
        self.checking = set()
        self.next_check = {}
        self.last_manual_check = {}
        self.active_upgrades = {}

    def _entry(self, provider):
        return self.states.setdefault(provider, {
            'provider': provider,
            'currentVersion': None,
            'latestVersion': None,
            'updateAvailable': False,
            'checkedAt': None,
            'checkError': None,
            'upgrade': {'state': 'idle'},
        })

    def _manual_command(self, provider):
        binary = None
        getter = self.binaries.get(provider)
        if getter:
            try:
                binary = getter()
            except Exception:
                binary = None
        return manual_upgrade_command(provider, binary)

    def _public_entry(self, provider):
        entry = self._entry(provider)
        result = {
            'provider': provider,
            'currentVersion': entry['currentVersion'],
            'latestVersion': entry['latestVersion'],
            'updateAvailable': bool(entry['updateAvailable']),
            'canManualUpgrade': provider in self.binaries,
            'manualCommand': self._manual_command(provider),
            'checking': provider in self.checking,
            'checkedAt': entry['checkedAt'],
            'upgrade': dict(entry['upgrade']),
        }
        if entry['checkError']:
            result['checkError'] = entry['checkError']
        return result

    def _check_provider(self, provider):
        current = None
        latest = None
        error = None
        try:
            binary = self.binaries[provider]()
            if binary:
                current = parse_version(self.version_reader(provider, binary) or '')
        except Exception:
            current = None
        if os.environ.get('WORKANYWHERE_DISABLE_AGENT_UPDATE_CHECK') != '1':
            try:
                latest = parse_version(self.latest_fetcher(provider) or '')
                if not latest:
                    error = '暂时无法获取最新版本'
            except Exception:
                error = '暂时无法获取最新版本'
        checked_at = time.time()
        with self.lock:
            entry = self._entry(provider)
            if current:
                entry['currentVersion'] = current
            if latest:
                entry['latestVersion'] = latest
            entry['updateAvailable'] = is_newer(entry['latestVersion'], entry['currentVersion'])
            entry['checkedAt'] = checked_at
            entry['checkError'] = None if latest else error
            self.next_check[provider] = time.monotonic() + (self.check_interval if latest else min(900, self.check_interval))
            self.checking.discard(provider)

    def refresh(self, force=False, providers=None):
        """Schedule non-blocking version checks for enabled providers."""
        if not self.binaries:
            return
        targets = [p for p in (providers or self.binaries.keys()) if p in self.binaries]
        now = time.monotonic()
        to_start = []
        with self.lock:
            for provider in targets:
                if provider in self.checking:
                    continue
                if force:
                    if now - self.last_manual_check.get(provider, -1e9) < self.manual_cooldown and self._entry(provider)['checkedAt']:
                        continue
                    self.last_manual_check[provider] = now
                elif now < self.next_check.get(provider, 0):
                    continue
                self.checking.add(provider)
                to_start.append(provider)
        for provider in to_start:
            threading.Thread(target=self._check_provider, args=(provider,), daemon=True,
                             name=f'agent-version-{provider}').start()

    def snapshot(self, auto_refresh=True):
        if auto_refresh:
            self.refresh(force=False)
        with self.lock:
            providers = {
                provider: self._public_entry(provider)
                for provider in PROVIDERS
                if provider in self.binaries
            }
            available = [p for p, info in providers.items() if info['updateAvailable']]
            return {
                'supported': bool(self.binaries),
                'canUpgrade': bool(self.binaries),
                'updateAvailable': bool(available),
                'availableProviders': available,
                'providers': providers,
            }

    def _run_upgrade(self, provider, upgrade_id, stop_event):
        binary = None
        from_version = None
        latest_version = None
        with self.lock:
            entry = self._entry(provider)
            from_version = entry['currentVersion']
            latest_version = entry['latestVersion']
        try:
            binary = self.binaries[provider]()
            if not binary:
                raise RuntimeError('Missing binary')
            if not from_version:
                from_version = parse_version(self.version_reader(provider, binary) or '')
                if from_version:
                    with self.lock:
                        entry = self._entry(provider)
                        entry['currentVersion'] = from_version
                        entry['upgrade']['fromVersion'] = from_version
            # If the provider is currently running a task, wait in the background until idle.
            wait_deadline = time.monotonic() + self.idle_wait_timeout
            while self.is_busy(provider):
                if stop_event.is_set():
                    self._finish_upgrade(provider, upgrade_id, 'cancelled', from_version, None, '已取消后台升级')
                    return
                if time.monotonic() >= wait_deadline:
                    self._finish_upgrade(provider, upgrade_id, 'failed', from_version, None, '等待当前任务结束超时，请空闲后再试')
                    return
                with self.lock:
                    upgrade = self._entry(provider)['upgrade']
                    if upgrade.get('id') == upgrade_id and upgrade.get('state') != 'waiting_idle':
                        upgrade['state'] = 'waiting_idle'
                        upgrade['note'] = '等待当前任务完成后自动开始后台升级…'
                stop_event.wait(self.idle_poll_interval)
            if stop_event.is_set():
                self._finish_upgrade(provider, upgrade_id, 'cancelled', from_version, None, '已取消后台升级')
                return
            with self.lock:
                upgrade = self._entry(provider)['upgrade']
                if upgrade.get('id') == upgrade_id:
                    upgrade['state'] = 'upgrading'
                    upgrade['note'] = '正在后台升级，新任务完成后生效…'
            started = time.monotonic()
            code, cancelled = self.command_runner(
                primary_upgrade_command(provider, binary), stop_event, self.upgrade_timeout
            )
            if cancelled or stop_event.is_set():
                self._finish_upgrade(provider, upgrade_id, 'cancelled', from_version, None, '已取消后台升级')
                return
            new_version = parse_version(self.version_reader(provider, binary) or '')
            need_fallback = (
                code != 0
                or (latest_version and new_version and is_newer(latest_version, new_version))
                or (from_version and new_version == from_version and (not latest_version or is_newer(latest_version, from_version)))
            )
            if need_fallback:
                fallback = self.npm_fallback(provider, binary)
                remaining = max(10, self.upgrade_timeout - (time.monotonic() - started))
                if fallback:
                    code, cancelled = self.command_runner(fallback, stop_event, remaining)
                    if cancelled or stop_event.is_set():
                        self._finish_upgrade(provider, upgrade_id, 'cancelled', from_version, None, '已取消后台升级')
                        return
                    new_version = parse_version(self.version_reader(provider, binary) or '')
                elif provider == 'codex' and latest_version:
                    try:
                        installed = self.standalone_upgrade(provider, binary, latest_version, stop_event, remaining)
                    except Exception:
                        installed = False
                    if installed:
                        code = 0
                        new_version = parse_version(self.version_reader(provider, binary) or '')
                    else:
                        code = code or 1
            if code == 0 and new_version:
                advanced = (not from_version) or is_newer(new_version, from_version)
                up_to_date = (not latest_version) or (not is_newer(latest_version, new_version))
                if advanced or up_to_date:
                    note = (f'已升级到 {new_version}，新任务将使用新版本' if advanced and from_version
                            else f'当前已是最新版本 {new_version}')
                    self._finish_upgrade(provider, upgrade_id, 'succeeded', from_version, new_version, note)
                    try:
                        self.on_upgraded(provider)
                    except Exception:
                        pass
                    return
            note = '后台升级未能完成，请检查设备网络或权限后重试'
            if provider == 'claude':
                note = claude_update_failure_hint() or note
            elif provider == 'codex':
                note = codex_standalone_failure_hint(binary) or note
            self._finish_upgrade(provider, upgrade_id, 'failed', from_version, new_version, note)
        except TimeoutError:
            self._finish_upgrade(provider, upgrade_id, 'failed', from_version, None, '后台升级超时，请稍后重试')
        except Exception:
            self._finish_upgrade(provider, upgrade_id, 'failed', from_version, None, '后台升级未能完成，请检查设备网络或权限后重试')

    def _finish_upgrade(self, provider, upgrade_id, state, from_version, to_version, note):
        now = time.time()
        with self.lock:
            entry = self._entry(provider)
            if to_version:
                entry['currentVersion'] = to_version
                if state == 'succeeded' and (not entry['latestVersion'] or is_newer(to_version, entry['latestVersion'])):
                    entry['latestVersion'] = to_version
                    entry['checkError'] = None
            entry['updateAvailable'] = is_newer(entry['latestVersion'], entry['currentVersion'])
            entry['checkedAt'] = now
            upgrade = entry['upgrade']
            if upgrade.get('id') == upgrade_id:
                upgrade.update({
                    'state': state,
                    'finishedAt': now,
                    'fromVersion': from_version,
                    'toVersion': to_version or entry['currentVersion'],
                    'note': note,
                })
            current = self.active_upgrades.get(provider)
            if current and current[0] == upgrade_id:
                self.active_upgrades.pop(provider, None)

    def request(self, payload):
        if not isinstance(payload, dict):
            return 400, {'error': '升级请求无效'}
        action = payload.get('action')
        if action == 'status':
            if set(payload) != {'action'}:
                return 400, {'error': '升级请求无效'}
            return 200, self.snapshot(auto_refresh=True)
        if action == 'check':
            if not set(payload) <= {'action', 'provider'}:
                return 400, {'error': '升级请求无效'}
            provider = payload.get('provider')
            if provider is not None:
                if not isinstance(provider, str) or provider not in self.binaries:
                    return 404, {'error': '当前设备未启用此工具'}
                self.refresh(force=True, providers=[provider])
            else:
                self.refresh(force=True)
            return 200, self.snapshot(auto_refresh=False)
        if action == 'upgrade':
            if set(payload) != {'action', 'provider', 'confirmed'}:
                return 400, {'error': '升级请求无效'}
            provider = payload.get('provider')
            if not isinstance(provider, str) or provider not in self.binaries:
                return 404, {'error': '当前设备未启用此工具的后台升级'}
            if payload.get('confirmed') is not True:
                return 400, {'error': '请先确认后再执行后台升级'}
            # Ask the bridge/worker state before taking our lock: is_busy may acquire the bridge LOCK.
            busy = False
            try:
                busy = bool(self.is_busy(provider))
            except Exception:
                busy = False
            with self.lock:
                entry = self._entry(provider)
                if entry['upgrade'].get('state') in ACTIVE_UPGRADE_STATES:
                    return 409, {'error': '该工具正在后台升级中，请稍候'}
                upgrade_id = secrets.token_hex(16)
                stop_event = threading.Event()
                entry['upgrade'] = {
                    'state': 'waiting_idle' if busy else 'upgrading',
                    'id': upgrade_id,
                    'startedAt': time.time(),
                    'finishedAt': None,
                    'fromVersion': entry['currentVersion'],
                    'toVersion': None,
                    'note': '等待当前任务完成后自动开始后台升级…' if busy else '正在后台升级，新任务完成后生效…',
                }
                worker = threading.Thread(
                    target=self._run_upgrade,
                    args=(provider, upgrade_id, stop_event),
                    daemon=True,
                    name=f'agent-upgrade-{provider}',
                )
                self.active_upgrades[provider] = (upgrade_id, stop_event, worker)
                worker.start()
            return 200, self.snapshot(auto_refresh=False)
        if action == 'cancel':
            if not set(payload) <= {'action', 'provider', 'id'}:
                return 400, {'error': '升级请求无效'}
            provider = payload.get('provider')
            if not isinstance(provider, str) or provider not in self.binaries:
                return 404, {'error': '当前设备未启用此工具'}
            worker = None
            with self.lock:
                active = self.active_upgrades.get(provider)
                if not active:
                    return 409, {'error': '当前没有进行中的后台升级'}
                upgrade_id, stop_event, worker = active
                if payload.get('id') is not None and payload.get('id') != upgrade_id:
                    return 404, {'error': '升级任务已失效'}
                stop_event.set()
            worker.join(timeout=1.5)
            return 200, self.snapshot(auto_refresh=False)
        return 400, {'error': '升级请求无效'}

    def handle_get(self, handler, refresh=False):
        if refresh:
            self.refresh(force=True)
        return handler.send_json(200, self.snapshot(auto_refresh=not refresh))

    def handle_post(self, handler):
        try:
            length = int(handler.headers.get('Content-Length', '0'))
            if handler.headers.get_content_type() != 'application/json' or not 0 < length <= 1024:
                raise ValueError()
            data = json.loads(handler.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError()
        except (TypeError, ValueError, RecursionError):
            return handler.send_json(400, {'error': '升级请求无效'})
        return handler.send_json(*self.request(data))
