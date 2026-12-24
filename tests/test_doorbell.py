import fcntl
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from harness import REPO, RULE, WAIT_S, Bus, box, plant_mail
from test_activity import SessionBus


class Doorbell(Bus):
    def send(self):
        return self.ok("send", "--to", "a", "--from", "t", "hello")

    def held(self, screen):
        self.state["screen"] = screen
        self.save()
        out = self.send()
        self.assertEqual(self.bells(), [], out)
        self.assertEqual(len(self.inbox("a")), 1, "the message must still be delivered")
        self.assertTrue((self.root / "a/pending_bell").exists(), "a deferred bell must be waiting")
        return out

    def test_empty_box_rings(self):
        self.assertIn("bell rung on w1:p1", self.send())
        self.assertIn("read --me a , then do what the messages ask", self.bells()[0][4])
        self.assertEqual(len(self.bells()), 1)

    def test_dim_placeholder_is_empty(self):
        self.state["screen"] = box('\x1b[2mTry "fix the tests"\x1b[0m')
        self.save()
        self.send()
        self.assertEqual(len(self.bells()), 1)

    def test_other_agent_in_the_pane_holds(self):
        self.state["agents"][0]["name"] = "someone-else"
        self.save()
        self.assertIn("bell held (its pane now runs someone-else)", self.ok("send", "--to", "a", "--from", "b", "hi"))
        self.assertEqual(self.bells(), [])
        self.state["agents"][1]["name"] = None
        self.save()
        self.assertIn("bell rung", self.ok("send", "--to", "b", "--from", "a", "hi"))

    def test_only_a_pane_id_gets_a_bell(self):
        self.cfg["agents"]["b"]["pane"] = "--current"  # the stand-in takes it for a's pane
        self.save()
        self.assertIn("not a pane id", self.ok("send", "--to", "b", "--from", "a", "hi"))
        self.assertEqual(self.bells(), [])

    def test_draft_holds(self):
        self.held(box("okay i will"))

    def test_two_line_draft_holds(self):
        self.held(f"{RULE}\n❯ one\n  two\n{RULE}\n")

    def test_menu_holds(self):
        self.held("Do you want to proceed?\n❯ 1. Yes\n  2. No\n")

    def codex(self, name, **kw):
        self.state["agents"][0].update(agent="codex", **kw)
        self.state["screen"] = (REPO / f"tests/screens/codex-{name}.ansi").read_text()
        self.save()

    def test_real_codex_screens(self):
        for name, rings in (("empty", 1), ("working", 1), ("draft", 0), ("twoline", 0), ("workdraft", 0)):
            with self.subTest(name):
                self.codex(name)
                (self.root / "a/last_bell").unlink(missing_ok=True)
                before = len(self.bells())
                self.send()
                self.assertEqual(len(self.bells()) - before, rings)

    def test_codex_menu_holds(self):
        self.state["agents"][0]["agent"] = "codex"
        self.held("› 1. Try new model\n  2. Use existing model\n")

    def test_drafts_with_blank_lines_hold(self):
        codex = (REPO / "tests/screens/codex-twoline.ansi").read_text()
        for kind, screen in (("claude", f"{RULE}\n❯ \n\n  text\n{RULE}\n"), ("claude", f"{RULE}\n❯ look at this\n\n  ~/code ❯\n{RULE}\n"),
                             ("claude", f"{RULE}\n❯ look\n\n❯\n{RULE}\n"), ("claude", f"{RULE}\n! ls ~/code ❯\n{RULE}\n"),
                             ("claude", f"{RULE}\n❯ look at\n  {RULE}\n  ❯\n  {RULE}\n{RULE}\n"),
                             ("codex", codex.replace("line one", "        ").replace("line two", "        ")),
                             ("codex", "\n› look at this\n\n  ~/code ›\n\n  footer\n"), ("codex", "\n› look\n\n›\n\n  footer\n")):
            with self.subTest(kind=kind, screen=screen[-60:]):
                self.state["agents"][0]["agent"] = kind
                self.state["screen"] = screen
                self.save()
                self.send()
                self.assertEqual(self.bells(), [])

    def test_closed_pane_stops_trying_even_with_a_pinger(self):
        self.state["agents"] = []
        self.save()
        plant_mail(self.root, "a", ["t"])
        self.assertIn("its pane is gone", self.ok("bell", "--to", "a"))
        self.assertFalse((self.root / "a/bell_wanted").exists())
        self.state["herdr_exit"] = 1
        self.save()
        self.ok("bell", "--to", "a", "--held", "3")
        self.assertEqual((self.root / "a/bell_wanted").read_text(), "normal 3\n", "the count must go along")
        (self.root / "a/bell_wanted").unlink()
        self.assertIn("gave up", self.ok("bell", "--to", "a", "--held", "30"))
        self.assertFalse((self.root / "a/bell_wanted").exists())
        (self.root / "a/bell_wanted").write_text("normal 30\n")
        with self.watch():
            self.assertTrue(self.wait_for(lambda: "gave up after 30" in self.ping_log.read_text()))

    def test_one_shot_ping_does_not_pass_for_a_dead_pinger(self):
        (self.root / "pinger.json").write_text(f'{{"at": {time.time()}, "every": 60, "to": "g", "pid": 1}}')
        with open(self.root / "ping.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertIn("NOT RUNNING", self.ok("now"))

    def retry(self, path):
        """Let the bell try once while the box is still busy and wait for its replacement."""
        self.advance_to_bell(self.bell_due(path))
        self.assertTrue(self.wait_for(lambda: self.bell_due(path) > self.now), f"no retry of {path.name}")

    def test_waiting_bells_do_not_pile_up(self):
        self.hold_clock()
        self.cfg["agents"]["a"].update(bell_s=20, urgent_s=1)
        self.state["screen"] = box("draft")
        self.save()
        due = set()
        for _ in range(6):
            self.send()
            due.add((self.root / "a/pending_bell").read_text())
            self.ok("send", "--to", "a", "--from", "t", "--urgent", "now")
            self.retry(self.root / "a/pending_urgent")
        self.assertEqual(len(due), 1, "with steady mail a bell that is put off each time would never ring")
        self.assertTrue(self.wait_for(lambda: len(self.sleepers()) == 2), "one normal and one urgent")

    def test_open_dialog_holds(self):
        self.state["agents"][0]["agent_status"] = "blocked"
        self.held(box())

    def test_other_agents_ring_unless_focused(self):
        self.state["agents"][0].update(agent="gemini")
        self.state["screen"] = "a box we cannot read"
        self.save()
        self.send()
        self.assertEqual(len(self.bells()), 1)
        (self.root / "a/last_bell").unlink()
        self.state["agents"][0]["focused"] = True
        self.save()
        self.assertIn("someone may be typing", self.send())
        self.assertEqual(len(self.bells()), 1)

    def test_unreachable_herdr_holds(self):
        self.state["read_exit"] = 3
        self.held(box())

    def test_draft_ending_in_the_mark_holds(self):
        self.held(f"{RULE}\n❯ look at this\n  ~/code ❯\n{RULE}\n")

    def test_no_herdr_still_delivers_to_everyone(self):
        (self.dir / "bin/herdr").unlink()
        self.ok("send", "--to", "a,b", "--from", "t", "hello")
        self.assertEqual((len(self.inbox("a")), len(self.inbox("b"))), (1, 1))

    def test_two_senders_at_once_ring_once(self):
        ps = [subprocess.Popen([sys.executable, str(self.tool), "send", "--to", "a", "--from", f"t{i}", "hi"], env=self.env,
                               stdout=subprocess.DEVNULL) for i in range(6)]
        self.assertEqual([p.wait(WAIT_S) for p in ps], [0] * 6)
        self.assertEqual((len(self.bells()), len(self.inbox("a"))), (1, 6))

    def test_urgent_retry_stays_urgent(self):
        self.hold_clock()
        self.cfg["agents"]["a"]["urgent_s"] = 1
        self.state["screen"] = box("draft")
        self.save()
        self.ok("send", "--to", "a", "--from", "t", "--urgent", "now")
        (self.root / "a/last_bell").write_text(str(self.now))  # A normal retry could not ring yet.
        self.state["screen"] = box()
        self.save()
        self.advance_to_bell(self.bell_due(self.root / "a/pending_urgent"))
        self.assertEqual(len(self.wait_for(self.bells)), 1)

    def test_dead_pinger_is_not_trusted_and_a_new_one_rings(self):
        env = {"PATH": "/usr/bin:/bin"}
        (self.root / "ping.lock").write_text("1")  # what a killed pinger leaves behind
        (self.root / "pinger.json").write_text(f'{{"at": {time.time()}, "every": 60, "to": "g", "pid": 1}}')
        self.assertIn("no pinger is running", self.ok("send", "--to", "a", "--from", "b", "--urgent", "hi", env=env))
        self.ok("send", "--to", "a", "--from", "b", "later", env=env)
        self.assertEqual((self.root / "a/bell_wanted").read_text(), "urgent 0\nnormal 0\n", "a normal send must not undo an urgent one")
        self.assertIn("NOT RUNNING", self.ok("now"))
        with self.watch():
            self.assertEqual(len(self.wait_for(self.bells)), 1)

    def test_pinger_started_late_takes_over_a_retried_bell(self):
        """A sandboxed sender keeps retrying without Herdr; the pinger starts while the box is busy; then the box clears."""
        self.hold_clock()
        self.cfg["agents"]["a"]["bell_s"] = 1
        self.state["screen"] = box("draft")
        self.save()
        self.ok("send", "--to", "a", "--from", "b", "hi", env={"PATH": "/usr/bin:/bin"})
        pending = self.root / "a/pending_bell"
        self.retry(pending)
        self.assertIn("normal 1", (self.root / "a/bell_wanted").read_text())
        with self.watch():
            self.assertTrue(self.wait_for(lambda: "RELAY:" in self.ping_log.read_text()))
            self.advance_to_bell(self.bell_due(pending))
            self.assertTrue(self.wait_for(lambda: self.ping_log.read_text().count("RELAY:") == 2))
            self.assertEqual(self.bells(), [])
            self.state["screen"] = box()
            self.save()
            self.advance_to_bell(self.bell_due(pending))
            self.assertEqual(len(self.wait_for(self.bells)), 1)

    def test_urgent_does_not_wait_for_a_normal_bell(self):
        self.hold_clock()
        self.cfg["agents"]["a"]["urgent_s"] = 2
        self.save()
        (self.root / "a").mkdir()
        (self.root / "a/last_bell").write_text(str(self.now))
        self.send()
        self.ok("send", "--to", "a", "--from", "t", "--urgent", "now")
        waiting = {p.name for p in (self.root / "a").glob("pending_*")}
        self.assertEqual(waiting, {"pending_bell", "pending_urgent"}, "the pinger must see which one is urgent, should it have to ring it")
        urgent = self.bell_due(self.root / "a/pending_urgent")
        self.assertLess(urgent, self.bell_due(self.root / "a/pending_bell"))
        self.advance_to_bell(urgent)
        self.assertEqual(len(self.wait_for(self.bells)), 1)

    def test_urgent_that_cannot_ring_does_not_cancel_a_normal_bell(self):
        self.hold_clock()
        self.cfg["agents"]["a"].update(bell_s=5, urgent_s=2)
        self.save()
        (self.root / "a").mkdir()
        (self.root / "a/last_bell").write_text(str(self.now))
        self.send()
        self.ok("send", "--to", "a", "--from", "b", "--urgent", "now", env={"PATH": "/usr/bin:/bin"})
        self.retry(self.root / "a/pending_urgent")
        self.assertEqual(self.bells(), [])
        self.advance_to_bell(self.bell_due(self.root / "a/pending_bell"))
        self.assertEqual(len(self.wait_for(self.bells)), 1)

    def test_a_damaged_or_future_stamp_does_not_stop_the_bells(self):
        (self.root / "a").mkdir()
        for i, stamp in enumerate(("junk", "inf", "nan", str(time.time() + 9e6))):
            with self.subTest(stamp=stamp):
                (self.root / "a/last_bell").write_text(stamp)
                self.assertIn("bell rung", self.ok("send", "--to", "a", "--from", "b", "hi"))
                self.assertEqual(len(self.bells()), i + 1)
        self.assertIn("bell held", self.ok("send", "--to", "a", "--from", "b", "hi"), "the stamp is good again")

    def test_a_stamp_that_is_no_file_does_not_let_every_bell_ring(self):
        for plant in (Path.mkdir, os.mkfifo, lambda path: path.symlink_to(self.dir / "state.json")):
            shutil.rmtree(self.root / "a", ignore_errors=True)
            (self.root / "a").mkdir()
            plant(self.root / "a/last_bell")
            self.assertIn("ordinary file", self.run_bus("send", "--to", "a", "--from", "b", "hi").stderr)
        self.assertEqual(self.bells(), [])

    def test_pinger_rings_for_a_bell_whose_process_is_gone(self):
        plant_mail(self.root, "a", ["t"])
        (self.root / "a/pending_urgent").write_text(str(time.time() - 31))
        with self.watch():
            self.assertEqual(len(self.wait_for(self.bells)), 1)
            self.assertFalse((self.root / "a/pending_urgent").exists())

    def test_sender_without_herdr_leaves_the_bell_to_the_pinger(self):
        """Codex's sandbox: files work, Herdr's socket does not."""
        blocked = self.dir / "sandbox"
        blocked.mkdir()
        (blocked / "herdr").write_text("#!/bin/sh\nexit 1\n")
        (blocked / "herdr").chmod(0o755)
        env = {"PATH": f"{blocked}:/usr/bin:/bin"}
        with self.watch():
            self.assertTrue(self.wait_for((self.root / "pinger.json").exists))
            self.assertIn("the pinger rings the bell", self.ok("send", "--to", "a", "--from", "b", "hi", env=env))
            self.assertEqual(len(self.wait_for(self.bells)), 1)
            self.assertFalse((self.root / "a/bell_wanted").exists())

    def test_deferred_bell_rings_once_box_clears(self):
        self.hold_clock()
        self.cfg["agents"]["a"]["bell_s"] = 1
        self.state["screen"] = box("draft")
        self.save()
        self.send()
        pending = self.root / "a/pending_bell"
        self.retry(pending)
        self.retry(pending)
        self.assertEqual(self.bells(), [])
        self.state["screen"] = box()
        self.save()
        self.advance_to_bell(self.bell_due(pending))
        self.assertEqual(len(self.wait_for(self.bells)), 1)

    def test_retries_are_bounded(self):
        self.state["screen"] = box("draft")
        self.save()
        plant_mail(self.root, "a", ["t"])
        out = self.ok("bell", "--to", "a", "--held", "30")
        self.assertIn("gave up", out)
        self.assertFalse((self.root / "a/pending_bell").exists())


class UnreadableBox(SessionBus):
    def other_pane(self):
        pane = "w1:p1"
        with self.bus["config_change"]() as cfg:
            cfg["agents"]["c"] = {"pane": pane}
        info = dict(pane_id=pane, agent="other", focused=True)
        self.bus["herdr_agents"] = lambda: {pane: {**info, "name": "c"}}
        self.bus["ask_herdr"] = lambda *_: Mock(returncode=0, stdout=json.dumps({"result": {"pane": info}}))
        return info

    def test_a_read_keeps_the_pause_for_an_unreadable_box(self):
        self.other_pane()["focused"] = False
        with patch("subprocess.run", return_value=Mock(returncode=0)) as prompt, patch("subprocess.Popen"):
            send = ("send", "--to", "c", "--from", "a")
            self.command(*send, "first")
            self.command("read", "--me", "c")
            self.assertIn("bell held", self.command(*send, "second"))
        self.assertEqual(prompt.call_count, 1)

    def test_losing_focus_does_not_prove_a_draft_went_away(self):
        info = self.other_pane()
        start = self.bus["seconds"]("2026-12-09T12:00:00Z")
        now = start
        def sleep(seconds):
            nonlocal now
            now += seconds
            info["focused"] = False
        with patch("time.time", lambda: now), patch("time.monotonic", lambda: now), patch("time.sleep", sleep), \
                patch("subprocess.Popen") as child, patch("subprocess.run", return_value=Mock(returncode=0)) as prompt:
            self.command("send", "--to", "c", "--from", "a", "first")
            self.command(*child.call_args.args[0][2:])
        self.assertGreaterEqual(now - start, 600)
        self.assertEqual(prompt.call_count, 1)


if __name__ == "__main__":
    unittest.main()
