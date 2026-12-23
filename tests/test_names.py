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
