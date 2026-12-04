import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'services/bridge'))
import native_sessions as native


class NativeTests(unittest.TestCase):
    def test_unchanged_history_is_cached_and_file_changes_invalidate_it(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'rollout.jsonl'
            def row(text):
                return json.dumps({'type': 'event_msg', 'payload': {'type': 'user_message', 'message': text}}) + '\n'
            path.write_text(row('first'))
            item = {'provider': 'codex', 'native_path': str(path), 'native_id': 'test'}
            with patch.object(native, 'codex_rollout', wraps=native.codex_rollout) as parse:
                self.assertEqual(native.history(item)[0]['text'], 'first')
                self.assertEqual(native.history(item)[0]['text'], 'first')
                self.assertEqual(parse.call_count, 1)
                with path.open('a') as handle:
                    handle.write(row('second'))
                self.assertEqual([m['text'] for m in native.history(item)], ['first', 'second'])
                replacement = path.with_suffix('.tmp')
                replacement.write_text(row('replacement'))
                replacement.replace(path)
                self.assertEqual([m['text'] for m in native.history(item)], ['replacement'])
                path.write_text(row('reset'))
                self.assertEqual([m['text'] for m in native.history(item)], ['reset'])
                self.assertEqual(parse.call_count, 4)

    def test_claude_branch_and_tool_results(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'history.jsonl'
            rows = [
                {'uuid': 'u', 'parentUuid': None, 'type': 'user', 'message': {'content': 'Question'}},
                {'uuid': 'old', 'parentUuid': 'u', 'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'Old branch'}]}},
                {'uuid': 'a', 'parentUuid': 'u', 'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'Answer'}], 'stop_reason': 'end_turn'}},
                {'uuid': 'side', 'parentUuid': 'a', 'isSidechain': True, 'type': 'assistant', 'message': {'content': 'Helper output'}},
            ]
            path.write_text('\n'.join(json.dumps(r) for r in rows))
            result = native.history({'provider': 'claude', 'native_path': str(path)})
            self.assertEqual([m['text'] for m in result], ['Question', 'Answer'])
            self.assertEqual(result[-1]['phase'], 'final_answer')

    def test_codex_rollout_fallback_and_deduplication(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'rollout.jsonl'
            rows = [
                {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': 'Question'}]}},
                {'type': 'event_msg', 'payload': {'type': 'user_message', 'message': 'Question'}},
                {'type': 'response_item', 'payload': {'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': 'Answer'}]}},
                {'type': 'event_msg', 'payload': {'type': 'agent_message', 'message': 'Answer', 'phase': 'final_answer'}},
                {'type': 'event_msg', 'payload': {'type': 'task_complete', 'last_agent_message': 'Answer', 'completed_at': 100}},
            ]
            path.write_text('\n'.join(json.dumps(r) for r in rows))
            messages = native.history({'provider': 'codex', 'native_path': str(path), 'native_id': 'test'})
            self.assertEqual([m['text'] for m in messages], ['Question', 'Answer', '本轮已完成'])
            self.assertEqual(messages[-1]['phase'], 'turn_completed')

    def test_home_scope(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(native, 'HOME', Path(directory)):
            self.assertIsNone(native.allowed_root('/tmp/unrelated'))
            self.assertEqual(native.allowed_root(str(Path(directory) / 'project')), str(Path(directory) / 'project'))


if __name__ == '__main__':
    unittest.main()
