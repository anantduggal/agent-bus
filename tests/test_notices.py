"""The board and the notices of a change are saved in one step, so a command that is stopped after it loses none of them."""
import json
import os
import runpy
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from harness import TOOL, Bus

LOAD = ("import importlib.machinery, importlib.util, os, sys; l = importlib.machinery.SourceFileLoader('bus', sys.argv[1]); "
        "m = importlib.util.module_from_spec(importlib.util.spec_from_loader('bus', l)); l.exec_module(m); sys.argv = sys.argv[1:]; ")
STOPPED = {
    "before the first": "m.deliver = lambda *a, **k: os._exit(9); ",
    "between two": "real, n = m.deliver, []; m.deliver = lambda *a, **k: os._exit(9) if n else (n.append(1), real(*a, **k))[1]; ",
    "after the last": "m.strike_out = lambda told: told and os._exit(9); ",
}


class NoticeRange(unittest.TestCase):
    """Exercise the same pending notice through the sender and through crash recovery."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        with patch.dict(os.environ, HOME=d.name, AGENT_BUS_ROOT=d.name):
            self.bus = runpy.run_path(str(TOOL))
        self.inbox = self.bus["agent_dir"]("a") / "inbox.jsonl"
        self.mark = "a" * 12
        old = {"text": "old mail", "ts": "2000-01-01T00:00:00Z"}
        self.inbox.write_text((json.dumps(old) + "\n") * 99 + json.dumps({**old, "once": self.mark}) + "\n")
        self.bus["set_cursor"]("a", 100)
        self.bus["unread"]("a")  # record the read position

    def save(self):
        msg = dict(to="a", sender="b", text="news", topic="T1", bell=False)
        with self.bus["board_change"]() as board:
            notice, = self.bus["keep_notices"](board, [msg], "run")
            board["to_tell"][0]["at"] -= self.bus["TELL_REST_S"] + 1
        return notice

    def test_no_search_before_the_notice_was_saved(self):
        # Reuse an old mark. Searching before the save would hide the new delivery.
        with patch("secrets.token_hex", return_value=self.mark):
            notice = self.save()
        self.assertIn("sent #101", self.bus["deliver"](**notice))
        self.bus["tell_rest"]()
        self.assertEqual(len(self.inbox.read_text().splitlines()), 101)
        self.assertNotIn("to_tell", self.bus["board_load"]())

    def test_recovery_before_the_sender_also_starts_at_the_saved_position(self):
        with patch("secrets.token_hex", return_value=self.mark):
            notice = self.save()
        self.bus["tell_rest"]()
        self.assertIn("has it already", self.bus["deliver"](**notice))
        self.assertEqual(len(self.inbox.read_text().splitlines()), 101)

    def test_replacing_the_inbox_can_move_a_delivered_notice_earlier(self):
        notice = self.save()
        self.bus["deliver"](**notice)
        old = self.inbox.with_suffix(".old")
        self.inbox.rename(old)
        rows = old.read_bytes().splitlines(keepends=True)
        # Keep the old offset on a line boundary, so only the file identity gives away the move.
        self.inbox.write_bytes(rows[-1] + b"\n" * (len(b"".join(rows[:-1])) - len(rows[-1])))
        self.bus["tell_rest"]()
        self.assertEqual(self.inbox.read_bytes().count(notice["once"].encode()), 1)
        self.assertNotIn("to_tell", self.bus["board_load"]())

    def test_tidying_during_recovery_keeps_the_number_and_one_copy(self):
        notice = self.save()
        self.bus["deliver"](**notice)
        self.bus["tidy"]("a")
        self.assertTrue(self.inbox.read_bytes().startswith(b"# the first 100 "))
        self.bus["tell_rest"]()
        self.assertEqual([(n, row["text"]) for n, row in self.bus["inbox_after"]("a", 100)], [(101, "news")])

    def test_recovery_of_an_older_notice_without_a_position(self):
        notice = self.save()
        self.bus["deliver"](**notice)
        with self.bus["board_change"]() as board:
            board["to_tell"][0].pop("position", None)
        self.bus["tell_rest"]()
        self.assertEqual(len(self.bus["unread"]("a")), 1)
        self.assertNotIn("to_tell", self.bus["board_load"]())

    def test_the_sender_and_recovery_can_deliver_together(self):
        notice = self.save()
        with ThreadPoolExecutor(max_workers=1) as pool:
            recovery = pool.submit(self.bus["tell_rest"])
            self.bus["deliver"](**notice)
            recovery.result()
        self.assertEqual(len(self.bus["unread"]("a")), 1)
        self.assertNotIn("to_tell", self.bus["board_load"]())

    def test_a_read_that_passes_the_notice_does_not_hide_its_mark(self):
        notice = self.save()
        self.bus["deliver"](**notice)
        self.bus["set_cursor"]("a", 101)
        self.bus["tell_rest"]()
        self.assertEqual(self.bus["unread"]("a"), [])
        self.assertNotIn("to_tell", self.bus["board_load"]())

    def test_a_handover_can_match_a_message_before_the_read_position(self):
        self.assertEqual(self.bus["append_message"]("a", {"text": "again"}, self.mark), 0)


class Notices(Bus):
    def setUp(self):
        super().setUp()
        self.cfg["agents"]["c"] = {"pane": None}
        self.save()
        self.ok("task", "add", "--owner", "a", "--from", "boss", "--pri", "P1", "--no-bell", "x")
        self.ok("task", "add", "--owner", "c", "--from", "boss", "--pri", "P1", "--no-bell", "--after", "T1", "y")
        self.before = {name: len(self.inbox(name)) for name in ("boss", "c")}

    def stop(self, how, *args):
        r = subprocess.run([sys.executable, "-B", "-c", LOAD + how + "m.main()", str(self.tool), *args], capture_output=True, text=True, env=self.env)
        self.assertEqual(r.returncode, 9, r.stderr)

    def left(self, **changes):
        """Change what a command left on the board."""
        board = self.root / "board.json"
        text = json.loads(board.read_text())
        for m in text["to_tell"]:
            m.update(changes)
        board.write_text(json.dumps(text))

    def told(self):
        return {name: [r["text"] for r in self.inbox(name)[n:]] for name, n in self.before.items()}

    def finish(self, *command):
        for how in STOPPED.values():
            self.stop(how, "task", "update", "T1", "--from", "a", "--status", "done")
            for _ in range(2):
                self.ok(*command)
            told = self.told()
            self.assertEqual([len(x) for x in told.values()], [1, 1], how)
            self.assertIn("task T1 done", told["boss"][0])
            self.assertIn("Open now: your T2", told["c"][0])
            self.assertNotIn("to_tell", json.loads((self.root / "board.json").read_text()))
            self.ok("task", "update", "T1", "--from", "a", "--status", "doing")
            self.ok("task", "update", "T2", "--from", "c", "--after", "T1")
            self.before = {name: len(self.inbox(name)) for name in self.before}

    def test_the_next_look_tells_what_a_stopped_command_did_not(self):
        self.finish("read", "--me", "b")

    def test_the_next_change_of_the_board_tells_it_too(self):
        self.finish("task", "update", "T2", "--from", "c", "--note", "n")

    def test_and_so_does_the_pinger_also_without_herdr(self):
        self.finish("ping", "--to", "b")
        self.state["herdr_exit"] = 1
        self.save()
        self.finish("ping", "--to", "b")

    def test_and_so_does_a_wait_that_is_running(self):
        """An agent that only waits runs no other command."""
        self.ok("read", "--me", "c")
        p = subprocess.Popen([sys.executable, str(self.tool), "wait", "--me", "c"], env=self.env, stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        self.assertTrue(self.wait_for((self.root / "c/wait.lock").exists))
        self.stop(next(iter(STOPPED.values())), "task", "update", "T1", "--from", "a", "--status", "done")
        self.assertIn("1 unread for c from a", p.communicate(timeout=60)[0])
        self.assertIn("Open now: your T2", self.told()["c"][0])

    def test_and_the_look_of_a_lead(self):
        self.ok("join", "c", "--leads", "g")
        self.finish("read", "--group", "g", "--me", "c")

    def test_old_news_comes_before_new(self):
        self.stop(STOPPED["before the first"], "task", "update", "T1", "--from", "a", "--status", "done")
        self.ok("task", "update", "T1", "--from", "a", "--status", "doing")
        self.assertRegex(" | ".join(self.told()["c"]), r"^task T1 done\. Open now: your T2 \| task T1 doing again")

    def test_old_news_comes_before_an_answer_too(self):
        self.ok("ask", "--to", "b", "--from", "c", "which one?")
        self.stop(STOPPED["before the first"], "task", "update", "T1", "--from", "a", "--status", "done")
        self.ok("answer", "Q1", "--from", "b", "this one")
        self.assertRegex(" | ".join(self.told()["c"]), r"^task T1 done\. Open now: your T2 \| answer to your question Q1")

    def test_stopped_before_the_bell_it_rings_later(self):
        self.ok("task", "add", "--owner", "boss", "--from", "a", "--pri", "P1", "--no-bell", "z")
        self.stop("m.ring = lambda *a, **k: os._exit(9); ", "task", "update", "T3", "--from", "boss", "--status", "done")
        self.assertEqual((len(self.inbox("a")), self.bells()), (2, []))
        (self.root / "a/last_notice").unlink()
        for _ in range(2):
            self.ok("read", "--me", "b")
        self.assertEqual((len(self.inbox("a")), len(self.bells())), (2, 1))

    def test_who_is_not_in_the_config_is_told_too(self):
        self.ok("task", "add", "--owner", "a", "--from", "guest", "--pri", "P1", "--no-bell", "z")
        self.stop(STOPPED["before the first"], "task", "update", "T3", "--from", "a", "--status", "done")
        self.ok("read", "--me", "b")
        self.assertEqual([r["text"] for r in self.inbox("guest")], ["task T3 done"])

    def test_a_dry_run_tells_nothing(self):
        self.stop(STOPPED["before the first"], "task", "update", "T1", "--from", "a", "--status", "done")
        before = self.files()
        self.ok("ping", "--to", "b", "--dry-run")
        self.assertEqual(self.files(), before)

    def test_a_command_that_is_still_at_it_is_left_alone(self):
        self.stop(STOPPED["before the first"], "task", "update", "T1", "--from", "a", "--status", "done")
        for process in (os.getpid(), 1, "x", None, 10**400):  # a command that runs, one of somebody else, and what a sandbox may write
            self.left(pid=process)
            self.ok("read", "--me", "b")
            self.assertEqual(self.told(), {"boss": [], "c": []})
        self.left(at=time.time() - 100)
        self.ok("read", "--me", "b")
        self.assertEqual([len(x) for x in self.told().values()], [1, 1], "after a minute it counts as stopped")

    def test_a_slow_command_does_not_repeat_what_another_told_for_it(self):
        self.stop("real = m.deliver\ndef slow(*a, **k):\n    real(*a, **k); real(*a, **k)\nm.deliver = slow\nm.strike_out = lambda told: told and os._exit(9)\n",
                  "task", "update", "T1", "--from", "a", "--status", "done")
        self.assertEqual([len(x) for x in self.told().values()], [1, 1])

    def test_a_damaged_inbox_keeps_nobody_behind_it_waiting_and_is_told_later(self):
        inbox = self.root / "boss/inbox.jsonl"
        for stopped in (True, False):
            with self.subTest(stopped=stopped):
                inbox.mkdir(parents=True)
                done = ("task", "update", "T1", "--from", "a", "--status", "done")
                if stopped:
                    self.stop(STOPPED["before the first"], *done)
                    self.ok("read", "--me", "b")
                else:
                    self.assertIn("FAILED for boss", self.run_bus(*done).stderr)
                self.assertEqual(len(self.inbox("c")), self.before["c"] + 1)
                inbox.rmdir()
                self.ok("read", "--me", "b")
                self.assertEqual([len(x) for x in self.told().values()], [1, 1])
                self.doCleanups()
                self.setUp()
                inbox = self.root / "boss/inbox.jsonl"

    def test_planted_notices_stop_nothing(self):
        good = {"to": "c", "sender": "x", "text": "planted", "topic": "", "says": "", "run": "", "urgent": False, "bell": False, "once": "0" * 12, "at": time.time() - 100}
        path = self.root / "board.json"
        clean = json.loads(path.read_text())
        rows = [7, None, {}, {"to": []}, {**good, "at": "x"}, {**good, "at": 1e999}, {**good, "at": 10**400}, {**good, "to": "../out"},
                {**good, "text": 7}, {**good, "once": "x"}, {**good, "once": "1" * 12, "at": 1.0}, good]
        for planted in (7, {"a": 1}, rows, rows):
            path.write_text(json.dumps({**clean, "to_tell": planted}))
            self.ok("read", "--me", "b")
            self.ok("task", "update", "T1", "--from", "a", "--note", "n")
        self.assertEqual(self.told(), {"boss": [], "c": ["planted"]}, "one of them is a notice of the right form, less than a week old")
        self.assertFalse((self.root.parent / "out").exists())
