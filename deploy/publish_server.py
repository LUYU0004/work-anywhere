#!/usr/bin/python3 -I
"""Root-owned, forced-command deployment gate. No user-supplied commands."""
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import time
import urllib.request

ROOT = Path('/opt/voice-ide')
BACKUPS = Path('/opt/voice-ide-backups')
NGINX = Path('/etc/nginx/sites-available/voiceide-996')
TEMPLATE = Path('/usr/local/share/workanywhere-publisher/996.nginx')


def target(name):
    if not isinstance(name, str) or '\\' in name:
        raise ValueError('Invalid path')
    parts = PurePosixPath(name).parts
    if not parts or name.startswith('/') or any(p in ('.', '..', '.git') for p in parts):
        raise ValueError('Invalid path')
    allowed = (name in ('apps/mobile/index.html', 'apps/mobile/cli.html') or
               (name.startswith('apps/mobile/vendor/') and len(parts) == 4 and Path(name).suffix in ('.js', '.css')) or
               (len(parts) == 3 and parts[:2] in [('services', 'api'), ('services', 'runner')] and name.endswith('.py')))
    if not allowed:
        raise ValueError('Path outside Work Anywhere deployment scope')
    p = ROOT
    for part in parts:
        p = p / part
        if p.is_symlink():
            raise ValueError('Symlinks are not allowed')
    if not p.parent.is_dir():
        raise ValueError('Unknown source directory')
    return p


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def write(path, data):
    temporary = path.with_name(path.name + '.publish-tmp')
    fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def run(*args):
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=30)


def health():
    for _ in range(20):
        try:
            req = urllib.request.Request('http://127.0.0.1:18996/api/health', headers={'X-WorkAnywhere-User': 'lipengwan267'})
            with urllib.request.urlopen(req, timeout=2) as response:
                if response.status == 200 and json.load(response).get('ok'):
                    return
        except (OSError, ValueError):
            pass
        time.sleep(.5)
    raise RuntimeError('Work Anywhere health check failed')


def main(request):
    action = request.get('action')
    if action == 'status':
        names = request.get('paths', [])
        if not isinstance(names, list) or len(names) > 30:
            raise ValueError('Invalid paths')
        return {'hashes': {name: digest(target(name)) for name in names}, 'scope': 'work-anywhere-only'}
    if action != 'deploy':
        raise ValueError('Only status and deploy actions are permitted')
    files, expected = request.get('files'), request.get('expected')
    if not isinstance(files, dict) or not 1 <= len(files) <= 30 or not isinstance(expected, dict):
        raise ValueError('Invalid deployment manifest')
    decoded = {}
    for name, value in files.items():
        p = target(name)
        if name not in expected or digest(p) != expected[name]:
            raise ValueError('Online version changed; fetch and merge before publishing')
        body = base64.b64decode(value, validate=True)
        if len(body) > 4000000:
            raise ValueError('File is too large')
        if name.endswith('.py'):
            compile(body, name, 'exec')
        if name.endswith('.html') and b'<!doctype html>' not in body[:100].lower():
            raise ValueError('Invalid HTML entry point')
        decoded[name] = body
    backup = BACKUPS / ('jonty-' + time.strftime('%Y%m%dT%H%M%S') + '-' + os.urandom(3).hex())
    backup.mkdir(mode=0o700)
    existed = {}
    for name in decoded:
        source = target(name)
        existed[name] = source.exists()
        if source.exists():
            destination = backup / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
    shutil.copy2(NGINX, backup / 'nginx.conf')
    restart = any(name.startswith('services/') for name in decoded)
    nginx_changed = NGINX.read_bytes() != TEMPLATE.read_bytes()
    try:
        for name, body in decoded.items():
            write(target(name), body)
        if nginx_changed:
            write(NGINX, TEMPLATE.read_bytes())
            run('/usr/sbin/nginx', '-t')
            run('/usr/bin/systemctl', 'reload', 'nginx')
        if restart:
            run('/usr/bin/systemctl', 'restart', 'voiceide.service')
        health()
    except Exception:
        for name in decoded:
            if existed[name]:
                write(target(name), (backup / name).read_bytes())
            else:
                target(name).unlink(missing_ok=True)
        if nginx_changed:
            write(NGINX, (backup / 'nginx.conf').read_bytes())
            run('/usr/sbin/nginx', '-t')
            run('/usr/bin/systemctl', 'reload', 'nginx')
        if restart:
            run('/usr/bin/systemctl', 'restart', 'voiceide.service')
        raise RuntimeError('Deployment failed and previous files were restored')
    return {'status': 'published', 'hashes': {name: digest(target(name)) for name in decoded}, 'backup': backup.name}


if __name__ == '__main__':
    os.umask(0o077)
    try:
        raw = sys.stdin.buffer.read(12000001)
        if len(raw) > 12000000:
            raise ValueError('Deployment request is too large')
        with open('/run/lock/workanywhere-publish.lock', 'w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            response = main(json.loads(raw))
        print(json.dumps(response))
    except Exception as exc:
        print(json.dumps({'error': str(exc) if isinstance(exc, (ValueError, RuntimeError)) else 'Deployment validation failed'}))
        sys.exit(1)
