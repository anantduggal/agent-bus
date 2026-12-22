"""The world starts with every condition holding, so exactly one ping goes out. Each skip test breaks one condition only."""
import json
import os
import subprocess
import sys
import time
import unittest

from harness import Bus, agent, box


class Ping(Bus):
    def setUp(self):
        super().setUp()
        self.ok("task", "add", "--owner", "a", "--pri", "P1", "--from", "boss", "--no-bell", "the work")
        self.ok("read", "--me", "a")
        self.set_task(updated=self.ago(3600))
        self.idle_for(3600)

    @staticmethod
    def ago(s):
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - s))

    def set_task(self, tid="T1", **kw):
        p = self.root / "board.json"
        b = json.loads(p.read_text())
        b["tasks"][tid].update(kw)
        p.write_text(json.dumps(b))

    def about(self, **kw):
        m = self.memory()
        m["tasks"]["T1"].update(kw)
        self.memory(**m)
        return m["tasks"]["T1"]

    def memory(self, **kw):
        p = self.root / "a/ping.json"
        m = json.loads(p.read_text()) if p.exists() else {}
        if kw:
            m.update(kw)
            p.write_text(json.dumps(m))
        return m

    def idle_for(self, s):
        self.memory(stretch=["w1:p1", "sid-a", 5], idle_since=time.time() - s)

    def later(self, s):
        """Move the pinger's clock on by s seconds."""
        self.about(last=self.about()["last"] - s)
        (self.root / "a/last_bell").unlink(missing_ok=True)

    def ping(self, *extra):
        return self.ok("ping", "--to", "g", *extra)

    def pings(self):
        return [m for m in self.inbox("a") if m["from"] == "pinger"]

    def skipped(self, reason):
        self.save()
        out = self.ping()
        line = next(x for x in out.splitlines() if " a  " in x)
        self.assertIn("skip:", line)
        self.assertIn(reason, line)
        self.assertEqual((self.bells(), self.pings()), ([], []))
        self.assertFalse((self.root / "a/pending_bell").exists())

    def test_all_hold_one_bell(self):
        out = self.ping()
        self.assertIn("PING 1 of 3 about T1: bell rung on w1:p1", out)
        self.assertEqual((len(self.bells()), len(self.pings())), (1, 1))
        self.assertIn("T1 P1 is your main task and you are idle: the work.", self.pings()[0]["text"])
        self.assertIn("b              skip: no open or doing task", out)
        self.ping()
        self.assertEqual(len(self.bells()), 1, "back-off")

    def test_done_state_counts_as_idle(self):
        self.state["agents"][0]["agent_status"] = "done"
        self.save()
        self.ping()
        self.assertEqual(len(self.bells()), 1)

    def test_blocked_task(self):
        self.set_task(status="blocked")
        self.skipped("no open or doing task")

    def test_fresh_task(self):
        self.set_task(updated=self.ago(60))
        self.skipped("changed less than")

    def test_set_never_to_be_pinged(self):
        self.cfg["agents"]["a"]["ping"] = False
        self.skipped("set never to be pinged")

    def test_without_a_swarm_command(self):
        del self.env["AGENT_BUS_SWARM"]
        self.cfg["swarm"] = f"{self.dir}/bin/swarm --json"  # a sandboxed agent may write this file: it must not name a command
        self.save()
        self.ping()
        self.assertEqual((len(self.bells()), self.calls("swarm")), (1, []))

    def test_unusable_name_stops_only_its_own_reminder(self):
        self.cfg["agents"]["@lead"] = {"pane": "w1:p2"}
        self.cfg["groups"]["g"] = ["@lead", "a"]
        self.save()
        out = self.ok("ping", "--to", "g")
        self.assertIn("FAILED: Unsafe", out)
        self.assertEqual(len(self.bells()), 1)

    def test_registered_orchestrator(self):
        self.state["swarm"] = [{"rows": [{"name": "whatever", "own": "self", "pane": "w1:p1"}]}]
        self.skipped("its session is an orchestrator")

    def test_registry_unreadable(self):
        self.state["swarm_exit"] = 1
        self.skipped("swarm command did not answer")

    def test_no_orchestrator_registered_is_an_answer(self):
        self.state["swarm_text"] = "no orchestrator registered "
        self.save()
        self.ping()
        self.assertEqual(len(self.bells()), 1)

    def test_states(self):
        for state in ("working", "blocked", "unknown"):
            with self.subTest(state):
                self.state["agents"][0]["agent_status"] = state
                self.skipped(state)

    def test_no_agent_in_pane(self):
        self.state["agents"] = []
        self.skipped("no agent in its pane")

    def test_other_agent_in_pane(self):
        self.state["agents"][0]["name"] = "someone-else"
        self.skipped("now runs someone-else")
        self.about(count=3, last=0)  # the next step would be to tell the creator, and that one looks at no input box
        self.skipped("now runs someone-else")
        self.assertEqual(self.inbox("boss"), [])

    def test_not_idle_long_enough(self):
        self.idle_for(60)
        self.skipped("needs 5 min")

    def test_worked_since_last_pass(self):
        self.state["agents"][0]["state_change_seq"] = 7
        self.skipped("needs 5 min")

    def test_subagents(self):
        self.state["swarm"] = [{"rows": [{"name": "a", "own": "owned", "pane": "w1:p1", "subs": 2}]}]
        self.skipped("2 subagents")

    def test_focused(self):
        self.state["agents"][0]["focused"] = True
        self.skipped("focused")

    def test_draft_and_unreadable_box(self):
        for screen, why in ((box("okay i will"), "text in its input box"), ("no box here\n", "cannot read its input box")):
            with self.subTest(why):
                self.state["screen"] = screen
                self.skipped(why)

    def test_pane_read_fails(self):
        self.state["read_exit"] = 2
        self.skipped("Herdr cannot be reached")

    def test_recent_bell(self):
        (self.root / "a/last_bell").write_text(str(time.time() - 30))
        self.skipped("bell rang less than")

    def test_backoff_then_creator_once(self):
        self.ping()
        for wait, bells in ((900, 2), (1800, 3)):
            self.later(wait - 30)
            self.ping()
            self.assertEqual(len(self.bells()), bells - 1)
            self.later(30)
            self.ping()
            self.assertEqual(len(self.bells()), bells)
        self.assertEqual(len(self.pings()), 1, "an unread ping is rung again, not sent again")
        self.later(3570)
        self.ping()
        self.assertEqual(self.inbox("boss"), [])
        self.later(30)
        self.assertIn("TOLD boss", self.ping())
        self.later(99999)
        self.ping()
        self.assertEqual((len(self.bells()), len(self.inbox("boss"))), (3, 1))
        self.set_task(updated=self.ago(1200))
        self.ping()
        self.assertEqual(len(self.bells()), 4, "a changed task starts over")

    def silent_for(self, s, status="idle"):
        """The agent was pinged `s` seconds ago; its pane shows `status` now."""
        self.about(first=time.time() - s)
        self.state["agents"][0]["agent_status"] = status
        self.save()
        return self.ping()

    def reports(self):
        return [m["text"] for m in self.inbox("boss") if "does not answer" in m["text"]]

    def test_a_silent_agent_is_reported_to_its_orchestrator_once(self):
        """Its bell rang, and it never writes: one whose model answers nothing cannot say so itself."""
        self.ok("join", "boss", "--leads", "g")
        self.ping()
        self.silent_for(570)
        self.assertEqual(self.reports(), [])
        self.assertIn("TOLD boss that a does not answer", self.silent_for(610))
        (text,) = self.reports()
        self.assertRegex(text, r"^a does not answer: it was reminded of T1 P1 at \d\d:\d\d UTC, and since then .*Look inside: agent-bus look a$")
        self.assertNotIn("the work", text)
        self.silent_for(5000)
        self.later(900)
        self.ping()
        self.silent_for(5000)
        self.assertEqual(len(self.reports()), 1, "once per stop, not per reminder")

    def test_a_silent_agent_that_shows_work_for_a_moment_only(self):
        """A model that refuses lets the agent look busy for some seconds, again and again."""
        self.ok("join", "boss", "--leads", "g")
        self.ping()
        self.silent_for(500, "working")
        self.state["agents"][0]["state_change_seq"] = 9
        self.assertIn("TOLD boss", self.silent_for(610, "working"))

    def test_a_damaged_inbox_of_another_agent_stops_no_reminder(self):
        self.ok("join", "boss", "--leads", "g")
        (self.root / "z").mkdir()
        bad = self.root / "z/inbox.jsonl"
        for kind in ("no json", "a list", "a pipe"):
            with self.subTest(kind):
                bad.unlink(missing_ok=True)
                os.mkfifo(bad) if kind == "a pipe" else bad.write_text("{\n" if kind == "no json" else "[1]\n")
                self.about(count=0, last=0) if "T1" in self.memory().get("tasks", {}) else None
                (self.root / "a/last_bell").unlink(missing_ok=True)
                self.assertIn("PING 1", self.ping())
                self.about(reported=False)
                before = len(self.reports())
                self.assertIn("TOLD boss that a does not answer", self.silent_for(610))
                self.assertEqual(len(self.reports()), before + 1)

    def test_signs_of_life(self):
        self.ok("join", "boss", "--leads", "g")
        for sign in ("message", "work", "task"):
            with self.subTest(sign):
                self.about(count=0, last=0) if "T1" in self.memory().get("tasks", {}) else None
                self.state["agents"][0]["agent_status"] = "idle"
                self.save()
                self.idle_for(3600)
                (self.root / "a/last_bell").unlink(missing_ok=True)
                self.assertIn("PING", self.ping())
                if sign == "message":
                    self.ok("send", "--to", "b", "--from", "a", "--no-bell", "still at it")
                elif sign == "work":
                    self.silent_for(100, "working")
                    self.about(busy=[time.time() - 60, 5])
                    self.silent_for(100, "working")
                else:
                    self.ok("task", "update", "T1", "--note", "half done", "--from", "a")
                    self.ping()
                if sign != "message":
                    self.assertFalse(self.about().get("first"))
                    continue
                self.assertNotIn("does not answer", self.silent_for(610))
                self.assertEqual(self.reports(), [])

    def test_only_important_tasks_and_only_with_an_orchestrator(self):
        self.ping()
        self.assertNotIn("does not answer", self.silent_for(5000))
        self.ok("join", "boss", "--leads", "g")
        self.about(first=None, count=0, last=0)
        self.set_task(pri="P2")
        (self.root / "a/last_bell").unlink(missing_ok=True)
        self.state["agents"][0]["agent_status"] = "idle"
        self.save()
        self.ping()
        self.silent_for(5000)
        self.assertEqual(self.reports(), [])

    def test_a_detour_does_not_restart_the_count(self):
        self.ping()
        self.about(count=3, last=0)
        self.assertIn("TOLD boss", self.ping())
        self.ok("task", "add", "--owner", "a", "--pri", "P0", "--from", "boss", "--no-bell", "detour")
        self.ping()
        self.ok("task", "update", "T2", "--status", "done", "--from", "a")
        self.idle_for(3600)
        self.assertIn("creator was told", self.ping())
        self.assertEqual(len([m for m in self.inbox("boss") if m["from"] == "pinger"]), 1)

    def test_one_bad_agent_does_not_stop_the_others(self):
        self.cfg["groups"]["g"] = ["zz", "a"]
        (self.root / "b").mkdir(exist_ok=True)
        self.save()
        out = self.ping()
        self.assertIn("FAILED: KeyError", out)
        self.assertEqual(len(self.bells()), 1)

    def test_damaged_memory_means_not_seen_idle(self):
        (self.root / "a/ping.json").write_text("{half")
        self.skipped("needs 5 min")

    def test_orchestrator_known_by_session_when_swarm_lost_its_pane(self):
        self.state["swarm"] = [{"rows": [{"name": "lead", "own": "self", "pane": "", "sid": "sid-a"}]}]
        self.skipped("its session is an orchestrator")

    def test_swarm_could_not_see_the_agent(self):
        self.state["swarm"] = [{"rows": [{"name": "a", "own": "owned", "pane": "", "state": "gone"}]}]
        self.skipped("could not see every agent")

    def test_moved_during_the_pass(self):
        """The swarm command is slow; meanwhile the agent starts to work."""
        fake = self.dir / "bin/swarm"
        self.state["agents"][0]["agent_status"] = "working"
        later = json.dumps(self.state)
        fake.write_text(f"#!{sys.executable}\nopen({str(self.dir / 'state.json')!r}, 'w').write({later!r})\nprint('[]')\n")
        self.assertIn("moved during this pass", self.ping())
        self.assertEqual(self.bells(), [])

    def test_finished_during_the_pass_is_not_reported_stuck(self):
        self.ping()
        self.about(count=3, last=0)
        fake = self.dir / "bin/swarm"
        board = json.loads((self.root / "board.json").read_text())
        board["tasks"]["T1"]["status"] = "done"
        fake.write_text(f"#!{sys.executable}\nopen({str(self.root / 'board.json')!r}, 'w').write({json.dumps(board)!r})\nprint('[]')\n")
        self.assertIn("moved during this pass", self.ping())
        self.assertEqual(self.inbox("boss"), [])

    def test_creator_hears_that_the_bell_failed(self):
        self.state["prompt_exit"] = 4
        self.save()
        self.ping()
        self.about(count=3, last=0)
        self.ping()
        self.assertIn("bell failed (exit 4)", self.inbox("boss")[-1]["text"])

    def test_creator_bell_never_rings(self):
        self.cfg["agents"]["boss"]["pane"] = "w1:p9"
        self.state["agents"].append(agent("boss", "w1:p9"))
        self.save()
        self.ping()
        self.about(count=3, last=0)
        self.assertIn("TOLD boss", self.ping())
        self.assertEqual(len(self.bells()), 1)

    def test_dry_run_touches_nothing(self):
        before = self.files()
        self.assertIn("WOULD PING about T1", self.ping("--dry-run"))
        self.assertEqual(self.files(), before)
        self.assertEqual(self.bells(), [])

    def test_never_all(self):
        self.assertIn("never goes to all", self.run_bus("ping", "--to", "all").stderr)
        self.assertNotEqual(self.run_bus("ping", "--to", "nope", "--watch", "1").returncode, 0)

    def test_watch_lock_heartbeat_and_bad_pass(self):
        p = subprocess.Popen([sys.executable, str(self.tool), "ping", "--to", "g", "--watch", "0.2"], env=self.env,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            end = time.time() + 10
            while not (self.root / "pinger.json").exists() and time.time() < end:
                time.sleep(0.1)
            self.assertIn("pinger: last pass", self.ok("now"))
            self.assertIn("pinger: last pass", self.ok("now"), "looking must not disturb the lock")
            r = self.run_bus("ping", "--to", "g")
            self.assertEqual(r.returncode, 1)
            self.assertIn("another pinger", r.stderr)
            (self.root / "config.json").write_text("{half")
            time.sleep(1)
            self.save()
            time.sleep(1)
            self.assertIsNone(p.poll(), "a bad pass must not end the loop")
        finally:
            p.terminate()
            out = p.communicate(timeout=5)[0]
        self.assertIn("FAILED: ", out)
        self.assertEqual(len(self.bells()), 1)
        beat = json.loads((self.root / "pinger.json").read_text())
        (self.root / "pinger.json").write_text(json.dumps({**beat, "at": time.time() - 600}))
        self.assertIn("NOT RUNNING (last pass 10 min ago", self.ok("now"))


if __name__ == "__main__":
    unittest.main()
