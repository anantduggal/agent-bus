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
        self.bus["deliver"]("a", self.bus["PINGER"], "continue", bell=False)
        self.command("bell", "--to", "a")
        self.assertEqual(len(self.bells), 1)
