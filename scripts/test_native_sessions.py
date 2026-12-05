from contextlib import closing
import json
from pathlib import Path
import sys
import tempfile
import time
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

    def test_gemini_history_supplements_live_transcript_when_fts_lags(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            conv_dir = base / 'conversations'
            conv_dir.mkdir()
            native_path = conv_dir / 'gem-live.db'
            native_path.write_text('')
            db_path = base / 'conversation_summaries.db'
            with sqlite3.connect(db_path) as db:
                db.execute('CREATE TABLE conversations_fts (conversation_id TEXT, chunk_index TEXT, user_body TEXT, agent_body TEXT, user_step_byte_offsets TEXT, agent_step_byte_offsets TEXT)')
            log_dir = base / 'brain' / 'gem-live' / '.system_generated' / 'logs'
            log_dir.mkdir(parents=True)
            rows = [
                {'step_index': 0, 'type': 'USER_INPUT', 'content': '<USER_REQUEST>\n检查输出\n</USER_REQUEST>\n<ADDITIONAL_METADATA>x'},
                {'step_index': 1, 'type': 'PLANNER_RESPONSE', 'tool_calls': [{'name': 'run_command', 'args': {'CommandLine': 'pytest -q'}}]},
                {'step_index': 2, 'type': 'PLANNER_RESPONSE', 'content': '全部通过'},
            ]
            (log_dir / 'transcript.jsonl').write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in rows) + '\n', encoding='utf-8')
            item = {'id': 'gem-live', 'native_id': 'gem-live', 'provider': 'gemini', 'native_path': str(native_path), 'messages': []}
            messages = native.gemini_history(item)
            self.assertEqual([(m['role'], m['text']) for m in messages], [
                ('user', '检查输出'),
                ('command', '$ pytest -q'),
                ('assistant', '全部通过'),
            ])

    def _codex_discover(self, threads, turns):
        """Run discover() over a fake Codex home. threads: {id: updated_at}."""
        import sqlite3
        from contextlib import closing
        with tempfile.TemporaryDirectory() as directory, patch.object(native, 'HOME', Path(directory)):
            project = Path(directory) / 'proj'
            project.mkdir()
            (Path(directory) / '.codex').mkdir()
            with closing(sqlite3.connect(Path(directory) / '.codex/state_5.sqlite')) as db, db:
                db.execute('CREATE TABLE threads (id TEXT, cwd TEXT, title TEXT, updated_at INTEGER, model TEXT, archived INTEGER, source TEXT, rollout_path TEXT)')
                for tid, updated in threads.items():
                    db.execute('INSERT INTO threads VALUES (?,?,?,?,?,?,?,?)', (tid, str(project), tid, updated, 'gpt', 0, 'vscode', None))
            with closing(sqlite3.connect(Path(directory) / '.codex/thread_history_1.sqlite')) as db, db:
                db.execute('CREATE TABLE thread_turns (thread_id TEXT, turn_id TEXT, rollout_ordinal INTEGER, status TEXT, completed_at INTEGER)')
                db.executemany('INSERT INTO thread_turns VALUES (?,?,?,?,?)', turns)
            return {item['id']: item for item in native.discover()}

    def test_codex_discover_ignores_unfinished_turns_followed_by_later_turns(self):
        # Codex sometimes leaves a turn 'inProgress' forever (e.g. VS Code closed
        # mid-turn). Turns in a thread run one at a time, so only the newest turn
        # can still be running.
        now = int(time.time())
        found = self._codex_discover({'orphan': now, 'live': now}, [
            ('orphan', 'o1', 10, 'completed', 100), ('orphan', 'o2', 20, 'inProgress', None), ('orphan', 'o3', 30, 'completed', 300),
            ('live', 'l1', 10, 'completed', 100), ('live', 'l2', 20, 'inProgress', None),
        ])
        self.assertFalse(found['orphan']['external_active'])
        self.assertTrue(found['live']['external_active'])

    def test_codex_discover_treats_long_silent_newest_turn_as_ended(self):
        # Killed during the newest turn: no later turn exists to prove it ended,
        # so a transcript silent for longer than any live turn stays means it died.
        now = int(time.time())
        found = self._codex_discover({'quiet': now - 30 * 60, 'dead': now - 3 * 3600}, [
            ('quiet', 'q1', 10, 'inProgress', None), ('dead', 'd1', 10, 'inProgress', None),
        ])
        self.assertTrue(found['quiet']['external_active'])
        self.assertFalse(found['dead']['external_active'])

    def test_gemini_discover_marks_desktop_app_conversations(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as directory, patch.object(native, 'HOME', Path(directory)):
            project = Path(directory) / 'proj'
            project.mkdir()
            for store, conv in [('antigravity', 'desk-1'), ('antigravity-cli', 'cli-1')]:
                base = Path(directory) / '.gemini' / store
                (base / 'conversations').mkdir(parents=True)
                (base / 'conversations' / (conv + '.db')).write_text('')
                with sqlite3.connect(base / 'conversation_summaries.db') as db:
                    db.execute('CREATE TABLE conversation_summaries (conversation_id TEXT, title TEXT, workspace_uris TEXT, status TEXT, last_modified_time TEXT, parent_conversation_id TEXT, nesting_depth INTEGER)')
                    db.execute('INSERT INTO conversation_summaries VALUES (?,?,?,?,?,?,?)',
                               (conv, conv, json.dumps([project.as_uri()]), 'CASCADE_RUN_STATUS_IDLE', '2026-12-05T02:56:12Z', '', 0))
            found = {item['id']: item for item in native.gemini_discover()}
            # The agy CLI cannot resume conversations saved by the Antigravity desktop app.
            self.assertTrue(found['desk-1']['desktop_only'])
            self.assertFalse(found['cli-1']['desktop_only'])

    def test_discover_skips_claude_and_codex_sessions_whose_project_folder_was_deleted(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as directory, patch.object(native, 'HOME', Path(directory)):
            home = Path(directory)
            kept, deleted = home / 'kept', home / 'deleted'
            kept.mkdir()
            sessions = home / '.claude' / 'projects' / 'p'
            sessions.mkdir(parents=True)
            for name, cwd in [('11111111-1111-1111-1111-111111111111', kept), ('22222222-2222-2222-2222-222222222222', deleted)]:
                (sessions / (name + '.jsonl')).write_text(json.dumps(
                    {'type': 'user', 'cwd': str(cwd), 'message': {'content': 'hello'}}) + '\n')
            (home / '.codex').mkdir()
            with closing(sqlite3.connect(home / '.codex' / 'state_5.sqlite')) as db, db:
                db.execute('CREATE TABLE threads (id TEXT, cwd TEXT, title TEXT, updated_at INTEGER, model TEXT, archived INTEGER, source TEXT, rollout_path TEXT)')
                db.executemany('INSERT INTO threads VALUES (?,?,?,?,?,?,?,?)',
                               [('codex-kept', str(kept), 't', 1, 'm', 0, 'cli', ''),
                                ('codex-deleted', str(deleted), 't', 1, 'm', 0, 'cli', '')])
            found = native.discover()
        self.assertEqual(sorted((item['provider'], item['cwd']) for item in found),
                         [('claude', str(kept)), ('codex', str(kept))])

    def test_gemini_discover_skips_conversations_whose_project_folder_was_deleted(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as directory, patch.object(native, 'HOME', Path(directory)):
            kept, deleted = Path(directory) / 'kept', Path(directory) / 'deleted'
            kept.mkdir()
            base = Path(directory) / '.gemini' / 'antigravity-cli'
            (base / 'conversations').mkdir(parents=True)
            with closing(sqlite3.connect(base / 'conversation_summaries.db')) as db, db:
                db.execute('CREATE TABLE conversation_summaries (conversation_id TEXT, title TEXT, workspace_uris TEXT, status TEXT, last_modified_time TEXT, parent_conversation_id TEXT, nesting_depth INTEGER)')
                for conv, root in [('gem-kept', kept), ('gem-deleted', deleted)]:
                    (base / 'conversations' / (conv + '.db')).write_text('')
                    db.execute('INSERT INTO conversation_summaries VALUES (?,?,?,?,?,?,?)',
                               (conv, conv, json.dumps([root.as_uri()]), 'CASCADE_RUN_STATUS_IDLE', '2026-12-05T02:56:12Z', '', 0))
            found = [item['id'] for item in native.gemini_discover()]
        self.assertEqual(found, ['gem-kept'])

    def test_gemini_handoff_context_summarizes_the_desktop_conversation(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / 'antigravity'
            (base / 'conversations').mkdir(parents=True)
            native_path = base / 'conversations' / 'desk-1.db'
            native_path.write_text('')
            log_dir = base / 'brain' / 'desk-1' / '.system_generated' / 'logs'
            log_dir.mkdir(parents=True)
            rows = [
                {'step_index': 0, 'type': 'USER_INPUT', 'content': '<USER_REQUEST>\n先跑一遍基准\n</USER_REQUEST>'},
                {'step_index': 1, 'type': 'PLANNER_RESPONSE', 'content': '旧的结论'},
                {'step_index': 2, 'type': 'USER_INPUT', 'content': '<USER_REQUEST>\n结果怎么样\n</USER_REQUEST>'},
                {'step_index': 3, 'type': 'PLANNER_RESPONSE', 'tool_calls': [{'name': 'run_command', 'args': {'CommandLine': 'cat RESULTS.md'}}]},
                {'step_index': 4, 'type': 'PLANNER_RESPONSE', 'content': 'MatTools 准确率 61%'},
            ]
            (log_dir / 'transcript.jsonl').write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in rows) + '\n', encoding='utf-8')
            item = {'id': 'desk-1', 'native_id': 'desk-1', 'provider': 'gemini', 'title': 'MATARIA-GYM', 'native_path': str(native_path),
                    'messages': [{'id': 'j:user', 'role': 'user', 'text': '网页里失败的消息'},
                                 {'id': 'j:failed', 'role': 'system', 'text': 'AI 执行未成功', 'phase': 'turn_failed'}]}
            context = native.gemini_handoff_context(item)
            self.assertIn('MATARIA-GYM', context)
            self.assertIn(str(log_dir / 'transcript.jsonl'), context)
            self.assertIn('结果怎么样', context)
            self.assertIn('MatTools 准确率 61%', context)
            self.assertNotIn('旧的结论', context, 'only the latest turn is quoted; the file holds the rest')
            self.assertNotIn('网页里失败的消息', context, "the bridge's failed attempts are not part of the desktop conversation")

    def test_tail_native_claude_codex_and_gemini_incrementally(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            # 1. Claude JSONL incremental tail
            cpath = root / 'claude.jsonl'
            cpath.write_text(json.dumps({'uuid': 'u0', 'type': 'user', 'message': {'content': 'old'}}) + '\n', encoding='utf-8')
            citem = {'id': 'c1', 'native_id': 'c1', 'provider': 'claude', 'native_path': str(cpath)}
            cstate = {}
            self.assertEqual(native.tail_native(citem, cstate), ([], False))
            with cpath.open('a', encoding='utf-8') as handle:
                handle.write(json.dumps({'uuid': 'a1', 'type': 'assistant', 'message': {
                    'stop_reason': 'tool_use',
                    'content': [
                        {'type': 'text', 'text': 'Running check'},
                        {'type': 'tool_use', 'id': 't1', 'name': 'Bash', 'input': {'command': 'ls -la'}},
                    ],
                }}) + '\n')
            msgs, reset = native.tail_native(citem, cstate)
            self.assertFalse(reset)
            self.assertEqual([(m['role'], m['text']) for m in msgs], [('assistant', 'Running check'), ('command', '$ ls -la')])
            # Second poll with no new bytes returns empty.
            self.assertEqual(native.tail_native(citem, cstate), ([], False))

            # 2. Codex rollout incremental tail keeps deterministic line IDs
            xpath = root / 'rollout.jsonl'
            xpath.write_text(json.dumps({'type': 'event_msg', 'payload': {'type': 'user_message', 'message': 'hi'}}) + '\n', encoding='utf-8')
            xitem = {'id': 'x1', 'native_id': 'x1', 'provider': 'codex', 'native_path': str(xpath)}
            xstate = {}
            self.assertEqual(native.tail_native(xitem, xstate), ([], False))
            with xpath.open('a', encoding='utf-8') as handle:
                handle.write(json.dumps({'type': 'response_item', 'payload': {'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': 'live reply'}]}}) + '\n')
            xmsgs, xreset = native.tail_native(xitem, xstate)
            self.assertFalse(xreset)
            self.assertEqual(xmsgs[0]['id'], 'x1:line:1')
            self.assertEqual(xmsgs[0]['text'], 'live reply')
            # Truncation triggers refresh signal
            xpath.write_text('', encoding='utf-8')
            self.assertEqual(native.tail_native(xitem, xstate), ([], True))

            # 3. Gemini Antigravity transcript incremental tail
            conv_dir = root / 'conversations'
            conv_dir.mkdir()
            gpath = conv_dir / 'g1.db'
            gpath.write_text('')
            glog = root / 'brain' / 'g1' / '.system_generated' / 'logs'
            glog.mkdir(parents=True)
            tpath = glog / 'transcript.jsonl'
            tpath.write_text(json.dumps({'step_index': 0, 'type': 'USER_INPUT', 'content': '<USER_REQUEST>\nhi\n</USER_REQUEST>'}) + '\n', encoding='utf-8')
            gitem = {'id': 'g1', 'native_id': 'g1', 'provider': 'gemini', 'native_path': str(gpath)}
            gstate = {}
            self.assertEqual(native.tail_native(gitem, gstate), ([], False))
            with tpath.open('a', encoding='utf-8') as handle:
                handle.write(json.dumps({'step_index': 1, 'type': 'PLANNER_RESPONSE', 'content': '实时回复'}) + '\n')
            gmsgs, greset = native.tail_native(gitem, gstate)
            self.assertFalse(greset)
            self.assertEqual([(m['id'], m['role'], m['text']) for m in gmsgs], [('g1:step:1', 'assistant', '实时回复')])


if __name__ == '__main__':
    unittest.main()
