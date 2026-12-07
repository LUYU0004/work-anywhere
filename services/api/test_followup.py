import hashlib
import io
import json
import tempfile
import threading
import unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import followup
from followup import (DoneStore, Followups, JudgeClient, JudgeError, JudgementStore, load_config,
                      turn_inputs)

THREAD = "11111111-2222-3333-4444-555555555555"
OTHER = "99999999-2222-3333-4444-555555555555"
NOW = 1_800_000_000.0
MACHINE = {"id": "217", "base": "http://127.0.0.1:18997", "token_file": Path("/nonexistent")}


class FakeJev(BaseHTTPRequestHandler):
    answer = {"answers": {"kind": {"choice": "question", "probabilities": {"question": 0.9, "done": 0.1}}}}
    status = 200
    seen = []

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        type(self).seen.append({"path": self.path, "auth": self.headers.get("Authorization"),
                                "type": self.headers.get("Content-Type"), "body": json.loads(body)})
        data = json.dumps(type(self).answer).encode()
        self.send_response(type(self).status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class ClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeJev)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = "http://127.0.0.1:%d/" % cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        FakeJev.seen, FakeJev.status = [], 200
        FakeJev.answer = {"answers": {"kind": {"choice": "question", "probabilities": {"question": 0.9, "done": 0.1}}}}
        self.client = JudgeClient(self.base, "sk-test", "jev-1.14.0")

    def test_request_has_only_model_state_and_questions(self):
        self.assertEqual(self.client.judge("部署吗？", "要我部署吗？"), ("question", {"question": 0.9, "done": 0.1}))
        [request] = FakeJev.seen
        self.assertEqual(request["path"], "/v1/systemone")
        self.assertEqual(request["auth"], "Bearer sk-test")
        self.assertEqual(request["type"], "application/json")
        body = request["body"]
        self.assertEqual(sorted(body), ["model", "questions", "state"])
        self.assertEqual(body["model"], "jev-1.14.0")
        self.assertEqual(body["state"], {"last_user_message": "部署吗？", "assistant_final_reply": "要我部署吗？"})
        kind = body["questions"]["kind"]
        self.assertEqual(list(body["questions"]), ["kind"])
        self.assertEqual(kind["type"], "choice")
        self.assertEqual(kind["instructions"], "这一轮助手回复结束时处于哪种状态？")
        self.assertEqual(list(kind["criteria"]), ["question", "confirm", "blocked", "unfinished", "done"])
        self.assertIn("部署", kind["criteria"]["confirm"])

    def test_every_kind_is_accepted(self):
        for kind in ("question", "confirm", "blocked", "unfinished", "done"):
            FakeJev.answer = {"answers": {"kind": {"choice": kind}}}
            self.assertEqual(self.client.judge("u", "r"), (kind, {}))

    def test_bad_answers_and_http_errors_raise(self):
        for answer in ({}, {"answers": {}}, {"answers": {"kind": {"choice": "maybe"}}}, {"answers": {"kind": "done"}}, []):
            FakeJev.answer = answer
            with self.assertRaises(JudgeError, msg=answer):
                self.client.judge("u", "r")
        FakeJev.answer, FakeJev.status = {"answers": {"kind": {"choice": "done"}}}, 500
        with self.assertRaises(JudgeError):
            self.client.judge("u", "r")
        with self.assertRaises(JudgeError):
            JudgeClient("http://127.0.0.1:1", "sk-test").judge("u", "r")

    def test_errors_never_carry_the_key(self):
        FakeJev.status = 401
        try:
            JudgeClient(self.base, "sk-secret-value").judge("u", "r")
        except JudgeError as error:
            self.assertNotIn("sk-secret-value", str(error) + repr(error))


def user(text, **extra):
    return {"id": "u" + str(len(text)), "role": "user", "text": text, **extra}


def reply(text, phase="final_answer", **extra):
    return {"id": "a" + str(len(text)), "role": "assistant", "phase": phase, "text": text, **extra}


def command(text):
    return {"id": "c", "role": "command", "phase": "command", "text": text}


def ending(phase):
    return {"id": "e", "role": "system", "phase": phase, "text": "本轮"}


