import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import rewrite


class Handler(rewrite.RewriteMixin):
    allowed_origin = 'https://example.test'
    def __init__(self, body):
        raw = json.dumps(body).encode()
        self.rfile = io.BytesIO(raw)
        self.headers = {'Content-Type': 'application/json', 'Content-Length': str(len(raw))}
    def workspace(self):
        return ('test-user', {})
    def send_json(self, status, data):
        return status, data


class RewriteTests(unittest.TestCase):
    def setUp(self):
        rewrite.RATES.clear()

    def test_validation_origin_and_rate(self):
        with patch.object(rewrite, 'rewrite_text', return_value='清晰要求') as model:
            for body in [[], {}, {'text': ''}, {'text': 3}, {'text': 'x'*12001}]:
                self.assertEqual(Handler(body).rewrite_draft()[0], 400)
            h = Handler({'text': '原文'});h.headers['Origin'] = 'https://evil.test'
            self.assertEqual(h.rewrite_draft()[0], 403)
            model.assert_not_called()
            for _ in range(10):
                self.assertEqual(Handler({'text': '原文'}).rewrite_draft(), (200, {'text': '清晰要求'}))
            self.assertEqual(Handler({'text': '原文'}).rewrite_draft()[0], 429)

    def test_provider_failure_is_sanitized_and_slot_released(self):
        with patch.object(rewrite, 'rewrite_text', side_effect=ValueError('secret')):
            status, data = Handler({'text': '原文'}).rewrite_draft()
            self.assertEqual(status, 502);self.assertNotIn('secret', str(data))
        self.assertTrue(rewrite.SLOTS.acquire(blocking=False));rewrite.SLOTS.release()

    def test_upstream_payload_and_truncation(self):
        with tempfile.TemporaryDirectory() as directory:
            key = Path(directory)/'key';key.write_text('test-key')
            config = Path(directory)/'config.json'
            config.write_text(json.dumps({'endpoint':'https://example.test/v1/chat/completions','key_file':str(key),'model':'gpt-4.1-mini'}))
            with patch.dict(rewrite.os.environ, {'VOICEIDE_REWRITE_CONFIG':str(config)}), patch.object(rewrite.urllib.request, 'build_opener') as opener:
                response = opener.return_value.open.return_value.__enter__.return_value
                response.read.return_value = json.dumps({'choices':[{'finish_reason':'stop','message':{'content':'保留要求'}}]}).encode()
                self.assertEqual(rewrite.rewrite_text('不要改数据库'), '保留要求')
                request = opener.return_value.open.call_args.args[0]
                payload = json.loads(request.data)
                self.assertEqual(payload['messages'][1], {'role':'user','content':'不要改数据库'})
                self.assertEqual(len(payload['messages']), 2)
                response.read.return_value = json.dumps({'choices':[{'finish_reason':'length','message':{'content':'部分要求'}}]}).encode()
                with self.assertRaises(ValueError):rewrite.rewrite_text('不要改数据库')


if __name__ == '__main__':
    unittest.main()
