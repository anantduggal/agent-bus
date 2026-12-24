"""Commands without a name: who runs them is read from the session, the pane or the terminal, and never guessed."""
import os
import pty
import subprocess
import sys

from harness import Bus

ONE, TWO = ("-".join(str(n) * k for k in (8, 4, 4, 4, 12)) for n in (1, 2))  # built, so that no scan takes them for real ids
CLAUDE, CODEX = "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID"


class Names(Bus):
    def typed(self, *args, env=None):
        """The command, typed by a person at a terminal."""
        ours, theirs = pty.openpty()
        try:
            return subprocess.run([sys.executable, str(self.tool), *args], stdin=theirs, capture_output=True, text=True, env={**self.env, **(env or {})}, timeout=60)
        finally:
            os.close(ours)
            os.close(theirs)

    def senders(self, name="boss"):
        return [m["from"] for m in self.inbox(name)]

    def refused(self, r):
        self.assertEqual((r.returncode, self.inbox("boss")), (1, []))
        self.assertIn("say who you are", r.stderr)
        return r.stderr

    def test_a_person_at_a_terminal_is_you_and_gets_answers(self):
        r = self.typed("send", "--to", "boss", "fix the login, ship it today")
        self.assertRegex(r.stdout, "^sent #1 to boss")
        self.assertEqual(self.senders(), ["you"])
        self.ok("send", "--to", "you", "--from", "boss", "done")
        self.assertIn("boss: done", self.typed("read").stdout)
        self.assertEqual(self.typed("send", "--to", "boss", "thanks").stderr, "", "it says only once who you are")

    def test_a_person_who_pipes_text_in_is_you(self):
        ours, theirs = pty.openpty()
        self.addCleanup(os.close, ours)
        r = subprocess.run([sys.executable, str(self.tool), "send", "--to", "boss", "-"], input="fix the login\n", stdout=theirs, stderr=subprocess.PIPE,
                           text=True, env=self.env, timeout=60)
        os.close(theirs)
        self.assertEqual((r.returncode, [(m["from"], m["text"]) for m in self.inbox("boss")]), (0, [("you", "fix the login")]), r.stderr)
        self.ok("send", "--to", "you", "--from", "boss", "done")

    def test_an_agent_is_known_by_the_session_it_registered(self):
        for key, kind in ((CLAUDE, "--here"), (CODEX, "--here")):
            with self.subTest(key):
                self.ok("join", "b", kind, env={key: ONE})
                self.ok("send", "--to", "boss", "hello", env={key: ONE})
                self.assertEqual(self.senders()[-1], "b")
        self.assertEqual(self.typed("send", "--to", "boss", "hello", env={CODEX: ONE}).returncode, 0)
        self.assertEqual(self.senders(), ["b"] * 3, "a program may give its agent a terminal")

    def test_an_agent_is_known_by_its_pane(self):
        pane = {"HERDR_PANE_ID": "w1:p2"}
        self.ok("send", "--to", "boss", "hello", env=pane)
        self.state["agents"][1]["agent_session"] = {"agent": "claude", "kind": "id", "value": TWO}
        self.save()
        self.ok("send", "--to", "boss", "hello", env={**pane, CLAUDE: TWO})
        self.assertEqual(self.senders(), ["b", "b"])

    def test_another_session_in_the_pane_must_say_its_name(self):
        pane = {"HERDR_PANE_ID": "w1:p2"}
        self.refused(self.run_bus("send", "--to", "boss", "hello", env={**pane, CLAUDE: TWO}))  # Herdr shows another one there
        self.ok("join", "b", "--here", env={CODEX: ONE})
        self.state["agents"][1]["agent_session"] = {"agent": "claude", "kind": "id", "value": TWO}
        self.save()
        self.refused(self.run_bus("send", "--to", "boss", "hello", env={**pane, CLAUDE: TWO}))

    def test_a_session_that_never_joined_must_say_its_name(self):
        for key in (CLAUDE, CODEX):
            self.assertIn("join NAME --here", self.refused(self.typed("send", "--to", "boss", "hello", env={key: TWO})))

    def test_a_session_that_an_agent_started_does_not_speak_for_it(self):
        for ours, theirs in ((CLAUDE, CODEX), (CODEX, CLAUDE)):
            with self.subTest(ours):
                self.ok("join", "b", "--here", env={ours: ONE})
                self.refused(self.run_bus("send", "--to", "boss", "hello", env={ours: ONE, theirs: TWO, "HERDR_PANE_ID": "w1:p2"}))

    def test_a_session_inside_another_must_say_its_name(self):
        self.ok("join", "a", "--here", env={CLAUDE: ONE})
        self.ok("join", "b", "--here", env={CODEX: TWO})
        self.refused(self.run_bus("send", "--to", "boss", "hello", env={CLAUDE: ONE, CODEX: TWO}))

    def test_a_program_without_a_terminal_must_say_its_name(self):
        self.assertNotIn("--here", self.refused(self.run_bus("send", "--to", "boss", "hello", stdin="")))

    def test_a_name_that_is_said_counts(self):
        self.ok("join", "b", "--here", env={CLAUDE: ONE})
        self.ok("send", "--to", "boss", "--from", "a", "hello", env={CLAUDE: ONE})
        self.ok("send", "--to", "boss", "hello", env={CLAUDE: ONE, "AGENT_BUS_NAME": "a"})
        self.assertEqual(self.senders(), ["a", "a"])


