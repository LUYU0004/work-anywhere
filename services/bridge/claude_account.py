"""Read Claude Code's supported models and subscription usage on the device."""
import json
from pathlib import Path
import subprocess
import time
import urllib.request
from datetime import datetime


def normalize_models(rows):
    names = {r.get('resolvedModel'): r['displayName'] for r in rows if r.get('value') != 'default'}
    return [{'id': r['value'], 'name': ('默认 · ' + names.get(r.get('resolvedModel'), r.get('resolvedModel', 'Claude Code'))
             if r['value'] == 'default' else r['displayName']), 'resolvedModel': r.get('resolvedModel'), 'provider': 'claude'}
            for r in rows if r.get('value') and r.get('displayName')]


def normalize_usage(data):
    result = {}
    rows = data.get('limits') or [
        {'kind': key, 'percent': value.get('utilization'), 'resets_at': value.get('resets_at')}
        for key, value in data.items() if key in ('five_hour', 'seven_day', 'seven_day_opus', 'seven_day_sonnet') and isinstance(value, dict)]
    for i, row in enumerate(rows):
        percent = row.get('percent')
        if not isinstance(percent, (int, float)):
            continue
        kind = row.get('kind', '')
        session = kind in ('session', 'five_hour')
        if not session and kind not in ('weekly_all', 'weekly_scoped', 'seven_day', 'seven_day_opus', 'seven_day_sonnet'):
            continue
        scope = row.get('scope') or {}
        model = (scope.get('model') or {}).get('display_name')
        label = 'Claude' + (' · ' + model if model else '')
        if kind in ('seven_day_opus', 'seven_day_sonnet'):
            label += ' · ' + kind.rsplit('_', 1)[1].title()
        reset = row.get('resets_at')
        reset_ts = None
        if isinstance(reset, str) and reset:
            try:
                reset_ts = datetime.fromisoformat(reset.replace('Z', '+00:00')).timestamp()
            except ValueError:
                reset_ts = None
        result[str(i)] = {'limitName': label, 'primary': {'usedPercent': percent,
            'windowDurationMins': 300 if session else 10080,
            'resetsAt': reset_ts}}
    return {'rateLimitsByLimitId': result}


class ClaudeAccount:
    def __init__(self, binary, cwd):
        self.binary, self.cwd = binary, cwd
        self.models = []
        self.usage = {'rateLimitsByLimitId': {}, 'error': 'Claude 额度正在读取'}
        self.models_at = self.usage_at = 0

    def refresh(self):
        now = time.time()
        if now - self.models_at >= 900:
            self.models_at = now
            try:
                request = {'type': 'control_request', 'request_id': 'models', 'request': {'subtype': 'initialize'}}
                run = subprocess.run([self.binary, '-p', '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose'],
                    input=json.dumps(request) + '\n', capture_output=True, text=True, encoding='utf-8', cwd=self.cwd, timeout=20)
                for line in run.stdout.splitlines():
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if event.get('type') == 'control_response':
                        rows = event.get('response', {}).get('response', {}).get('models')
                        if rows:
                            self.models = normalize_models(rows)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                self.models_at = now - 840
        if now - self.usage_at >= 60:
            self.usage_at = now
            try:
                credentials = json.loads((Path.home() / '.claude/.credentials.json').read_text())
                token = credentials['claudeAiOauth']['accessToken']
                request = urllib.request.Request('https://api.anthropic.com/api/oauth/usage', headers={
                    'Authorization': 'Bearer ' + token, 'anthropic-beta': 'oauth-2025-04-20', 'User-Agent': 'workanywhere'})
                with urllib.request.urlopen(request, timeout=8) as response:
                    self.usage = {**normalize_usage(json.load(response)), 'checkedAt': time.time(), 'stale': False}
            except (OSError, ValueError, KeyError, TypeError):
                self.usage = {**self.usage, 'stale': True, 'error': 'Claude 额度刷新失败，请检查设备登录状态'}
