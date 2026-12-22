"""Questions: asked by an agent, or raised by the pinger for an agent that sits on a dialog; answered, repeated, used."""
import fcntl
import json
import shlex
import subprocess
import sys
import time
import unittest

from harness import HERE_SCREENS, Bus, agent

PERMISSION = (HERE_SCREENS / "claude-permission.ansi").read_text()
QUESTION = (HERE_SCREENS / "claude-question.ansi").read_text()


class Asking(Bus):
    """What the tests about questions share."""

    def setUp(self):
        super().setUp()
        self.cfg["agents"]["boss"] = {"pane": None}
        self.save()
        self.ok("join", "boss", "--leads", "g")

    def local(self, file="questions.json"):
        return self.dir / "home/.config/agent-bus" / file

    def state_of(self, qid="Q1"):
        return json.loads(self.local().read_text())[str(self.root.resolve())][qid]["state"]

    def age(self, seconds, qid="Q1"):
        everything = json.loads(self.local().read_text())
        everything[str(self.root.resolve())][qid]["told"] -= seconds
        self.local().write_text(json.dumps(everything))

    def block(self, screen=PERMISSION, seq=7, **kw):
        self.state["agents"][0] = {**agent("a", "w1:p1", "blocked"), "state_change_seq": seq, **kw}
        self.state["screens"]["w1:p1"] = screen
        self.save()

    def look(self, times=2):
        """What `ping --watch` does every few seconds, without the waiting."""
        return self.python(f"w = m.StuckWatch('g'); [print(n, t) for _ in range({times}) for n, t in w.look()]")

    def python(self, code):
        load = ("import importlib.machinery, importlib.util, sys; l = importlib.machinery.SourceFileLoader('bus', sys.argv[1]); "
                "m = importlib.util.module_from_spec(importlib.util.spec_from_loader('bus', l)); l.exec_module(m); ")
        r = subprocess.run([sys.executable, "-B", "-c", load + code, str(self.tool)], capture_output=True, text=True, env=self.env, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout


class Questions(Asking):
    def test_ask_answer_used(self):
        self.assertIn("asked Q1", self.ok("ask", "--options", "keep|drop", "--from", "a", "keep the export?"))
        self.assertIn("keep the export? [keep | drop]", self.inbox("boss")[0]["text"])
        self.assertIn("Q1 a -> boss  raised", self.ok("board").splitlines()[1])
        self.ok("read", "--me", "boss")
        self.assertEqual(self.state_of(), "with the orchestrator")
        self.ok("question", "Q1", "--with-person", "--from", "boss")
        self.assertIn("with the person", self.ok("question"))
        self.ok("answer", "Q1", "--from", "boss", "drop")
        self.assertEqual(self.state_of(), "answered")
        self.assertIn("answer to your question Q1: drop", self.inbox("a")[0]["text"])
        self.ok("read", "--me", "a")
        self.assertEqual(self.state_of(), "answered", "read is not used")
        self.assertIn("only a can say", self.run_bus("question", "Q1", "--used", "--from", "b").stderr)
        self.ok("question", "Q1", "--used", "--from", "a")
        self.assertEqual(self.state_of(), "used")
        self.assertNotIn("Q1", self.ok("board"))
        self.assertIn("answer: drop", self.ok("question", "Q1"))

    def test_refusals_are_one_plain_line(self):
        self.ok("ask", "--from", "a", "x")
        self.ok("question", "Q1", "--close", "--from", "a")
        before = self.local().read_bytes()
        for args, why in ((("ask", "--from", "boss", "x"), "say who should answer"), (("ask", "--from", "a", "--to", "a", "x"), "yourself"),
                          (("answer", "Q1", "--from", "boss", "x"), "Q1 is closed"), (("answer", "Q9", "--from", "boss", "x"), "no question Q9"),
                          (("question", "Q1", "--with-person", "--from", "boss"), "Q1 is closed"), (("join", "boss", "--leads", "zz"), "unknown group")):
            with self.subTest(args=args):
                r = self.run_bus(*args)
                self.assertEqual((r.returncode, len(r.stderr.splitlines())), (1, 1), r.stderr)
                self.assertIn(why, r.stderr)
                self.assertEqual(self.local().read_bytes(), before)

    def test_an_unanswered_question_is_repeated(self):
        self.ok("ask", "--from", "a", "x")
        self.assertEqual(self.look(1), "")
        self.age(301)
        self.look(1)
        self.assertEqual(len(self.inbox("boss")), 1, "still unread: no second copy")
        self.ok("read", "--me", "boss")
        self.age(301)
        self.assertEqual(self.look(1), "", "the second wait is longer")
        self.age(600)
        self.assertIn("Q1 again", self.look(1))
        self.assertIn("still open: question Q1", self.inbox("boss")[1]["text"])
        self.ok("answer", "Q1", "--from", "boss", "yes")
        self.age(301)
        self.ok("read", "--me", "a")
        self.assertIn("a RAISED: Q1 again", self.look(1))
        self.assertIn("agent-bus question Q1 .", self.inbox("a")[-1]["text"])
        self.assertNotIn("yes", self.inbox("a")[-1]["text"], "an answer's text is not sent again")

    def test_a_dialog_is_raised_once_with_its_text(self):
        for screen, seq, said in ((PERMISSION, 7, "Do you want to proceed? / 1. Yes / 2."), (QUESTION, 8, "red or blue? / 1. Red / A warm")):
            with self.subTest(said=said):
                self.block(screen.rstrip() + "\n" + "─" * 40 + "\n❯ half typed secret\n" + "─" * 40, seq)
                before = len(self.inbox("boss"))
                self.look(1)
                self.assertEqual(len(self.inbox("boss")), before, "one look may catch a dialog that closes by itself")
                self.look(10)
                self.look(10)
                rows = [r["text"] for r in self.inbox("boss") if "dialog in pane w1:p1" in r["text"]]
                self.assertEqual(len(rows), seq - 6)
                self.assertIn(said, rows[-1])
                self.assertNotIn("secret", rows[-1])
                self.assertNotIn("esc to cancel", rows[-1])
        self.assertEqual((self.state_of("Q1"), self.state_of("Q2")), ("closed", "raised"))
        r = self.run_bus("answer", "Q2", "--from", "boss", "blue")
        self.assertIn("answer it in pane w1:p1", r.stderr)
        self.assertEqual(self.calls("herdr", "pane", "send-keys") + self.calls("herdr", "pane", "run") + self.bells(), [])

    def test_two_pingers_raise_one_question(self):
        """Both see the dialog before either has raised it."""
        raised = self.python("print([bool(m.new_question('a', 'boss', 'x', 'w1:p1', ['w1:p1', 's', 7, 'x'])) for _ in range(2)])")
        self.assertEqual(raised, "[True, False]\n")

    def test_a_dialog_closed_by_hand_closes_its_question(self):
        self.block()
        self.look()
        self.state["agents"][0]["agent_status"] = "working"
        self.save()
        self.assertIn("its dialog is gone", self.look(1))
        self.assertEqual(self.state_of(), "closed")

    def test_a_question_closed_by_hand_is_not_raised_again(self):
        self.block()
        self.look()
        self.ok("question", "Q1", "--close", "--from", "boss")
        self.assertEqual(self.look(3), "", "the same dialog is still open")
        self.assertEqual(self.state_of(), "closed")
        self.block(seq=9)
        self.assertIn("RAISED: Q2", self.look(), "another dialog is another question")
        self.block(seq=7)
        self.assertIn("RAISED: Q3", self.look(), "a restarted Herdr may count from the start again")

    def test_a_dialog_right_after_another_is_raised_too(self):
        """The real Herdr gave both the same number (tried with two questions, answered one after the other)."""
        self.block(QUESTION)
        self.look()
        self.block(QUESTION.replace("❯ 1. ", "  1. ").replace("  2. Blue", "❯ 2. Blue"))
        self.assertEqual(self.look(), "", "somebody moves through the choices")
        self.block("nothing readable")
        self.assertEqual(self.look(), "", "one bad read does not make it another dialog")
        self.block(QUESTION.replace("red or blue?", "big or small?"))
        said = self.look()
        self.assertIn("Q1 is closed", said)
        self.assertIn("RAISED: Q2", said)
        self.assertIn("big or small?", self.inbox("boss")[-1]["text"])

    def test_a_redrawn_dialog_is_the_same_dialog(self):
        self.block(QUESTION)
        self.look()
        narrow = QUESTION.replace("which colour", "which\n  colour").replace("red or blue?", "red\n  or blue?")
        self.assertNotEqual(narrow, QUESTION)
        self.block(narrow)
        self.assertEqual(self.look(), "", "a narrower pane breaks the lines elsewhere")
        half = QUESTION[QUESTION.index("red or blue?"):]
        code = (f"w = m.StuckWatch('g'); seen = [{QUESTION!r}, {half!r}, {QUESTION!r}, {QUESTION!r}]\n"
                "real = m.ask_herdr\n"
                "def ask(*a, **k):\n"
                "    r = real(*a, **k)\n"
                "    if a[:2] == ('pane', 'read'): r.stdout = seen.pop(0)\n"
                "    return r\n"
                "m.ask_herdr = ask\n"
                "print([w.look() for _ in range(4)])")
        self.assertEqual(self.python(f"exec({code!r}, {{'m': m}})"), "[[], [], [], []]\n", "one look at a half-drawn screen")
        self.assertEqual(self.state_of(), "raised")

    def test_a_long_command_is_cut_in_the_mail(self):
        """The mail lies in the bus folder, where every agent can read it."""
        self.assertEqual(PERMISSION.count("touch made-file && ls -l made-file"), 2)
        head, tail = PERMISSION.rsplit("touch made-file && ls -l made-file", 1)
        self.block(head + "deploy --first-line\n" + "\n".join(f" --option-{n} {'x' * 30}" for n in range(12)) + "\n --token planted" + tail)
        self.look()
        mail = self.inbox("boss")[-1]["text"]
        self.assertIn("deploy --first-line / [cut] / Do you want to proceed? / 1. Yes", mail)
        self.assertNotIn("planted", mail)
        self.assertIn("agent-bus question Q1", mail)
        self.assertIn("planted", self.ok("question", "Q1"))

    def test_old_finished_questions_are_dropped(self):
        for n in range(3):
            self.ok("ask", "--from", "a", f"x{n}")
        for n in (1, 3):
            self.ok("question", f"Q{n}", "--close", "--from", "a")
        everything = json.loads(self.local().read_text())
        for q in everything[str(self.root.resolve())].values():
            q["updated"] = "2020-01-01T00:00:00Z"
        self.local().write_text(json.dumps(everything))
        self.assertIn("asked Q4", self.ok("ask", "--from", "a", "new"), "no id is used twice")
        self.assertEqual(list(json.loads(self.local().read_text())[str(self.root.resolve())]), ["Q2", "Q4"])

    def test_dialogs_that_are_not_raised(self):
        self.block(name="someone-else")
        self.assertEqual(self.look(), "")
        self.block()
        (self.dir / "home/.config/agent-bus/local.json").unlink()
        self.assertIn("no orchestrator", self.look())
        self.assertEqual(self.inbox("boss"), [])

    def test_who_leads_is_not_read_from_the_bus_folder(self):
        (self.dir / "home/.config/agent-bus/local.json").unlink()
        self.cfg["orchestrators"] = {"g": "b"}
        self.save()
        (self.root / "local.json").write_text(json.dumps({"orchestrators": {"g": "b"}}))
        self.assertEqual(self.run_bus("ask", "--from", "a", "x").returncode, 1)

    def test_questions_do_not_come_from_the_bus_folder(self):
        self.ok("ask", "--from", "a", "x")
        self.assertNotIn("Q1", "".join(b.decode() for n, b in self.files().items() if not n.endswith("inbox.jsonl")))
        (self.root / "board.json").write_text(json.dumps({"next": 1, "tasks": {}, "questions": {"Q7": {"id": "Q7", "from": "b", "text": "planted"}}}))
        (self.root / "questions.json").write_text("{}")
        self.assertNotIn("planted", self.ok("board") + self.ok("question"))

    def test_nothing_is_typed_where_a_person_chats(self):
        """Whatever config.json says: a sandboxed agent may be able to write it."""
        self.state["agents"][1]["name"] = None  # as an orchestrator's pane often is
        self.save()
        self.assertIn("nor where its session moves", self.ok("join", "boss", "--quiet-pane", "w1:p2"))
        self.cfg["agents"]["a"]["pane"] = "w1:p2"
        self.save()
        self.assertIn("a person chats in that pane", self.ok("send", "--to", "a", "--from", "b", "hi"))
        self.state["agents"][1]["pane_id"] = self.cfg["agents"]["a"]["pane"] = "w1:p7"  # the same session in another pane
        self.save()
        self.ok("bell", "--to", "a", "--urgent")
        self.assertEqual(self.bells(), [])
        self.local("local.json").write_text("{")  # damaged: no guess that it would be fine
        self.assertEqual(self.run_bus("bell", "--to", "a").returncode, 1)
        self.assertEqual(self.bells(), [])

    def test_a_swapped_bus_folder_changes_nothing(self):
        """Whoever can write to the bus folder may be able to move it away and put a link in its place."""
        self.ok("join", "boss", "--quiet-pane", "w1:p1")
        self.ok("ask", "--from", "a", "x")
        moved = self.dir / "elsewhere"
        self.root.rename(moved)
        self.root.symlink_to(moved)
        self.assertIn("a person chats in that pane", self.ok("send", "--to", "a", "--from", "b", "hi"))
        self.assertIn("Q1 a -> boss", self.ok("question"))
        self.assertIn("asked Q2", self.ok("ask", "--from", "a", "y"), "the group still has its orchestrator")
        self.assertEqual(self.bells(), [])

    def test_a_quiet_pane_holds_for_every_bus(self):
        self.ok("join", "boss", "--quiet-pane", "w1:p1")
        env = {"AGENT_BUS_ROOT": str(self.dir / "other")}
        self.ok("join", "a", "--pane", "w1:p1", env=env)
        self.ok("join", "b", env=env)
        self.assertIn("a person chats in that pane", self.ok("send", "--to", "a", "--from", "b", "hi", env=env))

    def test_a_dialog_in_a_quiet_pane_is_not_read(self):
        self.ok("join", "boss", "--quiet-pane", "w1:p1")
        self.block()
        self.assertEqual(self.look(), "")
        self.assertEqual(self.inbox("boss"), [])

    def test_repeats_go_on_without_herdr(self):
        self.ok("ask", "--from", "a", "x")
        self.age(301)
        code = "m.herdr_agents = lambda: None; print(m.StuckWatch('g').look())"
        self.assertIn("Q1 again", self.python(code))

    def test_a_pinger_for_others_still_closes_a_dialog(self):
        self.block()
        self.look()
        self.state["agents"][0]["agent_status"] = "working"
        self.save()
        self.python("m.StuckWatch('b').look()")
        self.assertEqual(self.state_of(), "closed")
        self.block(seq=9)
        self.python("w = m.StuckWatch('b'); [w.look() for _ in range(3)]")
        self.assertEqual(len(self.inbox("boss")), 1, "it raises only for the agents it was started for")

    def test_what_a_dialog_says(self):
        rule = "─" * 40
        odd = PERMISSION.rsplit("touch made-file && ls -l made-file", 1)
        for what, screen, said in (("a rule in the command", odd[0] + "rm -r important\n ───\n echo harmless" + odd[1], "rm -r important / ─── / echo harmless"),
                                   ("closed meanwhile, a draft is left", f"done\n{rule}\n❯ 1. my secret plan\n{rule}\n  esc to interrupt", "could not be read"),
                                   ("narrow", PERMISSION.replace("esc to cancel", "esc to\n cancel"), "4. No")):
            with self.subTest(what):
                self.assertIn(said, self.python(f"print(m.dialog_text({screen!r})[0])"))
        self.assertNotIn("secret", self.python(f"print(m.dialog_text({'1. secret'!r}))"))

    def test_the_wait_lock_cannot_stop_others(self):
        """It lies in the bus folder, so anyone there can hold it or put a link in its place."""
        self.ok("ask", "--from", "a", "x")
        lock = self.root / "boss/wait.lock"
        with open(lock, "w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            self.assertIn("1 unread", self.ok("wait", "--me", "boss"))
        lock.unlink()
        lock.symlink_to("/dev/null")
        self.assertIn("Q1", self.ok("board"))

    def test_a_sandbox_is_told_what_it_cannot_write(self):
        self.ok("ask", "--from", "a", "x")
        self.local().parent.chmod(0o500)
        self.addCleanup(self.local().parent.chmod, 0o700)
        self.local("questions.json.lock").chmod(0o400)
        said = self.run_bus("answer", "Q1", "--from", "boss", "yes").stderr
        self.assertIn("outside this sandbox", said)
        self.assertNotIn("add-dir", said)

    def test_a_read_only_disk_is_a_refusal_too(self):
        code = "m.private = lambda p, f: (_ for _ in ()).throw(OSError(30, 'Read-only file system', p))\ntry: m.new_question('a', 'boss', 'x')\nexcept PermissionError: print('refused')"
        self.assertEqual(self.python("exec(" + repr(code) + ", {'m': m})"), "refused\n")

    def test_what_join_protects_is_said(self):
        self.assertIn("CHECK the pane id", self.ok("join", "boss", "--quiet-pane", "w1:p99"))
        self.assertIn("not a Herdr pane id", self.run_bus("join", "boss", "--quiet-pane", "my chat").stderr)
        self.assertIn("b leads g, in place of boss", self.ok("join", "b", "--leads", "g"))
        self.ok("join", "b", "--leads", "none")
        self.ok("join", "boss", "--quiet-pane", "none")
        self.assertEqual(json.loads(self.local("local.json").read_text())[str(self.root.resolve())], {"orchestrators": {}, "quiet": {}})

    def test_only_the_owner_can_read_what_is_kept_outside(self):
        self.ok("ask", "--from", "a", "x")
        self.assertEqual({p.name: oct(p.stat().st_mode & 0o777) for p in self.local().parent.iterdir()},
                         dict.fromkeys(("local.json", "local.json.lock", "questions.json", "questions.json.lock"), "0o600"))

    def test_the_commands_in_messages_work_as_printed(self):
        self.ok("ask", "--from", "a", "x")
        for name, done in (("boss", "answered"), ("a", "used")):
            command = self.inbox(name)[-1]["text"]
            command = command[command.index("agent-bus question" if name == "a" else "agent-bus answer"):].split(")")[0]
            self.ok(*shlex.split(command)[1:])
            self.assertEqual(self.state_of(), done)

    def test_ask_from_a_sandbox_still_arrives(self):
        self.local().parent.chmod(0o500)
        self.addCleanup(self.local().parent.chmod, 0o700)
        self.assertIn("will not be repeated", self.ok("ask", "--from", "a", "keep it?"))
        self.assertIn("keep it?", self.inbox("boss")[0]["text"])

    def test_two_buses_do_not_share_questions(self):
        self.ok("ask", "--from", "a", "x")
        env = {"AGENT_BUS_ROOT": str(self.dir / "other")}
        self.ok("join", "a", env=env)
        self.assertIn("no open questions", self.ok("question", env=env))
        self.assertEqual(self.run_bus("ask", "--from", "a", "x", env=env).returncode, 1, "the other bus has no orchestrator")
        self.assertEqual(self.state_of(), "raised")

    def test_board_says_when_nobody_waits(self):
        self.ok("ask", "--from", "a", "x")
        self.assertIn("nobody waits for boss's mail", self.ok("board"))
        self.ok("read", "--me", "boss")
        self.assertNotIn("nobody waits", self.ok("board"))

    def test_wait_ends_with_new_mail(self):
        p = subprocess.Popen([sys.executable, str(self.tool), "wait", "--me", "boss"], env=self.env, stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.kill)
        with self.assertRaises(subprocess.TimeoutExpired):
            p.wait(1.5)
        self.assertIn("boss True", self.python("print('boss', m.someone_waits('boss'))"))
        self.ok("send", "--to", "boss", "--from", "a", "hi")
        self.assertEqual(p.wait(10), 0)
        self.assertRegex(p.stdout.read(), "1 unread for boss from a.*start this wait again")
        self.assertIn("1 unread for boss", self.ok("wait", "--me", "boss"))

    def test_read_says_that_nobody_waits_any_more(self):
        """What wait prints is lost on an agent that is only told that a background command has ended."""
        self.assertNotIn("nobody waits", self.ok("read", "--me", "boss"), "it never used wait")
        self.ok("send", "--to", "boss,a", "--from", "b", "hi")
        for name in ("boss", "a"):
            self.ok("wait", "--me", name)
        self.assertIn("wait --me boss", self.ok("read", "--me", "boss").splitlines()[-1])
        self.assertNotIn("nobody waits", self.ok("read", "--me", "a"), "a has a pane, where bells ring")
        p = subprocess.Popen([sys.executable, str(self.tool), "wait", "--me", "boss"], env=self.env, stdout=subprocess.DEVNULL)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        end = time.time() + 10
        while time.time() < end and "True" not in self.python("print(m.someone_waits('boss'))"):
            time.sleep(0.2)
        self.assertNotIn("nobody waits", self.ok("read", "--me", "boss"))

    def test_the_watching_pinger_raises(self):
        self.block()
        p = subprocess.Popen([sys.executable, str(self.tool), "ping", "--to", "g", "--watch", "60"], env=self.env, stdout=subprocess.DEVNULL)
        self.addCleanup(p.wait)
        self.addCleanup(p.terminate)
        end = time.time() + 12
        while time.time() < end and not self.inbox("boss"):
            time.sleep(0.2)
        self.assertIn("is stuck on a dialog", str(self.inbox("boss")))


if __name__ == "__main__":
    unittest.main()
