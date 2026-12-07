"""Publish only Work Anywhere through the restricted SSH deployment gate."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
HOME = Path.home()
STATE = HOME / '.config/workanywhere/publish-baseline.json'
SSH = ['ssh', '-i', str(HOME / '.ssh/workanywhere_publish'), '-o', 'BatchMode=yes',
       '-o', 'StrictHostKeyChecking=yes', '-o', 'UserKnownHostsFile=' + str(HOME / '.ssh/workanywhere_publish_known_hosts'),
       '-o', 'ConnectTimeout=10', 'workanywhere-publisher@47.250.220.160']
SITE = 'https://996.oridock.com/login'


def login_mode():
    """What an anonymous visitor gets at /login: the login form (200) or a Basic-auth realm (401).

    Every deploy also rewrites the live Nginx from the publisher's template when they differ, so a deploy can
    silently switch the site's login. Compare this before and after."""
    try:
        with urllib.request.urlopen(SITE, timeout=10) as response:  # the API answers HEAD with 501
            return str(response.status)
    except urllib.error.HTTPError as error:
        return '%s %s' % (error.code, error.headers.get('WWW-Authenticate', ''))
    except OSError as error:
        return 'unreachable: %s' % error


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
    parser.add_argument('--only', nargs='+', metavar='PATH', help='With --deploy: publish just these files and leave the others online as they are')
    args = parser.parse_args()
    # cli.html is Jonty's CLI page. index.html is the admin's desktop page: he maintains and publishes it, never from here.
    paths = ['apps/mobile/cli.html', 'apps/mobile/vendor/markdown-it.min.js']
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
    if args.only:
        unknown = sorted(set(args.only) - set(paths))
        if unknown:
            raise SystemExit('Not a published file: ' + ', '.join(unknown))
        paths = args.only
    files = {}
    for name in paths:
        raw = subprocess.check_output(['git', '-C', str(ROOT), 'show', 'HEAD:' + name]) if args.from_head else (ROOT / name).read_bytes()
        files[name] = base64.b64encode(raw).decode()
    before = login_mode()
    baseline = json.loads(STATE.read_text())
    result = call({'action': 'deploy', 'expected': baseline, 'files': files})
    STATE.write_text(json.dumps({**baseline, **result['hashes']}))
    STATE.chmod(0o600)
    print(json.dumps(result, indent=2))
    after = login_mode()
    print('Login page before: %s, after: %s' % (before, after))
    if after != before:
        raise SystemExit('WARNING: the login changed with this deploy (the live Nginx was probably replaced by the '
                         'publisher template). The previous Nginx is nginx.conf in cloud backup %s; the cloud admin '
                         'has to restore it and copy it to the template too.' % result['backup'])


if __name__ == '__main__':
    main()
