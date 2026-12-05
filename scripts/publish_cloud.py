"""Publish only Work Anywhere through the restricted SSH deployment gate."""
import argparse
import base64
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
HOME = Path.home()
STATE = HOME / '.config/workanywhere/publish-baseline.json'
SSH = ['ssh', '-i', str(HOME / '.ssh/workanywhere_publish'), '-o', 'BatchMode=yes',
       '-o', 'StrictHostKeyChecking=yes', '-o', 'UserKnownHostsFile=' + str(HOME / '.ssh/workanywhere_publish_known_hosts'),
       '-o', 'ConnectTimeout=10', 'workanywhere-publisher@47.250.220.160']


def call(payload):
    result = subprocess.run(SSH, input=json.dumps(payload), capture_output=True, text=True, timeout=150)
    try:
        response = json.loads(result.stdout)
    except ValueError:
        raise SystemExit('Publishing connection failed: ' + result.stderr[-400:])
    if result.returncode or response.get('error'):
        raise SystemExit(response.get('error', 'Publishing failed'))
    return response


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument('--deploy', action='store_true', help='Publish files against the saved online baseline')
    actions.add_argument('--prepare', action='store_true', help='Accept current online hashes after reviewing/merging other changes')
    parser.add_argument('--from-head', action='store_true', help='Publish committed HEAD rather than working files')
    args = parser.parse_args()
    paths = ['apps/mobile/index.html', 'apps/mobile/vendor/markdown-it.min.js']
    for folder in ['services/api', 'services/runner']:
        paths += [p.relative_to(ROOT).as_posix() for p in sorted((ROOT / folder).glob('*.py')) if not p.name.startswith('test_')]
    if not args.deploy:
        result = call({'action': 'status', 'paths': paths})
        if args.prepare:
            STATE.parent.mkdir(parents=True, exist_ok=True)
            STATE.write_text(json.dumps(result['hashes']))
            STATE.chmod(0o600)
        print(json.dumps(result, indent=2))
        return
    if not STATE.exists():
        raise SystemExit('Run --prepare after reviewing the current online version first')
    files = {}
    for name in paths:
        raw = subprocess.check_output(['git', '-C', str(ROOT), 'show', 'HEAD:' + name]) if args.from_head else (ROOT / name).read_bytes()
        files[name] = base64.b64encode(raw).decode()
    result = call({'action': 'deploy', 'expected': json.loads(STATE.read_text()), 'files': files})
    STATE.write_text(json.dumps(result['hashes']))
    STATE.chmod(0o600)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