class MailOfAnother(Bus):
    """`read --me NAME` with the name of somebody else, by an agent that the bus knows."""

    def read(self, name, *args, **env):
        return self.ok("read", "--me", name, *args, env=env)

    def mail(self, name, text):
        self.ok("send", "--to", name, "--from", "a", text)

    def test_a_slip_of_a_name_takes_no_mail_from_anybody(self):
        """boss has no pane and no session, and its mark is from a version that did not note who moved it."""
        self.ok("join", "b", "--here", env={CODEX: ONE})
        self.mail("boss", "old")
        self.mail("boss", "the build is red")
        (self.root / "boss/cursor").write_text("1")
        before = self.files()
        shown = self.read("boss", **{CODEX: ONE})
        self.assertIn("a: the build is red", shown)
        self.assertRegex(shown, "you are b here, so .* unread for boss.*AGENT_BUS_NAME=boss")
        self.assertIn("you are b here", self.read("boss", "--group", "g", **{CODEX: ONE}))
        self.assertEqual(self.files(), before)
        self.assertIn("a: the build is red", self.read("boss"))
        self.mail("b", "for you")
        self.assertRegex(self.read("boss", **{CODEX: ONE}), "no unread for boss\nyou are b here.*our own mail: .*agent-bus read")
        self.assertIn("a: for you", self.ok("read", env={CODEX: ONE}))

    def test_the_one_whose_mail_it_is_need_not_have_been_away(self):
        """The name that is typed is also the one that moved the mark last, but another runs the command."""
        self.ok("join", "b", "--here", env={CLAUDE: ONE})
        self.ok("join", "a", "--here", env={CLAUDE: TWO})
        self.mail("a", "one")
        self.assertIn("a: one", self.read("a", **{CLAUDE: TWO}))
        self.mail("a", "two")
        self.assertIn("a: two", self.read("a", **{CLAUDE: ONE}))
        self.assertIn("a: two", self.read("a", **{CLAUDE: TWO}))
        self.assertIn("no unread", self.read("a", **{CLAUDE: TWO}))

    def test_a_session_that_has_another_name_now_reads_as_that_one(self):
        """It joined under a wrong name first, or its pane was given to somebody else: the old name's mail is not its own any more."""
        here, pane = {CLAUDE: ONE}, {CLAUDE: TWO, "HERDR_PANE_ID": "w1:p2"}
        self.state["agents"][1].update(name=None, agent_session={"agent": "claude", "kind": "id", "value": TWO})
        self.save()
        for how, was, now, env in (("by join", "boss", "a", here), ("by its pane", "b", "ann", pane)):
            with self.subTest(how):
                if env is here:
                    self.ok("join", was, "--here", env=env)
                self.mail(was, "one")
                self.assertIn("a: one", self.read(was, **env))
                self.assertIn("no unread", self.read(was, **env))
                if env is here:
                    self.ok("join", now, "--here", env=env)
                else:
                    self.ok("join", was, "--pane", "none")
                    self.ok("join", now, "--pane", "w1:p2")
                self.mail(was, "two")
                self.assertRegex(self.read(was, **env), f"a: two\nyou are {now} here")
                self.assertIn("a: two", self.read(was))

    def test_names_that_share_a_session_read_their_own_mail(self):
        """Subagents run in the session of the agent that started them. One with a pane of its own reads there."""
        lead = {CLAUDE: ONE}
        self.ok("join", "b", "--here", env=lead)
        self.ok("join", "ann", "--group", "team", env=lead)
        self.ok("join", "ben", "--pane", "w1:p9", env=lead)
        for name, after in (("ann", "no unread for ann"), ("ben", "a: your brief")):
            with self.subTest(name):
                self.mail(name, "your brief")
                self.assertIn("a: your brief", self.read(name, **lead))
                self.assertIn(after, self.read(name, **lead))

    def test_a_subagent_that_joined_before_marks_said_who_moved_them(self):
        """Its lead says once that it is a subagent. Nobody else's `join` changes whose it is."""
        lead, other = {CLAUDE: ONE}, {CLAUDE: TWO}
        self.ok("join", "b", "--here", env=lead)
        self.ok("join", "a", "--here", env=other)
        self.ok("join", "ann")
        self.mail("ann", "one")
        self.assertRegex(self.read("ann", **lead), "a: one\n.*Only if you started ann yourself: .*agent-bus join ann, once")
        self.ok("join", "ann", env=lead)
        self.assertIn("a: one", self.read("ann", **lead))
        self.assertIn("no unread for ann", self.read("ann", **lead))
        self.ok("join", "ann")
        self.ok("join", "ann", "--group", "team", env=other)
        self.mail("ann", "two")
        self.assertIn("stays unread for ann", self.read("ann", **other))
        self.assertIn("a: two", self.read("ann", **lead))
        self.assertIn("no unread for ann", self.read("ann", **lead))

    def test_reading_for_another_on_purpose(self):
        self.ok("join", "b", "--here", env={CLAUDE: ONE})
        self.mail("boss", "one")
        self.assertIn("a: one", self.ok("read", env={CLAUDE: ONE, "AGENT_BUS_NAME": "boss"}))
        self.assertIn("no unread for boss", self.read("boss"))
        self.mail("boss", "two")
        self.assertIn("a: two", self.ok("read", env={CLAUDE: ONE, "AGENT_BUS_NAME": "boss"}))
        self.mail("boss", "three")
        self.assertIn("stays unread for boss", self.read("boss", **{CLAUDE: ONE}))
        only_by_name = {CLAUDE: TWO, "AGENT_BUS_NAME": "b"}  # in the shell of an agent whose session is not registered
        self.assertIn("a: three", self.read("boss", **{**only_by_name, "AGENT_BUS_NAME": "boss"}))
        self.mail("boss", "four")
        self.assertIn("stays unread for boss", self.read("boss", **only_by_name))
