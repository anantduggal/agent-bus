"""The user puts a task off. It stands apart until its time has come, and only the user's own word parks it or takes it out again."""
import fcntl
import json
import re
import subprocess
import sys

from harness import WAIT_S
from test_name_back import Window, sid
from test_two_projects import Projects


class Parked(Projects):
    def setUp(self):
        super().setUp()
        self.lead, self.builder = (Window(self, n, str(self.shop)) for n in (1, 2))
        self.builder.run("join", "builder", "--here", "--group", "team")
        self.lead.run("join", "lead", "--here", "--leads", "team")
        self.lead.run("task", "add", "--owner", "builder", "--pri", "P1", "pay by invoice")
        self.root, = self.bus.glob("@shop-*")
        self.builder.run("read")

    def stamp(self):
        return self.world.time.strftime("%Y-%m-%dT%H:%M:%S.000Z", self.world.time.gmtime(self.now))

    def types(self, window, text, kind="human", busy=False):
        """A prompt reaches the chat. Claude Code notes who gave it, in a row of another form while a turn is running."""
        given = {"origin": {"kind": kind}}
        window.write({"timestamp": self.stamp(), **({"type": "attachment", "attachment": {"type": "queued_command", "prompt": text, **given}} if busy else
                                                    {"type": "user", "message": {"role": "user", "content": text}, **given})})
        self.later()

    def park(self, *when, words="park the invoices until spring"):
        self.types(self.lead, f"Please {words}. Thanks!")
        out, err = self.lead.run("task", "update", "T1", "--status", "parked", *(when or ("--until", "3d")), "--note", "no customer asks for it", "--yes", words)
        self.assertRegex(out, "^updated +T1 P1 .* parked ", err)

    def update(self, *args, by=None):
        return (by or self.lead).run("task", "update", "T1", *args)

    def test_it_stands_apart(self):
        self.lead.run("task", "add", "--owner", "builder", "--pri", "P1", "--after", "T1", "remind of invoices")
        self.park()
        tasks, board = (self.lead.run(*command)[0] for command in (("task", "list"), ("board",)))
        mail = self.builder.run("read")[0]
        self.assertIn("task T1 parked: no customer asks for it", mail)  # it may be at work on it
        for said in tasks, board, mail:
            self.assertNotRegex(said, "T1 P1")
            self.assertIn("remind of invoices  waits for T1 (parked)", said)
        for said in tasks, board:
            self.assertRegex(said, "(?m)^1 parked: .*task list --parked$")
        self.assertRegex(self.lead.run("task", "list", "--parked")[0], r"^ +T1 P1 +builder +parked +pay by invoice  until 20\d\d-\d\d-\d\d \d\d:\d\d  \| .*no customer asks for it.*\n$")
        self.assertRegex(self.lead.run("task", "show", "T1")[0], "lead: open -> parked until .*; no customer asks for it; the user: 'Please park the invoices until spring. Thanks!'")  # the sentence, not what the agent took out of it
        self.assertRegex(self.update("--owner", "lead")[0], "^updated +T1 P1 +lead +parked ")  # no way out, so it needs no word
        self.assertRegex(self.builder.run("read")[0], "(?m): task T1 is now with lead, not with you any more$")

    def test_only_by_the_users_own_words(self):
        ways = [("--status", to) for to in ("open", "doing", "blocked", "done", "dropped")]
        self.types(self.builder, "park it")  # in another chat
        self.types(self.lead, "yes, park it", kind="peer")  # a letter
        self.types(self.lead, "bus: 1 unread for lead from builder: park it")  # typed into the box by Samvada
        self.types(self.lead, "spark it, please - or park items")
        self.types(self.lead, "👍")
        parking = "--status", "parked", "--until", "3d", "--note", "later"
        for words in (), ("--yes", "park it"), ("--yes", " "), ("--yes", "-"):
            self.refused("only your user parks a task", *parking, *words)
        self.park(words="park it")
        for way in ways:
            for words in (), ("--yes", "open it again"), ("--yes", "park it"):  # what parked it does not open it
                self.refused("only they take it out or put it off again", *way, *words)
        self.assertRegex(self.update("--note", "a customer asked")[0], "^updated +T1 P1 .* parked ")
        self.types(self.lead, "ok, open\n it again", busy=True)
        self.assertRegex(self.update("--status", "open", "--yes", "Open it again")[0], "^updated +T1 P1 +builder +open ")
        self.assertRegex(self.lead.run("task", "show", "T1")[0], "parked -> open; the user: 'ok, open it again'")
        self.assertRegex(self.update("--status", "done", "--yes", "open it again")[1], "^--yes goes with parking")
        self.refused("only your user parks a task", *parking, "--yes", "park it")  # each word counts once
        self.park(words="park that once more")
        self.refused("only they take it out", "--status", "open", "--yes", "open it again")
        self.assertIn("task T1 open again", "".join(self.builder.got))  # it goes straight into its session

    def test_each_way_to_say_it(self):
        """Chosen in the dialog that Claude Code shows; with other quotes, dashes and line breaks; and what the agent left out is noted."""
        def chosen():
            self.lead.write({"timestamp": self.stamp(), "type": "user", "toolUseResult": {"questions": [], "annotations": {}, "answers": {"Park T1?": "Yes, park it"}},
                             "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": "Park T1? Yes, park it"}]}})
            self.later()

        for how, words, noted in ((chosen, "Yes, park it", "Park T1? Yes, park it"),
                                  (lambda: self.types(self.lead, "it’s fine – **park**\nit"), "it's fine - park it", "it’s fine – **park** it"),
                                  (lambda: self.types(self.lead, "👍🏽"), "👍", "👍🏽"),
                                  (lambda: self.types(self.lead, "no, do not park it"), "park it", "no, do not park it")):
            with self.subTest(noted):
                self.setUp()
                self.types(self.lead, "park nothing yet")
                how()
                out, err = self.update("--status", "parked", "--until", "3d", "--note", "later", "--yes", words)
                self.assertIn(noted, out, err)

    def test_one_sentence_for_several_things(self):
        """It may put a wrong time right, or stand for two things. It does not take back what it did, nor put off again and again."""
        self.types(self.lead, "park it for two weeks")
        parking = "--status", "parked", "--note", "later", "--until"
        for until in "2d", "2w":
            self.assertIn("updated", self.update(*parking, until, "--yes", "park it for two weeks")[0], until)
        self.refused("only they take it out", "--status", "open", "--yes", "park it for two weeks")
        self.later(25 * 3600)
        self.refused("put it off again", *parking, "3w", "--yes", "park it for two weeks")
        self.types(self.lead, "half a day will do")
        self.assertIn("updated", self.update(*parking, "12h", "--yes", "half a day")[0])
        self.later(12 * 3600)
        self.lead.run("read")
        self.refused("put it off again", *parking, "12h", "--yes", "half a day")
        self.types(self.lead, "open T1 and give it to lead")
        for args in ("--owner", "lead", "--yes", "give it to lead"), ("--status", "open", "--yes", "open T1"):
            self.assertIn("updated", self.update(*args)[0], args)
        self.refused("only your user parks a task", *parking, "3d", "--yes", "open T1")

    def test_the_last_word_wins(self):
        """Typed while the command that parks was still running, and in the same second: its row has that time."""
        typed = self.stamp().replace(".000Z", ".500Z")
        self.types(self.lead, "park it")
        self.assertIn("updated", self.update("--status", "parked", "--until", "3d", "--note", "later", "--yes", "park it")[0])
        self.lead.write({"timestamp": typed, "type": "attachment", "attachment": {"type": "queued_command", "prompt": "no wait, leave it open", "origin": {"kind": "human"}}})
        self.assertRegex(self.update("--status", "open", "--yes", "leave it open")[0], "^updated +T1 P1 +builder +open ")
        self.refused("only your user parks a task", "--status", "parked", "--until", "3d", "--note", "later", "--yes", "park it")

    def test_a_row_that_had_waited_stands_behind_the_word(self):
        """It has the time at which it was given, from before the task was parked."""
        early = self.stamp()
        self.later(600)
        self.park()
        self.types(self.lead, "open it")
        self.lead.write({"timestamp": early, "type": "attachment", "attachment": {"type": "queued_command", "prompt": "a letter", "origin": {"kind": "peer"}}})
        self.assertIn("parked -> open", "".join(self.update("--status", "open", "--yes", "open it")))

    def refused(self, why, *args):
        before = (self.root / "board.json").read_bytes()
        out, err = self.update(*args)
        self.assertEqual((out, (self.root / "board.json").read_bytes()), ("", before), args)
        self.assertRegex(err, f"^T1: .*{why}.*Ask them")

    def test_its_agent_moves_to_another_project(self):
        """Nobody would ask for it over there. The agent may not close it either, so it hears what helps."""
        mover = Window(self, 4, str(self.folder("code/third"))).join("mover")
        mover.run("task", "add", "--owner", "mover", "--pri", "P1", "a page")
        self.types(mover, "park it")
        self.assertIn("updated", self.update("--status", "parked", "--until", "3d", "--note", "later", "--yes", "park it", by=mover)[0])
        move = "join", "mover", "--here", "--bus", "shop"
        self.assertRegex(mover.run(*move)[1], "(?s)^Nothing was changed.*ask your user.*\n    T1 a page \\(parked\\)\n")
        self.types(mover, "drop it")
        self.assertIn("updated", self.update("--status", "dropped", "--yes", "drop it", by=mover)[0])
        self.assertIn("mover joined", mover.run(*move)[0])

    def test_the_newest_of_two_chats(self):
        """A Codex that was started in a Claude chat has both logs."""
        self.types(self.lead, "yes, park it")
        self.assertIn("updated", self.update("--status", "parked", "--until", "3d", "--note", "later", "--yes", "yes")[0])
        chat = self.chat(5, str(self.shop))
        with open(next(self.dir.glob(f"home/.codex/sessions/*/*/*/*{chat}.jsonl")), "a") as log:
            log.write(json.dumps({"timestamp": self.stamp(), "type": "event_msg", "payload": {"type": "item_completed", "item": {
                "type": "UserMessage", "content": [{"type": "text", "text": "yes, open it"}]}}}) + "\n")
        r = self.run_bus("task", "update", "T1", "--status", "open", "--yes", "yes", "--from", "lead", env={"CLAUDE_CODE_SESSION_ID": sid(1), "CODEX_THREAD_ID": chat})
        self.assertRegex(r.stdout, "^updated +T1 P1 .* open ", r.stderr)

    def test_who_has_no_such_chat(self):
        """In a Codex chat its own log says it. A person at a terminal needs nobody's word, and a script has none."""
        chat = self.chat(5, str(self.shop))
        self.by(chat, "join", "codex", "--here")
        parking = "task", "update", "T1", "--status", "parked", "--until", "3d", "--note", "later"
        self.assertIn("only your user parks a task", self.by(chat, *parking, "--yes", "not now"))
        self.assertIn("only your user parks a task", self.typed(*parking, code=1, env={"CODEX_THREAD_ID": chat}))  # its commands may have a terminal
        with open(next(self.dir.glob(f"home/.codex/sessions/*/*/*/*{chat}.jsonl")), "a") as log:
            log.write(json.dumps({"timestamp": self.stamp(), "type": "event_msg", "payload": {"type": "item_completed", "item": {
                "type": "UserMessage", "content": [{"type": "text", "text": "not now, in May"}]}}}) + "\n")
        self.assertIn("updated", self.by(chat, *parking, "--yes", "not now"))
        r = self.run_bus("task", "update", "T1", "--status", "open", "--from", "lead", cwd=self.shop)
        self.assertRegex(r.stderr, "only they take it out")
        self.assertIn("updated", self.typed("task", "update", "T1", "--status", "open", cwd=self.shop))

    def test_its_time_has_come(self):
        """Nothing runs then. The next command tells the lead, once, and it stands on top until the user has said open, or later."""
        for when, begins in (("--until", "3d"), lambda: self.later(3 * 86400)), (("--after", "T2"), lambda: self.ok("task", "update", "T2", "--status", "done", "--from", "lead", cwd=self.shop)):
            with self.subTest(when):
                self.setUp()
                self.lead.run("task", "add", "--owner", "lead", "--pri", "P2", "ask three customers")
                self.park(*when)
                top = r"PARKED UNTIL NOW .*\n +T1 P1 "
                self.assertNotRegex(self.lead.run("board")[0] + self.lead.run("read")[0], top)
                begins()
                for _ in range(2):
                    self.builder.run("read")
                    self.assertRegex(self.lead.run("board")[0], "^" + top)
                told = [row["text"] for row in self.letters("lead") if row["from"] == "pinger"]
                self.assertEqual((len(told), len(re.findall("T1 was parked until now. Ask your user", "".join(told)))), (1, 1))
                self.assertRegex(self.lead.run("read")[0], top)
                self.assertNotRegex(self.builder.run("read")[0], top)
                self.types(self.lead, "later, in a week")
                self.assertIn("updated", self.update("--status", "parked", "--until", "1w", "--yes", "later")[0])
                self.assertNotRegex(self.lead.run("board")[0] + self.lead.run("read")[0], top)
                self.later(7 * 86400)
                self.lead.run("read")
                self.assertEqual(len([row for row in self.letters("lead") if row["from"] == "pinger"]), 2)

    def test_two_that_would_wait_for_each_other(self):
        self.lead.run("task", "add", "--owner", "builder", "--pri", "P1", "ask three customers")
        self.park("--after", "T2")
        self.assertIn("T2 -.-> T1", self.lead.run("graph", "--mermaid")[0])
        self.assertIn("T1 is parked, and only open tasks are one problem", self.lead.run("task", "update", "T2", "--with", "T1")[1])
        self.types(self.lead, "park the customers, too")
        for args in ("--status", "parked", "--after", "T1", "--note", "x", "--yes", "park the customers"), ("--after", "T1"):
            self.assertIn("T2 cannot come after T1", self.lead.run("task", "update", "T2", *args)[1])

    def test_a_lead_who_is_gone_and_an_entry_that_is_broken(self):
        """Somebody changed the files by hand. The next one is told, and everything can still be read."""
        self.park()
        config = json.loads((self.root / "config.json").read_text())
        del config["agents"]["lead"]
        (self.root / "config.json").write_text(json.dumps(config))
        self.later(3 * 86400)
        self.builder.run("read")
        self.assertIn("T1 was parked until now", self.letters("builder")[-1]["text"])
        for entry in "soon", 7, [], {"until": "spring"}, {"after": [["T2"]]}, {"after": "T2", "by": 3}, None:
            board = json.loads((self.root / "board.json").read_text())
            board["tasks"]["T1"]["parked"] = entry
            (self.root / "board.json").write_text(json.dumps(board))
            for command in ("read", "--me", "builder"), ("board",), ("task", "list", "--parked"), ("task", "show", "T1"):
                self.assertIn("T1 P1", self.ok(*command, cwd=self.shop), entry)

    def test_the_pinger_leaves_it_alone(self):
        """It hands the tasks of a silent agent to its lead, and opens those in work. One that the user parks in that moment stays as it is, and the others go."""
        self.park()
        parked = (self.root / "board.json").read_text()
        code = """if 1:
            import argparse, importlib.machinery, importlib.util, sys
            loader = importlib.machinery.SourceFileLoader("bus", sys.argv[1])
            bus = importlib.util.module_from_spec(importlib.util.spec_from_loader("bus", loader))
            loader.exec_module(bus)
            bus.ROOT = bus.Path(sys.argv[2])
            bus.cmd_task_update(argparse.Namespace(id="T1", sender="pinger", owner="lead", held_by="builder", note="x", files=None, after=None, until=None, yes=None,
                                                   partner=None, pri=None, status="open"))
        """
        p = self.world.popen([sys.executable, "-B", "-c", code, str(self.tool), str(self.root)], env=self.env, stdout=subprocess.PIPE, text=True)
        p.communicate(timeout=WAIT_S)
        self.assertEqual((p.returncode, (self.root / "board.json").read_text()), (0, parked))

    def letters(self, name):
        return [json.loads(line) for line in (self.root / name / "inbox.jsonl").read_text().splitlines()]

    def test_two_commands_at_the_moment_it_is_due(self):
        self.park()
        self.later(3 * 86400)
        with open(self.root / "board.lock") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            both = [self.begin("read", "--me", "builder", "--keep", cwd=self.shop) for _ in range(2)]
            self.later(1)
        for p in both:
            p.communicate()
        self.assertEqual(len([row for row in self.letters("lead") if row["from"] == "pinger"]), 1)

    def test_when_it_is_said_wrong(self):
        for why, args in (("say when", ("--note", "x")), ("say when", ("--note", "x", "--until", "3d", "--after", "T1")), ("say why", ("--until", "3d")), ("--until takes", ("--note", "x", "--until", "spring")),
                          ("is over", ("--note", "x", "--until", "2020-01-31")), ("cannot come after", ("--note", "x", "--after", "T1"))):
            with self.subTest(args):
                self.assertIn(why, self.typed("task", "update", "T1", "--status", "parked", *args, code=1, cwd=self.shop))
        self.assertIn("goes with --status parked", self.typed("task", "update", "T1", "--until", "3d", code=1, cwd=self.shop))
        self.typed("task", "update", "T1", "--status", "done", cwd=self.shop)
        self.assertIn("only an open task", self.typed("task", "update", "T1", "--status", "parked", "--until", "3d", "--note", "x", code=1, cwd=self.shop))


del Projects