class InputTests(unittest.TestCase):
    def test_last_user_message_and_the_reply_after_it(self):
        messages = [user("旧问题"), reply("旧回答"), user("新问题"), reply("我先看看", "commentary"), command("$ ls"),
                    reply("做完了"), ending("turn_completed")]
        self.assertEqual(turn_inputs(messages), {"user": "新问题", "reply": "做完了"})

    def test_final_answer_is_preferred_over_later_commentary(self):
        messages = [user("问"), reply("最终回答"), reply("补充说明", "commentary")]
        self.assertEqual(turn_inputs(messages)["reply"], "最终回答")
        messages = [user("问"), reply("说明一", "commentary"), reply("说明二", None)]
        self.assertEqual(turn_inputs(messages)["reply"], "说明二")

    def test_failed_and_stopped_turns_need_no_model(self):
        self.assertEqual(turn_inputs([user("问"), reply("开始", "commentary"), ending("turn_failed")]),
                         {"kind": "blocked", "turn": "e", "user": "问"})
        self.assertEqual(turn_inputs([user("问"), ending("turn_interrupted")])["kind"], "done")
        self.assertEqual(turn_inputs([user("问"), reply("答"), ending("turn_failed"), {"id": "n", "role": "system", "text": "提示"}])["kind"],
                         "blocked")
        # An earlier turn's failure does not count for the latest turn.
        self.assertEqual(turn_inputs([user("问"), ending("turn_failed"), user("再问"), reply("好了")]),
                         {"user": "再问", "reply": "好了"})

    def test_no_reply_means_nothing_to_judge(self):
        for messages in ([], [user("问")], [user("问"), command("$ ls")], [user("问"), reply("  ")],
                         [reply("答"), user("问")], [None, "x", {"role": "assistant"}]):
            self.assertIsNone(turn_inputs(messages), messages)

    def test_reply_without_a_user_message_in_reach(self):
        self.assertEqual(turn_inputs([reply("答")]), {"user": "", "reply": "答"})

    def test_lengths_are_capped(self):
        long_user, long_reply = "头" + "u" * 3000, "r" * 5000 + "尾"
        inputs = turn_inputs([user(long_user), reply(long_reply)])
        self.assertEqual(inputs["user"], long_user[:2000])
        self.assertEqual(inputs["reply"], long_reply[-4000:])

    def test_question_forms_are_part_of_the_reply(self):
        form = reply("", questions=[{"question": "用哪个方案？", "options": [{"label": "A"}, "B"]}, {"title": "名字"}])
        self.assertEqual(turn_inputs([user("问"), form])["reply"], "用哪个方案？\nA / B\n名字")


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name) / "followups"
        self.now = NOW

    def test_judgements_persist_and_expire_after_30_days(self):
        store = JudgementStore(self.directory, lambda: self.now)
        store.put("a", {"rev": "r1", "kind": "question", "at": self.now - 29 * 86400, "updated": "1"})
        store.put("b", {"rev": "r2", "kind": "done", "at": self.now - 31 * 86400, "updated": "2"})
        self.assertEqual(JudgementStore(self.directory, lambda: self.now).get("a")["kind"], "question")
        self.assertIsNone(JudgementStore(self.directory, lambda: self.now).get("b"))
        self.now += 2 * 86400
        self.assertIsNone(JudgementStore(self.directory, lambda: self.now).get("a"))

    def test_damaged_judgement_file_reads_as_empty(self):
        self.directory.mkdir()
        for content in ("{", "[]", '{"a": 1}', "\xff"):
            (self.directory / "judgements.json").write_text(content, encoding="utf-8")
            self.assertIsNone(JudgementStore(self.directory, lambda: self.now).get("a"))

    def test_done_is_per_login(self):
        store = DoneStore(self.directory)
        self.assertEqual(store.get("alice"), {})
        self.assertEqual(store.set("alice", "217/" + THREAD, "r1"), {"217/" + THREAD: "r1"})
        store.set("张三", "218/" + THREAD, "r9")
        self.assertEqual(DoneStore(self.directory).get("alice"), {"217/" + THREAD: "r1"})
        self.assertEqual(DoneStore(self.directory).get("张三"), {"218/" + THREAD: "r9"})
        name = hashlib.sha256("张三".encode("utf-8")).hexdigest()[:32] + ".json"
        self.assertTrue((self.directory / name).is_file())

    @mock.patch.object(followup, "MAX_DONE", 10)
    def test_done_keeps_the_newest_entries(self):
        store = DoneStore(self.directory)
        for n in range(followup.MAX_DONE + 5):
            store.set("alice", f"217/{n}", "r")
        done = store.get("alice")
        self.assertEqual(len(done), followup.MAX_DONE)
        self.assertNotIn("217/0", done)
        self.assertIn(f"217/{followup.MAX_DONE + 4}", done)
        store.set("alice", "217/5", "r2")  # updating moves it to the newest end
        self.assertEqual(list(store.get("alice"))[-1], "217/5")

    def test_concurrent_done_writes_are_all_kept(self):
        store = DoneStore(self.directory)
        threads = [threading.Thread(target=store.set, args=("alice", f"217/{n}", "r")) for n in range(40)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(DoneStore(self.directory).get("alice")), 40)
        self.assertEqual([p.suffix for p in self.directory.iterdir()], [".json"])

    def test_damaged_done_files_read_as_empty(self):
        store = DoneStore(self.directory)
        store.set("alice", "x", "r")
        for content in ("{", "[]", '{"done": []}', '{"done": {"x": 1}}'):
            store.path("alice").write_text(content, encoding="utf-8")
            self.assertEqual(store.get("alice"), {})


