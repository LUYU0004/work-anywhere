import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'services' / 'bridge'))
import desktop_send

class CreateTests(unittest.TestCase):
    def test_creates_in_matching_desktop_project(self):
        calls = []
        def tool(anchor, name, args):
            calls.append((name, args))
            data = {'projects': [{'projectKind': 'local', 'projectId': 'desktop-id', 'path': str(Path.cwd())}]} if name == 'list_projects' else {'threadId': 'new-id'}
            return {'contentItems': [{'text': json.dumps(data)}]}
        with patch.object(desktop_send, 'call_tool', tool):
            self.assertEqual(desktop_send.create('anchor', str(Path.cwd()), 'user prompt'), {'delivered': True, 'thread_id': 'new-id'})
        self.assertEqual(calls[1], ('create_thread', {'prompt': 'user prompt', 'target': {'type': 'project', 'projectId': 'desktop-id', 'environment': {'type': 'local'}}}))

    def test_missing_project_does_not_create(self):
        with patch.object(desktop_send, 'call_tool', return_value={'contentItems': [{'text': '{"projects": []}'}]}) as tool:
            with self.assertRaises(RuntimeError):
                desktop_send.create('anchor', str(Path.cwd()), 'user prompt')
            self.assertEqual(tool.call_count, 1)

    def test_ambiguous_creation_is_not_retried(self):
        replies = [{'contentItems': [{'text': json.dumps({'projects': [{'projectKind': 'local', 'projectId': 'id', 'path': str(Path.cwd())}]})}]}, {'contentItems': [{'text': '{}'}]}]
        with patch.object(desktop_send, 'call_tool', side_effect=replies) as tool:
            with self.assertRaises(RuntimeError):
                desktop_send.create('anchor', str(Path.cwd()), 'user prompt')
            self.assertEqual(tool.call_count, 2)

if __name__ == '__main__':
    unittest.main()
