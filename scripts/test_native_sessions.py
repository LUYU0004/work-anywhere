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

    def test_gemini_history_repeated_prompt_does_not_truncate_middle(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            conv_dir = base / 'conversations'
            conv_dir.mkdir()
            native_path = conv_dir / 'gem-1.db'
            native_path.write_text('')
            db_path = base / 'conversation_summaries.db'
            with sqlite3.connect(db_path) as db:
                db.execute('CREATE TABLE conversations_fts (conversation_id TEXT, chunk_index TEXT, user_body TEXT, agent_body TEXT, user_step_byte_offsets TEXT, agent_step_byte_offsets TEXT)')
                user_body = '继续分析一下继续'
                agent_body = '回复1回复2回复3'
                u_off = json.dumps([[0, 0], [2, len('继续'.encode())], [4, len('继续分析一下'.encode())]])
                a_off = json.dumps([[1, 0], [3, len('回复1'.encode())], [5, len('回复1回复2'.encode())]])
                db.execute('INSERT INTO conversations_fts VALUES (?,?,?,?,?,?)', ('gem-1', '0', user_body, agent_body, u_off, a_off))
            item = {
                'id': 'gem-1', 'native_id': 'gem-1', 'provider': 'gemini', 'native_path': str(native_path),
                'messages': [
                    {'id': 'j1:user', 'role': 'user', 'text': '继续'},
                    {'id': 'j1:a', 'role': 'assistant', 'text': '桥接最新回复'},
                ],
            }
            messages = native.gemini_history(item)
            texts = [m['text'] for m in messages]
            self.assertEqual(texts, ['继续', '回复1', '分析一下', '回复2', '继续', '桥接最新回复'])


if __name__ == '__main__':
    unittest.main()