class FakeJudge:
    def __init__(self, kind="question"):
        self.kind, self.calls, self.fail = kind, [], False

    def judge(self, last_user, final_reply):
        self.calls.append((last_user, final_reply))
        if self.fail:
            raise JudgeError("down")
        return self.kind, {self.kind: 0.9}


class FakeBridge:
    def __init__(self):
        self.messages = {THREAD: [user("能部署吗？"), reply("要我现在部署吗？")]}
        self.code, self.calls = 200, []

    def __call__(self, machine, path):
        self.calls.append((machine["id"], path))
        thread_id = path.split("/")[2].split("?")[0]
        return self.code, {"messages": self.messages.get(thread_id, []), "next_cursor": None}


def listing(*threads):
    return {"projects": [{"id": "p1", "threads": [dict(t) for t in threads]}]}


def thread(thread_id=THREAD, updated=NOW - 60, status="idle"):
    return {"id": thread_id, "title": "T", "updated_at": updated, "status": {"type": status}}


class FollowupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = NOW
        self.judge, self.bridge = FakeJudge(), FakeBridge()
        self.followups = Followups(Path(self.tmp.name), self.judge, self.bridge, clock=lambda: self.now, start=False)
        self.log = io.StringIO()
        patcher = mock.patch.object(followup.sys, "stderr", self.log)
        patcher.start()
        self.addCleanup(patcher.stop)

    def annotate(self, *threads, user="alice", machine=MACHINE):
        data = listing(*(threads or (thread(),)))
        self.followups.annotate(user, machine, data)
        return [t.get("followup") for t in data["projects"][0]["threads"]]

    def test_judges_in_the_background_then_lists(self):
        self.assertEqual(self.annotate(), [None])
        self.assertEqual(self.judge.calls, [])
        self.followups.drain()
        self.assertEqual(self.judge.calls, [("能部署吗？", "要我现在部署吗？")])
        self.assertEqual(self.bridge.calls, [("217", f"/threads/{THREAD}?limit=20")])
        [shown] = self.annotate()
        self.assertEqual(shown["kind"], "question")
        self.assertIsInstance(shown["rev"], str)
        self.followups.drain()
        self.assertEqual(len(self.judge.calls), 1)

    def test_only_the_four_kinds_that_need_the_user_are_listed(self):
        for kind in ("question", "confirm", "blocked", "unfinished", "done"):
            self.judge.kind = kind
            self.bridge.messages[THREAD] = [user("问"), reply("回答：" + kind)]
            self.now += 1
            self.annotate(thread(updated=self.now))
            self.followups.drain()
            shown = self.annotate(thread(updated=self.now))[0]
            self.assertEqual(shown and shown["kind"], None if kind == "done" else kind)

    def test_failed_and_stopped_turns_skip_the_model(self):
        self.bridge.messages[THREAD] = [user("问"), ending("turn_failed")]
        self.annotate()
        self.followups.drain()
        self.assertEqual(self.annotate()[0]["kind"], "blocked")
        self.bridge.messages[THREAD] = [user("问"), ending("turn_interrupted")]
        self.annotate(thread(updated=NOW))
        self.followups.drain()
        self.assertEqual(self.annotate(thread(updated=NOW)), [None])
        self.assertEqual(self.judge.calls, [])

    def test_a_turn_without_reply_is_not_fetched_again_until_it_changes(self):
        self.bridge.messages[THREAD] = [user("问")]
        self.annotate()
        self.followups.drain()
        self.assertEqual(self.annotate(), [None])
        self.followups.drain()
        self.assertEqual(len(self.bridge.calls), 1)
        self.bridge.messages[THREAD] = [user("问"), reply("要继续吗？")]
        self.annotate(thread(updated=NOW))
        self.followups.drain()
        self.assertEqual(self.annotate(thread(updated=NOW))[0]["kind"], "question")

    def test_running_old_and_odd_threads_are_skipped(self):
        shown = self.annotate(thread(status="active"), thread(OTHER, updated=NOW - 8 * 86400),
                              {"id": "../x", "status": {"type": "idle"}, "updated_at": NOW},
                              {"id": THREAD[:-1] + "0", "status": {"type": "idle"}, "updated_at": "never"})
        self.assertEqual(shown[:4], [None] * 4)
        self.followups.drain()
        self.assertEqual(self.bridge.calls, [])

    def test_timestamps_in_milliseconds_and_iso_count(self):
        self.annotate(thread(updated=int((NOW - 60) * 1000)), thread(OTHER, updated="2027-01-15T07:59:00Z"))
        self.followups.drain()
        self.assertEqual(len(self.bridge.calls), 2)

    def test_same_session_is_queued_once(self):
        for _ in range(3):
            self.annotate()
        self.annotate(thread(updated=NOW - 30))
        self.followups.drain()
        self.assertEqual(len(self.bridge.calls), 1)
        # The newest listing's timestamp is the one recorded.
        self.assertEqual(self.annotate(thread(updated=NOW - 30))[0]["kind"], "question")

    def test_queue_is_bounded(self):
        threads = [thread("%08d-2222-3333-4444-555555555555" % n) for n in range(followup.QUEUE_LIMIT + 10)]
        self.annotate(*threads)
        self.followups.drain()
        self.assertEqual(len(self.bridge.calls), followup.QUEUE_LIMIT)
        self.annotate(*threads)
        self.followups.drain()
        self.assertEqual(len(self.bridge.calls), followup.QUEUE_LIMIT + 10)

    def test_newest_sessions_are_judged_first(self):
        self.annotate(thread(OTHER, updated=NOW - 600), thread(updated=NOW - 60))
        self.followups.drain()
        self.assertEqual([path.split("/")[2][:8] for _, path in self.bridge.calls], [THREAD[:8], OTHER[:8]])

    def test_failures_wait_ten_minutes(self):
        for broken in ("bridge", "judge"):
            self.bridge.code, self.judge.fail = (503, False) if broken == "bridge" else (200, True)
            calls = len(self.bridge.calls)
            self.annotate()
            self.followups.drain()
            self.assertEqual(len(self.bridge.calls), calls + 1)
            self.now += 599
            self.annotate()
            self.followups.drain()
            self.assertEqual(len(self.bridge.calls), calls + 1, broken)
            self.now += 2
            self.bridge.code, self.judge.fail = 200, False
            self.annotate()
            self.followups.drain()
            self.assertEqual(len(self.bridge.calls), calls + 2, broken)
            self.assertEqual(self.annotate()[0]["kind"], "question")
            self.followups.judgements.records.clear()

    def test_bridge_exceptions_count_as_failures(self):
        def broken(machine, path):
            raise OSError("gone")
        self.followups.fetch = broken
        self.annotate()
        self.followups.drain()
        self.assertEqual(self.annotate(), [None])
        self.assertEqual(self.log.getvalue(), f"followup: {THREAD}: OSError: gone\n")

    def test_an_earlier_page_is_read_when_the_user_message_is_out_of_reach(self):
        pages = {None: ([reply("最后的回答")], "40"), "40": ([command("$ ls")] * 3, "20"), "20": ([user("最早的问题")], None)}

        def paged(machine, path):
            cursor = path.split("cursor=")[1] if "cursor=" in path else None
            self.bridge.calls.append(path)
            messages, next_cursor = pages[cursor]
            return 200, {"messages": messages, "next_cursor": next_cursor}
        self.followups.fetch = paged
        self.annotate()
        self.followups.drain()
        self.assertEqual(self.bridge.calls, [f"/threads/{THREAD}?limit=20", f"/threads/{THREAD}?limit=20&cursor=40",
                                             f"/threads/{THREAD}?limit=20&cursor=20"])
        self.assertEqual(self.judge.calls, [("最早的问题", "最后的回答")])

    def test_done_hides_until_the_turn_changes(self):
        self.annotate()
        self.followups.drain()
        rev = self.annotate()[0]["rev"]
        self.followups.mark_done("alice", "217", THREAD, rev)
        self.assertEqual(self.annotate(), [None])
        self.assertEqual(self.annotate(user="bob")[0]["rev"], rev)
        self.assertEqual(self.annotate(machine={**MACHINE, "id": "218"})[0]["rev"], rev)
        # A timestamp change alone (a rename, say) re-reads the turn without asking jev again; 完成 still holds.
        self.annotate(thread(updated=NOW))
        self.followups.drain()
        self.assertEqual(len(self.judge.calls), 1)
        self.assertEqual(self.annotate(thread(updated=NOW)), [None])
        # A new turn is judged again and shows again.
        self.bridge.messages[THREAD] = [user("能部署吗？"), reply("部署失败，请检查密钥。")]
        self.judge.kind = "blocked"
        self.annotate(thread(updated=NOW + 5))
        self.followups.drain()
        shown = self.annotate(thread(updated=NOW + 5))[0]
        self.assertEqual(shown["kind"], "blocked")
        self.assertNotEqual(shown["rev"], rev)

    def test_done_on_one_failure_does_not_hide_the_next(self):
        self.bridge.messages[THREAD] = [user("问"), {**ending("turn_failed"), "id": "job1:end"}]
        self.annotate()
        self.followups.drain()
        first = self.annotate()[0]
        self.followups.mark_done("alice", "217", THREAD, first["rev"])
        self.assertEqual(self.annotate(), [None])
        self.bridge.messages[THREAD] = [user("问"), {**ending("turn_failed"), "id": "job1:end"},
                                        user("问"), {**ending("turn_failed"), "id": "job2:end"}]
        self.annotate(thread(updated=NOW))
        self.followups.drain()
        second = self.annotate(thread(updated=NOW))[0]
        self.assertEqual(second["kind"], "blocked")
        self.assertNotEqual(second["rev"], first["rev"])

    def test_judgements_are_kept_per_bridge(self):
        self.annotate()
        self.followups.drain()
        self.assertEqual(self.annotate(machine={**MACHINE, "base": "http://127.0.0.1:18998"}), [None])
        self.followups.drain()
        self.assertEqual(len(self.bridge.calls), 2)

    def test_worker_thread(self):
        followups = Followups(Path(self.tmp.name) / "live", self.judge, self.bridge)
        self.addCleanup(followups.stop)
        data = listing(thread())
        followups.annotate("alice", MACHINE, data)
        for _ in range(200):
            data = listing(thread())
            followups.annotate("alice", MACHINE, data)
            if data["projects"][0]["threads"][0].get("followup"):
                break
            threading.Event().wait(0.02)
        self.assertEqual(data["projects"][0]["threads"][0]["followup"]["kind"], "question")

    def test_odd_listings_are_left_alone(self):
        for data in ({}, {"projects": None}, {"projects": ["x", {"threads": None}, {"threads": ["y"]}]}):
            self.followups.annotate("alice", MACHINE, data)
        self.followups.drain()
        self.assertEqual(self.bridge.calls, [])


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "judge.json"

    def test_missing_or_bad_config_turns_the_feature_off(self):
        self.assertIsNone(load_config(self.path))
        self.assertIsNone(Followups.from_config(self.path, Path(self.tmp.name) / "f", FakeBridge()))
        for content in ("{", "[]", '{"base_url": "https://x"}', '{"api_key": "k"}', '{"base_url": 1, "api_key": "k"}'):
            self.path.write_text(content, encoding="utf-8")
            self.assertIsNone(load_config(self.path), content)
        self.assertFalse((Path(self.tmp.name) / "f").exists())

    def test_a_config_that_cannot_be_used_is_reported(self):
        log = io.StringIO()
        with mock.patch.object(followup.sys, "stderr", log):
            self.assertIsNone(Followups.from_config(self.path, Path(self.tmp.name) / "f", FakeBridge()))
            self.assertEqual(log.getvalue(), "", "no config is the normal way to leave it off")
            self.path.write_text('{"base_url": "https://jev.example"}', encoding="utf-8")
            self.assertIsNone(Followups.from_config(self.path, Path(self.tmp.name) / "f", FakeBridge()))
        self.assertEqual(log.getvalue(), f"followup: {self.path} is unreadable or incomplete; the judgement stays off\n")

    def test_config_starts_the_feature(self):
        self.path.write_text(json.dumps({"base_url": "https://jev.example", "api_key": "k"}), encoding="utf-8")
        self.assertEqual(load_config(self.path), {"base_url": "https://jev.example", "api_key": "k", "model": "jev-1.14.0"})
        followups = Followups.from_config(self.path, Path(self.tmp.name) / "f", FakeBridge())
        self.addCleanup(followups.stop)
        self.assertIsInstance(followups.judge, JudgeClient)
        self.assertEqual(followups.judge.url, "https://jev.example/v1/systemone")


if __name__ == "__main__":
    unittest.main()
