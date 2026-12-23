"""A quiet receipt remains in the inbox without starting another turn."""
import contextlib
import io
import json
import os
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness import TOOL


class Quiet(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        env = patch.dict(os.environ, {"HOME": d.name, "AGENT_BUS_ROOT": d.name, "PATH": ""}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        cfg = {"agents": {"a": {"pane": "w1:p1"}, "b": {"pane": None}, "c": {"pane": None}}, "groups": {"both": ["a", "b"]}}
        (Path(d.name) / "config.json").write_text(json.dumps(cfg))
        self.bus = runpy.run_path(str(TOOL))
        self.parser = self.bus["build_parser"]()
        self.bells = []
        def ring_pane(name, pane, text):
            self.bells.append(text)
            return "", "bell rung"
        local = patch.dict(self.bus["cmd_wait"].__globals__, herdr_agents=lambda: {}, ring_pane=ring_pane, defer_bell=self.fail)
        local.start()
        self.addCleanup(local.stop)

    def command(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            parsed = self.parser.parse_args(args)
            parsed.run(parsed)
        return out.getvalue()

    def test_a_quiet_receipt_waits_for_the_next_question(self):
        self.command("send", "--to", "b", "--from", "a", "--no-bell", "received")
        self.assertIn("1 unread", self.command("peek", "--me", "b"))
        # Deliver the real question on the first idle poll. No wall-clock race.
        polls = []
        def sleep(seconds):
            polls.append(seconds)
            self.assertLessEqual(len(polls), 2)
            if seconds == 1:
                self.command("ask", "--to", "b", "--from", "c", "which file?")
        with patch("time.sleep", sleep):
            self.assertIn("2 unread for b from a, c", self.command("wait", "--me", "b"))
        self.assertEqual(polls, [1, self.bus["QUEUE_LOOK_S"]])
        first, second = self.command("read", "--me", "b").splitlines()[:2]
        self.assertIn("received", first)
        self.assertIn("which file?", second)
        self.assertIn("no unread", self.command("read", "--me", "b"))

    def test_a_late_bell_skips_quiet_broadcasts(self):
        self.command("broadcast", "--to", "both", "--from", "c", "--no-bell", "received")
        self.command("bell", "--to", "a")
        self.assertEqual(self.bells, [])
        self.assertEqual(self.bus["news"]("b", "read", "coming"), [])
        self.command("send", "--to", "a", "--from", "b", "--urgent", "received")
        self.assertEqual(len(self.bells), 1)
        self.assertIn("2 unread for a from b, c", self.bells[0])
        self.assertIn("2 unread", self.command("peek", "--me", "a"))

    def test_a_reminder_can_still_ring_separately(self):
        task = {"id": "T1", "pri": "P1", "title": "continue"}
        memory = {"stretch": ["w1:p1", "session", 1], "tasks": {"T1": {"count": 0}}}
        self.bus["Pinger"]("a", False).ping("a", task, memory)
        self.assertEqual(len(self.bells), 1)

    def task(self, sender, *flags):
        self.command("task", "add", "--from", sender, "--owner", "a", "--pri", "P1", *flags, "work")

    def linked_task(self):
        self.command("task", "add", "--from", "b", "--owner", "b", "--pri", "P1", "related")
        self.task("b", "--no-bell", "--with", "T1")

    def test_a_quiet_task_during_wait_leaves_it_running(self):
        polls = []
        def sleep(seconds):
            polls.append(seconds)
            self.assertLessEqual(len(polls), 3)
            if len(polls) == 1:
                self.linked_task()
            elif len(polls) == 2 and seconds == 1:
                self.task("c")
        with patch("time.sleep", sleep):
            self.assertIn("2 unread for a from b, c", self.command("wait", "--me", "a"))
        self.assertEqual(polls, [1, 1, self.bus["QUEUE_LOOK_S"]])
        self.assertEqual(len(self.bells), 1)
        self.assertIn("2 unread for a from b, c", self.bells[0])
        self.assertEqual(self.command("read", "--me", "a").count("new task"), 2)

    def test_a_late_bell_skips_the_quiet_task(self):
        self.linked_task()
        self.command("bell", "--to", "a")
        self.assertFalse(self.bells)
        self.assertIn("new task T2", self.command("read", "--me", "a"))
        self.task("c")
        self.assertEqual(len(self.bells), 1)
        self.command("bell", "--to", "a")
        self.assertEqual(len(self.bells), 2)

    def test_a_recovered_task_keeps_the_quiet_choice(self):
        with patch.dict(self.bus["cmd_task_add"].__globals__, deliver_each=lambda messages: None, is_gone=lambda pid: True):
            self.task("b", "--no-bell")
            self.assertEqual(len(self.bus["tell_rest"]()), 1)
        self.command("bell", "--to", "a")
        self.assertFalse(self.bells)
        self.assertEqual(self.bus["news"]("a", "read", "coming"), [])
        self.assertIn("new task T1", self.command("read", "--me", "a"))
