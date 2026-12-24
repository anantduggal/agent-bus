"""Without a shared daemon, Codex is woken by its own queue command or a typed bell in a Herdr pane."""
import fcntl
import signal
import subprocess
import sys
from unittest.mock import Mock, patch

from harness import Bus, box, plant_mail
from test_activity import SessionBus

ONE, TWO = ("-".join(str(n) * k for k in (8, 4, 4, 4, 12)) for n in (1, 2))  # built, so that no scan takes them for real ids
BARRED = "Error: failed to start embedded app server: Operation not permitted (os error 1)"


class Codex(Bus):
    def setUp(self):
        super().setUp()
        self.cfg["agents"]["cx"] = {"pane": None}
        self.save()
        logs = self.dir / "home/.codex/sessions/2026/01/01"
        logs.mkdir(parents=True)
        self.logs = {}
        for sid in (ONE, TWO):
            self.logs[sid] = (logs / f"rollout-{sid}.jsonl").open("w")
            self.addCleanup(self.logs[sid].close)

    def join(self, *more, session=ONE, env=None):
        return self.run_bus("join", "cx", *(more or ("--here",)), env={"CODEX_THREAD_ID": session, **(env or {})} if session else env)

    def send(self, *more, to="cx"):
        return self.ok("send", "--to", to, "--from", "a", "hello", *more)

    def in_pane(self, joined=False, **kw):
        self.cfg["agents"]["b"] = {"pane": "w1:p2", "bell_s": 600, "urgent_s": 60}
        self.state["agents"][1].update({"agent": "codex", "agent_session": {"agent": "codex", "kind": "id", "value": TWO}, **kw})
        self.state["screens"]["w1:p2"] = "text\n\n› \x1b[2mAsk Codex\x1b[0m\n\n  model\n"
        self.save()
        if joined:
            self.ok("join", "b", "--codex", ONE, "--pane", "w1:p2")

    def ring_again(self, name="cx"):
        (self.root / name / "last_bell").write_text("0")
        return self.ok("bell", "--to", name)

    def test_joins_itself_and_is_woken_without_herdr(self):
        self.state["herdr_exit"] = 1
        self.save()
        out = self.join().stdout
        self.assertIn("bells go to its Codex session", out)
        self.assertIn("bell queued in its Codex session", self.send())
        (call,) = self.queued()
        self.assertEqual(call[:5], ["codex", "queue", "--thread", ONE, "--message"])
        self.assertRegex(call[5], r"^bus: 1 unread for cx from a\. Run: .* read --me cx , then do what the messages ask")
        self.assertNotIn("hello", call[5], "Codex takes a queued line for its user's words, so no message text may be in it")
        self.assertEqual(self.bells(), [])

    def test_the_session_is_kept_outside_the_bus_folder(self):
        self.join()
        self.assertNotIn(ONE, "".join(p.read_text() for p in self.root.rglob("*") if p.is_file()))

    def refused_join(self, *args):
        (self.dir / "home/.config").mkdir()
        (self.dir / "home/.config").chmod(0o500)
        self.addCleanup((self.dir / "home/.config").chmod, 0o700)
        r = self.join("--here", *args)
        self.assertEqual(r.returncode, 1)
        self.assertIn("outside the sandbox", r.stderr)
        self.assertIn("ask your user to paste it into a terminal window", r.stderr)
        self.assertIn("not into this chat", r.stderr)
        return r.stderr

    def test_a_sandbox_that_cannot_register_says_what_to_run(self):
        self.assertIn(f"join cx --codex {ONE}", self.refused_join())
        none = self.run_bus("join", "none", "--here", env={"CODEX_THREAD_ID": ONE})
        self.assertRegex(none.stderr, f"not into this chat: \\S+ join none --codex {ONE}")

    def test_registered_from_outside(self):
        self.assertEqual(self.join("--codex", ONE, session=None).returncode, 0)
        self.send()
        self.assertEqual(len(self.queued()), 1)
        self.assertNotEqual(self.join("--codex", "last", session=None).returncode, 0)

    def test_two_sessions_around_it_are_not_guessed(self):
        """A Codex started from inside Claude Code carries the ids of both, and so does the other way round."""
        r = self.join(env={"CLAUDE_CODE_SESSION_ID": TWO})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(f"--codex {ONE}", r.stderr)

    def test_one_session_has_one_name(self):
        self.join()
        self.run_bus("join", "boss", "--here", env={"CODEX_THREAD_ID": ONE})
        self.assertIn("no pane configured: no bell", self.send())

    def test_a_new_registration_replaces_the_other_kind(self):
        self.join()
        self.run_bus("join", "cx", "--here", env={"CLAUDE_CODE_SESSION_ID": TWO})
        self.send()
        self.assertEqual(self.queued(), [])

    def test_only_the_joined_chat_gets_the_queue_even_when_the_pane_shows_another(self):
        self.in_pane(joined=True)
        self.state["screens"]["w1:p2"] = box("a half typed thought")
        self.save()
        self.assertIn("bell queued in its Codex session", self.send(to="b"))
        self.assertEqual((self.queued()[0][3], self.bells()), (ONE, []))
        self.ok("look", "b")
        self.assertEqual(self.calls("zoe"), [["zoe", "inspect", "--provider", "codex", ONE]])

    def test_look_can_show_a_quiet_registered_chat(self):
        self.in_pane(joined=True)
        self.ok("join", "b", "--quiet-pane", "w1:p2")
        self.ok("look", "b")
        self.assertEqual(self.calls("zoe"), [["zoe", "inspect", "--provider", "codex", ONE]])
        self.assertEqual(self.queued(), [])

    def test_urgent_is_typed_where_there_is_a_pane(self):
        """A queued line waits until the turn ends; a typed one comes at the next step."""
        self.in_pane(joined=True, agent_status="working")
        self.assertIn("bell rung on w1:p2", self.send("--urgent", to="b"))
        self.assertEqual(self.queued(), [])

    def test_urgent_is_queued_when_it_cannot_be_typed(self):
        self.in_pane(joined=True)
        self.state["screens"]["w1:p2"] = "text\n\n› a half typed thought\n\n  model\n"
        self.save()
        self.assertIn("bell queued in its Codex session", self.send("--urgent", to="b"))

    def test_the_pane_is_the_second_way(self):
        self.in_pane(joined=True)
        self.state.update(codex_exit=1, codex_says="Error: no rollout found")
        self.save()
        self.assertIn("bell rung on w1:p2", self.send(to="b"))

    def due(self):
        return self.bell_due(self.root / "cx/pending_bell")

    def one_late_bell(self):
        # The queue records a call before the short-lived bell has started its replacement.
        due = self.due()
        if due <= self.now + 60:
            return False
        sleepers = self.sleepers()
        if len(sleepers) != 1:
            return False
        parts = sleepers[0].split()
        return ("--mark", str(due)) in zip(parts, parts[1:])

    def test_one_late_bell_sleeps_however_much_mail_comes(self):
        """Every line that is queued leaves a look after ten minutes, and mail in between a short wait: each of them a process."""
        self.join()
        for busy in (False, True):
            with self.subTest(busy=busy):
                self.state["codex_busy"] = busy
                self.save()
                for _ in range(2):
                    self.send()
                    self.assertIn("a deferred bell", self.send())
                    before = len(self.queued())
                    due = self.due()
                    self.assertTrue(self.now < due < self.now + 60, due)
                    self.advance_to_bell(due)
                    self.assertTrue(self.wait_for(lambda: len(self.queued()) > before or self.due() > self.now + 60))
                self.assertTrue(self.wait_for(self.one_late_bell), self.sleepers())

    def test_a_queue_that_fails_once_is_tried_again(self):
        """Its database is locked, or Codex is being updated: also when it is a late bell, which has taken the place of the one before."""
        self.join()
        self.state["codex_exit"] = 1
        self.save()
        for how in (("send", "--to", "cx", "--from", "a", "hello"), ("bell", "--to", "cx")):
            with self.subTest(how[0]):
                (self.root / "cx/pending_bell").unlink(missing_ok=True)
                self.assertIn("a deferred bell tries again", self.ok(*how))
                self.assertGreater(self.due(), self.now + 60)
        self.state["codex_exit"] = 0
        self.save()
        self.assertIn("bell queued", self.ring_again())

    def test_a_late_bell_that_was_replaced_does_not_ring(self):
        self.join()
        plant_mail(self.root, "cx", ["a"])
        (self.root / "cx/pending_bell").write_text("123.0")
        self.ok("bell", "--to", "cx", "--after", "1", "--mark", "122.0")
        self.assertEqual((self.queued(), (self.root / "cx/pending_bell").read_text()), ([], "123.0"))
        self.ok("bell", "--to", "cx", "--after", "1", "--mark", "123.0")
        self.assertEqual(len(self.queued()), 1)

    def test_join_says_what_a_quiet_pane_means(self):
        out = self.join("--here", "--quiet-pane", "w1:p2").stdout
        self.assertNotIn("bells go to its Codex session", out)
        self.assertNotRegex(out, "Mail follows this chat|mail may not wake it")
        self.assertIn("nothing is put into its session", out)
        self.send()
        self.assertEqual(self.queued(), [])

    def test_the_command_for_outside_keeps_the_quiet_pane(self):
        self.assertIn(f"join cx --codex {ONE} --quiet-pane w1:p2", self.refused_join("--quiet-pane", "w1:p2"))

    def test_only_a_registered_codex_chat_gets_the_queue_interval(self):
        self.in_pane()
        self.cfg["agents"]["b"] = {"pane": "w1:p2"}
        self.save()
        self.assertRegex(self.ok("who"), r"(?m)^b .* bell_s=600 urgent_s=60 ")
        self.assertIn("bells ring in pane w1:p2", self.ok("join", "b", "--pane", "w1:p2"))
        self.assertIn("bell rung on w1:p2", self.send(to="b"))
        self.assertEqual(self.queued(), [])
        self.ok("join", "b", "--codex", ONE, "--pane", "w1:p2")
        self.assertRegex(self.ok("who"), r"(?m)^b .* bell_s=5 urgent_s=60 ")

    def test_a_line_that_still_waits_is_not_doubled(self):
        """A closed session takes lines too: they would pile up and all run when it is opened again."""
        self.join()
        self.state["codex_busy"] = True
        self.save()
        self.send()
        self.assertIn("still waits in its Codex session", self.ring_again())
        self.assertIn("still waits in its Codex session", self.ring_again())
        self.assertEqual(len(self.queued()), 1)

    def test_a_line_that_still_waits_makes_way_for_the_pane(self):
        self.in_pane(joined=True)
        self.state["codex_busy"] = True
        self.save()
        self.send(to="b")
        self.assertIn("bell rung on w1:p2", self.ring_again("b"))

    def test_it_makes_way_with_the_hooks_installed_too(self):
        self.ok("codex-hooks", "--install")
        self.test_a_line_that_still_waits_makes_way_for_the_pane()

    def test_a_line_for_another_agent_does_not_count(self):
        self.join()
        self.state["codex_busy"] = True
        self.save()
        self.send()
        self.run_bus("join", "cx2", "--codex", ONE)
        self.send(to="cx2")
        self.assertEqual(len(self.queued()), 2)

    def test_queued_is_looked_at_again(self):
        self.join()
        self.send()
        self.assertTrue((self.root / "cx/pending_bell").exists(), "exit 0 says queued, not read")
        self.ok("read", "--me", "cx")
        self.assertIn("nothing unread", self.ring_again())
        self.assertEqual(len(self.queued()), 1)

    def test_an_unread_line_is_not_repeated_for_ever(self):
        self.join()
        self.send()
        for held in range(1, 6):
            (self.root / "cx/last_bell").write_text("0")
            self.ok("bell", "--to", "cx", "--held", str(held))
        self.assertFalse((self.root / "cx/pending_bell").exists())

    def test_a_queue_that_cannot_be_read_counts_as_empty(self):
        self.join()
        (self.dir / "home/.codex/queue_1.sqlite").write_text("no database")
        self.state.update(codex_exit=0)
        self.save()
        self.send()
        self.assertEqual(len(self.queued()), 1)

    def test_from_a_sandbox_an_agent_is_told_how_to_wake_another(self):
        """Told to start a pinger, Codex started one inside its sandbox, and nobody was woken."""
        self.join()
        self.state.update(codex_exit=1, codex_says=BARRED, herdr_exit=1)
        self.save()
        sandbox = {"CODEX_THREAD_ID": TWO}
        said = self.ok("send", "--to", "cx", "--from", "b", "x", env=sandbox)
        self.assertRegex(said, r"NOT WOKEN, .* the message is saved, and cx reads it at its next turn\. .* run this outside the sandbox: \S+ bell --to cx\n")
        self.assertIn("bell --to cx --urgent", self.ok("send", "--to", "cx", "--from", "b", "--urgent", "x", env=sandbox))
        self.state.update(codex_exit=0, codex_says="")
        self.save()
        self.assertIn("queued", self.ok("bell", "--to", "cx"))

    def test_from_a_sandbox_the_pane_of_another_does_not_hide_the_way(self):
        self.in_pane()
        self.state.update(codex_exit=1, codex_says=BARRED, herdr_exit=1)
        self.save()
        self.join("--here", session=TWO)
        self.ok("join", "cx", "--pane", "w1:p9")
        self.assertIn("run this outside the sandbox", self.ok("send", "--to", "cx", "--from", "b", "x", env={"CODEX_THREAD_ID": ONE}))

    def test_with_herdr_closed_it_is_no_sandbox_and_is_tried_again(self):
        self.state.update(herdr_exit=1)
        self.save()
        said = self.ok("send", "--to", "a", "--from", "b", "x", env={"CLAUDE_CODE_SESSION_ID": TWO})
        self.assertNotIn("sandbox", said)
        self.assertRegex(said, r"Herdr cannot be reached .* a deferred bell tries again in \d+ s if still unread")

    def waiter(self, name, env=None):
        p = self.world.popen([sys.executable, str(self.tool), "wait", "--me", name], env={**self.env, **(env or {})}, stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return p

    def held(self, name):
        try:
            with open(self.root / name / "wait.lock") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except FileNotFoundError:
            return False
        except BlockingIOError:
            return True

    def test_who_waits_for_mail_needs_no_bell_from_a_sandbox(self):
        self.state.update(codex_exit=1, codex_says=BARRED, herdr_exit=1)
        self.save()
        p = self.waiter("b")
        self.assertTrue(self.wait_for(lambda: self.held("b")))
        p.send_signal(signal.SIGSTOP)  # on a busy computer it would have its mail, and be gone, before the sender looks
        self.assertIn("it waits for its mail and gets it now", self.ok("send", "--to", "b", "--from", "a", "x", env={"CODEX_THREAD_ID": TWO}))
        p.send_signal(signal.SIGCONT)
        self.assertRegex(p.communicate(timeout=60)[0], "1 unread for b from a.*start this wait again")

    def test_a_wait_does_not_make_an_idle_codex_look_awake(self):
        self.join()
        self.state.update(codex_exit=1, codex_says=BARRED, herdr_exit=1)
        self.save()
        p = self.waiter("cx", env={"CODEX_THREAD_ID": ONE})
        with self.assertRaises(subprocess.TimeoutExpired):
            p.wait(2)
        said = self.ok("send", "--to", "cx", "--from", "b", "x", env={"CODEX_THREAD_ID": TWO})
        self.assertRegex(said, "NOT WOKEN.*outside the sandbox: .* bell --to cx")
        out = p.communicate(timeout=60)[0]
        self.assertIn("1 unread for cx from b", out)
        self.assertNotIn("start this wait again", out)
        self.assertNotIn("nobody waits", self.ok("read", "--me", "cx", env={"CODEX_THREAD_ID": ONE}))

    def test_no_codex_is_asked_for_a_wait_that_an_older_version_left(self):
        """The file of the lock stays when a wait has ended."""
        self.join()
        for name, env in (("cx", {"CODEX_THREAD_ID": ONE}), ("boss", {"CODEX_THREAD_ID": TWO})):  # boss never registered a session
            (self.root / name).mkdir(exist_ok=True)
            (self.root / name / "wait.lock").touch()
            for _ in range(2):
                self.assertNotIn("nobody waits", self.ok("read", "--me", name, env=env))
        self.assertIn("nobody waits", self.ok("read", "--me", "boss", env={"CLAUDE_CODE_SESSION_ID": TWO}))

    def test_a_codex_that_waits_for_another_agent_does_not_make_it_look_awake(self):
        self.ok("join", "boss", "--here", env={"CLAUDE_CODE_SESSION_ID": TWO})
        p = self.waiter("boss", env={"CODEX_THREAD_ID": ONE})
        with self.assertRaises(subprocess.TimeoutExpired):
            p.wait(2)
        self.assertFalse(self.held("boss"))

    def test_the_board_asks_no_codex_for_a_wait(self):
        self.join()
        self.ok("join", "cx", "--leads", "g")
        self.ok("ask", "--from", "a", "x")
        self.assertIn("a -> cx", self.ok("board"))
        self.assertNotIn("nobody waits", self.ok("board"))

    def test_a_claude_session_that_a_codex_started_is_woken_by_its_wait(self):
        self.ok("join", "b", "--here", env={"CLAUDE_CODE_SESSION_ID": TWO})
        self.waiter("b", env={"CODEX_THREAD_ID": ONE, "CLAUDE_CODE_SESSION_ID": TWO})
        self.assertTrue(self.wait_for(lambda: self.held("b")))

    def test_from_a_sandbox_the_pinger_rings_without_herdr(self):
        self.join()
        self.state.update(codex_exit=1, codex_says=BARRED, herdr_exit=1)
        self.save()
        self.assertIn("nobody may ring", self.send())
        self.assertTrue((self.root / "cx/bell_wanted").exists())
        self.state.update(codex_exit=0)
        self.save()
        before = len(self.queued())
        with self.watch("cx", 60):
            self.assertTrue(self.wait_for(lambda: len(self.queued()) > before))
            self.assertEqual(len(self.queued()), before + 1)

    def test_no_codex_command(self):
        self.join()
        (self.dir / "bin/codex").unlink()
        self.assertIn("bell held (the codex command cannot be found)", self.send())

    def test_no_line_where_a_person_chats(self):
        self.in_pane()
        self.ok("join", "a", "--quiet-pane", "w1:p2")
        self.assertNotIn("queued", self.send(to="b"))
        self.join()
        self.ok("join", "cx", "--quiet-pane", "w1:p7")
        self.send()
        self.assertEqual((self.queued(), self.bells()), ([], []))

    def test_a_pane_that_now_runs_claude_gets_no_line_in_an_old_codex_session(self):
        self.in_pane()
        self.ok("join", "b", "--codex", ONE, "--pane", "w1:p2")
        self.logs[ONE].close()
        self.state["agents"][1]["agent"] = "claude"
        self.state["screens"]["w1:p2"] = box()
        self.save()
        self.assertIn("bell rung on w1:p2", self.send(to="b"))
        self.assertEqual(self.queued(), [])

    def test_a_wrong_herdr_name_cannot_steal_a_registered_chat(self):
        self.run_bus("join", "cx", "--codex", TWO)
        self.in_pane(name="other")
        self.assertIn("bell queued", self.send())
        self.assertEqual(self.queued()[0][3], TWO)

    def test_the_config_cannot_point_at_a_session(self):
        """Whoever can only write to the bus folder must not choose whose session gets a line."""
        self.in_pane()
        self.cfg["agents"]["cx"] = {"pane": "w1:p2", "codex": ONE, "session": ONE}
        self.save()
        self.send()
        self.assertEqual(self.queued(), [])

    def last(self, name, ago):
        (self.root / name / "last_bell").write_text(str(self.now - ago))

    def test_the_next_message_does_not_wait_ten_minutes(self):
        self.join()
        self.send()
        self.assertIn("bell held (last", self.send(), "messages of one moment share a line")
        self.last("cx", 6)
        self.assertIn("bell queued", self.send())
        self.assertEqual(len(self.queued()), 2)

    def test_a_pause_that_was_set_counts(self):
        self.join()
        self.cfg["agents"]["cx"]["bell_s"] = 100
        self.save()
        self.send()
        self.last("cx", 90)
        self.assertIn("bell held (last 9", self.send())

    def test_nothing_is_typed_before_its_time_when_a_line_still_waits(self):
        self.in_pane(joined=True)
        del self.cfg["agents"]["b"]["bell_s"]
        self.state["codex_busy"] = True
        self.save()
        self.send(to="b")
        self.last("b", 30)
        self.assertRegex(self.send(to="b"), r"bell held \(last 3\d s ago\); a deferred bell rings in 5[67]\d s")
        self.assertEqual((len(self.queued()), self.bells()), (1, []))

    def test_a_sandboxed_sender_hands_over_at_once_also_after_a_bell(self):
        self.in_pane(joined=True)
        del self.cfg["agents"]["b"]["bell_s"]
        self.state.update(codex_exit=1, codex_says=BARRED)
        self.save()
        (self.root / "b").mkdir()
        self.last("b", 100)
        self.send(to="b")
        self.assertTrue((self.root / "b/bell_wanted").exists())
        self.assertEqual(self.bells(), [])

    def test_a_draft_gets_a_box_check_before_the_retry(self):
        self.in_pane(joined=True)
        self.state.update(codex_exit=1)
        self.state["screens"]["w1:p2"] = "text\n\n› a half typed thought\n\n  model\n"
        self.save()
        self.assertIn("checks the box again in 10 s", self.send(to="b"))


class QueuedBell(SessionBus):
    def test_a_second_send_does_not_type_over_an_unread_queue_line(self):
        with self.bus["config_change"]() as cfg:
            cfg["agents"]["b"].update(pane="w1:p2", bell_s=4)
        self.bus.update(codex_link=Mock(side_effect=FileNotFoundError), box_problem=Mock(return_value=""),
                        herdr_agents=lambda: {"w1:p2": {"agent": "codex"}}, defer_bell=Mock(),
                        ring_codex=Mock(side_effect=["", self.bus["STILL_QUEUED"]]))
        send = ("send", "--to", "b", "--from", "a")
        with patch("time.time", return_value=self.bus["seconds"]("2026-12-09T12:00:00Z")) as clock, \
                patch("subprocess.run", return_value=Mock(returncode=0)) as prompt:
            self.command(*send, "first")
            clock.return_value += 10
            self.command(*send, "second")
        prompt.assert_not_called()

    def test_a_read_ends_the_queued_pause_in_a_private_window(self):
        with self.bus["config_change"]() as cfg:
            cfg["agents"]["b"].update(pane="w1:p2", bell_s=120)
        self.bus.update(codex_link=Mock(side_effect=FileNotFoundError), box_problem=Mock(return_value=""),
                        herdr_agents=lambda: {"w1:p2": {"agent": "codex"}}, defer_bell=Mock(), ring_codex=Mock(return_value=""))
        self.event("task_started", "busy")
        send = ("send", "--to", "b", "--from", "a")
        with patch("time.time", return_value=self.bus["seconds"]("2026-12-09T12:00:00Z")) as clock:
            self.command(*send, "first")
            self.assertEqual(self.bus["ring_codex"].call_count, 1)
            self.event("task_complete", "busy")
            self.command("read", "--me", "b")
            clock.return_value += 10
            self.command(*send, "second")
        self.assertEqual(self.bus["ring_codex"].call_count, 2)

    def test_short_typed_pause_does_not_shorten_the_queued_followup(self):
        with self.bus["config_change"]() as cfg:
            cfg["agents"]["b"].update(pane="w1:p2", bell_s=4)
        self.bus.update(codex_link=Mock(side_effect=FileNotFoundError), box_problem=Mock(return_value=""),
                        herdr_agents=lambda: {"w1:p2": {"agent": "codex"}},
                        ring_codex=Mock(side_effect=["", self.bus["STILL_QUEUED"]]))
        start = self.bus["seconds"]("2026-12-09T12:00:00Z")
        now = start
        def sleep(seconds):
            nonlocal now
            now += seconds
        with patch("time.time", lambda: now), patch("time.monotonic", lambda: now), patch("time.sleep", sleep), \
                patch("subprocess.Popen") as child, patch("subprocess.run", return_value=Mock(returncode=0)) as prompt:
            self.command("send", "--to", "b", "--from", "a", "first")
            self.assertEqual(self.bus["ring_codex"].call_count, 1)
            self.command(*child.call_args.args[0][2:])
        self.assertGreaterEqual(now - start, 600)
        self.assertEqual(prompt.call_count, 1)
