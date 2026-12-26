"""Any agent goes on with what any other was doing. What it needs is in the other one's chat, and only the program that wrote the chat knows its form."""
import json
import os
import re
import sys
from unittest.mock import patch

from test_name_back import Shop, Window, sid

LIMIT = "You've hit your weekly limit · resets Monday at 9am"


def denied(*_):
    raise PermissionError(1, "Operation not permitted")


class Chat(Window):
    """A window whose chat holds what Claude Code writes while it works."""

    def stamp(self):
        return self.test.world.time.strftime("%Y-%m-%dT%H:%M:%S.000Z", self.test.world.time.gmtime(self.test.now))

    def row(self, kind, content, **more):
        self.write({"type": kind, "timestamp": self.stamp(), "cwd": self.folder, "message": {"role": kind, "content": content, **more.pop("message", {})}, **more})
        self.test.later(60)

    def person(self, text):
        self.row("user", text, origin={"kind": "human"})

    def answers(self, text):
        self.row("assistant", [{"type": "text", "text": text}])

    def step(self, name, its, result="NEVER SHOWN", failed=False, **noted):
        call = f"toolu_{self.test.now:.0f}"
        self.row("assistant", [{"type": "tool_use", "id": call, "name": name, "input": its}])
        if result is not None:
            self.row("user", [{"type": "tool_result", "tool_use_id": call, "content": result, "is_error": failed}], toolUseResult=noted or "NEVER SHOWN")

    def ends(self, task, producer="shell"):
        self.row("user", f"<task-notification>\n<task-id>{task}</task-id>\n<summary>NEVER SHOWN</summary>", origin={"kind": "task-notification", "producer": producer})

    def turn_ends(self):
        self.write({"type": "system", "subtype": "turn_duration", "timestamp": self.stamp(), "durationMs": 1})

    def refused(self, text=LIMIT):
        self.row("assistant", [{"type": "text", "text": text}], isApiErrorMessage=True, error="rate_limit", message={"model": "<synthetic>"})
        self.turn_ends()

    def summary(self):
        self.write({"type": "system", "subtype": "compact_boundary", "timestamp": self.stamp()})
        self.row("user", "This session is being continued. NEVER SHOWN", isCompactSummary=True)

    def busy(self, status="busy"):
        self.about.update(status=status, statusUpdatedAt=int(self.test.now * 1000))
        self.save()


class PickUp(Shop):
    def setUp(self):
        super().setUp()
        self.folder = self.dir / "shop"
        (self.folder / "src").mkdir(parents=True)
        (self.folder / "src/login.ts").write_text("retry\n")
        self.claude = Chat(self, 1, str(self.folder)).join("claude")

    def codex(self, n=2, name="codex"):
        """Another agent, in Codex: (its chat's id, what runs a command in it)."""
        chat = self.chat(n, str(self.folder))
        run = lambda *args: self.ok(*args, env={"CODEX_THREAD_ID": chat})  # noqa: E731
        run("join", name, "--here")
        self.later()
        return chat, run

    def codex_event(self, chat, kind, **payload):
        log = next(self.dir.glob(f"home/.codex/sessions/*/*/*/*{chat}.jsonl"))
        with log.open("a") as stream:
            stream.write(json.dumps({"timestamp": self.claude.stamp(), "type": "event_msg",
                                     "payload": {"type": kind, **payload}}) + "\n")
        os.utime(log, (self.now,) * 2)
        self.later(60)

    def works(self):
        """An hour in a chat, with what must not get out of it."""
        c = self.claude
        c.person("retry the login on an expired token")
        c.step("Read", {"file_path": str(self.folder / "src/login.ts")})
        c.step("Edit", {"file_path": str(self.folder / "src/login.ts"), "old_string": "NEVER SHOWN", "new_string": "NEVER SHOWN"})
        c.answers("The retry works.")
        c.person("and add a test, but leave the clock alone")
        c.step("Bash", {"command": "curl -H 'Authorization: NEVER SHOWN' https://example.com", "description": "Ask the server for a token"})
        c.step("Bash", {"command": "MY_PASS=never-shown cat src/login.ts --password never-shown"}, failed=True)
        c.step("Bash", {"command": "cat src/login.ts:never-shown"})
        c.answers("The test still fails: the token is not renewed.")
        return c

    def page(self, run, *args):
        said = run("pick-up", *args)
        self.assertNotRegex(said, "(?i)never.shown")
        return said

    def letters(self, name="claude"):
        return [r["text"] for r in self.inbox(name)]

    def test_the_page(self):
        self.works().close()
        _, run = self.codex()
        said = self.page(run, "claude")
        order = ["the token is not renewed", "Bash: cat src/login.ts", "Bash: … cat src/login.ts … (failed)", "Ask the server for a token", "and add a test, but leave the clock alone",
                 "The retry works", "Edit src/login.ts", "Read src/login.ts", "retry the login on an expired token"]
        places = [said.find(text) for text in order]
        self.assertNotIn(-1, places, said)
        self.assertEqual(places, sorted(places), said)  # one list, the newest first
        self.assertRegex(said.splitlines()[0], r"^claude \(Claude Code\) stopped .*, in the middle of its work; its window is closed$")
        self.assertIn(f"it worked in {self.folder}\n", said)

    def test_mail_received_after_the_stop_comes_first(self):
        self.mail("claude", "the old letter")
        self.claude.answers("the last answer before the stop")
        self.claude.close()
        self.mail("claude", "the new letter after the stop")
        _, run = self.codex()
        said = self.page(run, "claude")
        timeline = said.split("what was asked, said and done, the newest first:\n", 1)[1].splitlines()
        self.assertTrue(timeline[0].endswith("from boss: the new letter after the stop"), said)
        self.assertLess(said.index("the last answer before the stop"), said.index("the old letter"), said)

    def test_every_word_of_the_user(self):
        """A decision of the first hour counts in the tenth. A letter, a bell and a summary are not theirs."""
        c = self.claude
        c.person("leave out the files that name the kettle")
        for n in range(12):
            c.person(f"word {n}")
        c.summary()
        c.row("user", "a letter", origin={"kind": "peer"})
        c.row("user", "bus: 1 unread for claude", origin={"kind": "human"})
        c.step("AskUserQuestion", {"questions": []}, questions=[], answers={"Which port?": "the second"})
        for n in range(30):
            c.step("Bash", {"command": "true", "description": f"step {n}"})
        c.close()
        _, run = self.codex()
        said = self.page(run, "claude")
        for text in "leave out the files that name the kettle", *(f"the user: word {n}\n" for n in range(12)), "the user: Which port? the second":
            self.assertIn(text, said)
        for text in "a letter", "bus: 1 unread", "This session is being":
            self.assertNotIn(text, said)
        self.assertEqual(re.findall(r"step (\d+)\n", said), [str(n) for n in range(29, 19, -1)])

    def test_very_many_words(self):
        """The first and the last ones, and how to read all."""
        for n in range(60):
            self.claude.person(f"word {n} " + "and so on " * 60)
        self.claude.close()
        _, run = self.codex()
        said = self.page(run, "claude")
        shown = [int(n) for n in re.findall(r"the user: word (\d+) ", said)]
        self.assertEqual(shown, [*range(59, 24, -1), *range(4, -1, -1)])
        self.assertIn("20 more of the user's words between these: agent-bus pick-up claude --words\n", re.sub(r"\S*/agent-bus", "agent-bus", said))
        self.assertEqual(len(re.findall(r"the user: word \d+ (?:and so on ){59}and so on\n", self.page(run, "claude", "--words"))), 60)

    def test_how_it_stopped(self):
        """The last rows of the chat say it. At a limit the window stays open."""
        c = self.works()
        _, run = self.codex()
        c.turn_ends()
        self.assertRegex(self.page(run, "claude"), r"(?m)^claude \(Claude Code\) stopped .*, its turn had ended\n")
        c.busy()  # it asks again by itself, and is refused again
        c.refused()
        self.assertRegex(self.page(run, "claude"), rf"(?m)^claude \(Claude Code\) stopped .*, its model does not answer: {re.escape(LIMIT)}\n")
        c.answers("It goes on.")
        self.assertRegex(self.page(run, "claude"), r"(?m)^claude \(Claude Code\) IS STILL AT WORK")

    def test_while_it_works_nothing_is_handed_over(self):
        self.ok("task", "add", "--owner", "claude", "--pri", "P1", "--from", "boss", "retry the login")
        self.works().busy()
        _, run = self.codex()
        before = self.letters()
        for args in (), ("--take",):
            self.assertIn("so nothing is handed over, and it was not told", self.page(run, "claude", *args))
        self.assertEqual(self.letters(), before)
        self.assertRegex(self.ok("task", "list"), r"T1 P1  claude ")

    def test_an_old_chat_cannot_authorize_taking_work_from_the_current_chat(self):
        self.ok("task", "add", "--owner", "claude", "--pri", "P1", "--from", "boss", "retry the login")
        self.works().close()
        current = Chat(self, 3, str(self.folder))
        current.person("go on with the previous chat")
        current.run("pick-up", "claude")  # the new window has this name and remembers the preceding one
        current.person("keep working here")
        current.busy()
        _, run = self.codex()
        before = self.letters()

        for selected in ("--chat", sid(1)), ():
            if not selected:
                current.log.unlink()
            for programs in {}, {"ps": denied}:
                for take in (), ("--take",):
                    with self.subTest(selected=selected, take=take, sandbox=bool(programs)), patch.dict(self.world.programs, programs):
                        said = self.page(run, "claude", *selected, *take)
                        self.assertIn("nothing is handed over, and it was not told", said)
                        self.assertIn("the token is not renewed", said)
                        self.assertEqual(self.letters(), before)
                        self.assertRegex(self.ok("task", "list"), r"T1 P1  claude ")

    def test_a_missing_session_record_does_not_close_a_process_seen_alive(self):
        self.ok("task", "add", "--owner", "claude", "--pri", "P1", "--from", "boss", "retry the login")
        self.works().busy()
        (self.claude.claude / "sessions" / f"{self.claude.process.pid}.json").unlink()
        _, run = self.codex()
        before = self.letters()

        for take in (), ("--take",):
            with self.subTest(take=take):
                said = self.page(run, "claude", *take)
                self.assertIn("nothing is handed over, and it was not told", said)
                self.assertEqual(self.letters(), before)
                self.assertRegex(self.ok("task", "list"), r"T1 P1  claude ")

    def test_the_named_pane_can_show_a_new_session_before_it_registers(self):
        self.ok("join", "claude", "--pane", "w1:p3")
        self.ok("task", "add", "--owner", "claude", "--pri", "P1", "--from", "boss", "retry the login")
        self.works().close()
        current = Chat(self, 3, str(self.folder))
        current.busy()
        self.panes(w1_p3=3)
        self.state["agents"][0]["name"] = "claude"
        (self.dir / "state.json").write_text(json.dumps(self.state))
        _, run = self.codex()
        before = self.letters()

        said = self.page(run, "claude", "--chat", sid(1), "--take")
        self.assertIn("IS STILL AT WORK in its current session", said)
        self.assertEqual(self.letters(), before)
        self.assertRegex(self.ok("task", "list"), r"T1 P1  claude ")

    def test_a_sandbox_cannot_see_whether_it_is_still_at_work(self):
        self.ok("task", "add", "--owner", "claude", "--pri", "P1", "--from", "boss", "retry the login")
        self.works().busy()
        _, run = self.codex()
        before = self.letters()

        with patch.dict(self.world.programs, ps=denied):
            for take in (), ("--take",):
                said = self.page(run, "claude", "--me", "codex", *take)
                self.assertIn("whether it is still at work cannot be seen from here", said)
                self.assertIn("nothing is handed over", said)
                self.assertNotIn("these become yours with:", said)
        self.assertEqual(self.letters(), before)
        self.assertRegex(self.ok("task", "list"), r"T1 P1  claude ")

    def test_a_sandbox_can_take_over_after_claude_closes(self):
        self.ok("task", "add", "--owner", "claude", "--pri", "P1", "--from", "boss", "retry the login")
        self.works().close()
        _, run = self.codex()

        with patch.dict(self.world.programs, ps=denied):
            said = self.page(run, "claude", "--me", "codex", "--take")
        self.assertIn("its window is closed", said)
        self.assertRegex(self.ok("task", "list"), r"T1 P1  codex ")
        self.assertIn("task T1 is now with codex, not with you any more", self.letters())
        self.assertTrue(self.letters()[-1].startswith("codex goes on with your work since"))

    def test_an_unreadable_session_record_does_not_count_as_closed(self):
        self.ok("task", "add", "--owner", "claude", "--pri", "P1", "--from", "boss", "retry the login")
        self.works().busy()
        record = self.claude.claude / "sessions" / f"{self.claude.process.pid}.json"
        record.write_text("{")
        _, run = self.codex()
        before = self.letters()

        said = self.page(run, "claude", "--take")
        self.assertIn("whether it is still at work cannot be seen from here", said)
        self.assertIn("nothing is handed over", said)
        self.assertEqual(self.letters(), before)
        self.assertRegex(self.ok("task", "list"), r"T1 P1  claude ")

    def test_the_other_one_hears_of_it(self):
        """Whoever comes back must not do once more what is done. Without any task, too, and once."""
        self.works().close()
        _, run = self.codex()
        run("pick-up", "claude")
        run("pick-up", "claude")
        told = [text for text in self.letters() if "goes on with your work" in text]
        self.assertEqual(len(told), 1, told)
        self.assertRegex(told[0], r"^codex goes on with your work since \d\d:\d\d: read what it has done before you go on$")

    def test_at_its_limit_it_reads_that_in_its_chat(self):
        self.works().refused()
        _, run = self.codex()
        run("pick-up", "claude")
        self.assertIn("codex goes on with your work", self.claude.got[-1])

    def test_a_person_looks(self):
        self.works().close()
        before = self.letters()
        p = self.begin("pick-up", "claude")
        p.stdin.isatty = lambda: True
        said = "".join(p.communicate())
        self.assertIn("the token is not renewed", said)
        self.assertEqual(self.letters(), before)

    def test_take(self):
        """Its open tasks go along, and it hears "stop there"."""
        for title in "retry the login", "the page":
            self.ok("task", "add", "--owner", "claude", "--pri", "P1", "--from", "boss", title)
        self.claude.run("task", "update", "T1", "--status", "doing", "--note", "the test is missing")
        self.claude.run("task", "update", "T2", "--status", "done")
        self.works().close()
        _, run = self.codex()
        said = self.page(run, "claude")
        self.assertRegex(said, r"T1 P1  claude +doing +retry the login  \| doing; the test is missing|T1 P1  claude +doing +retry the login  \| .*the test is missing")
        self.assertRegex(said, r"these become yours with: \S*agent-bus pick-up claude --take\n")
        self.assertNotRegex(said, "(?m)^ +T2 ")
        self.assertRegex(self.page(run, "claude", "--take"), r"updated\s+T1 P1\s+codex ")
        self.assertRegex(self.ok("task", "list"), r"T1 P1  codex ")
        self.assertIn("task T1 is now with codex, not with you any more: stop there", self.letters())

    def test_taking_a_blocked_task_shows_its_previous_note(self):
        self.ok("task", "add", "--owner", "claude", "--pri", "P1", "--from", "boss", "retry the login")
        self.claude.run("task", "update", "T1", "--status", "blocked", "--note", "needs a key")
        self.works().close()
        _, run = self.codex()

        said = self.page(run, "claude", "--take")
        self.assertRegex(said, r"(?m)^ +T1 P1\s+claude\s+blocked\s+retry the login .*needs a key$")
        self.assertRegex(said, r"updated\s+T1 P1\s+codex\s+blocked ")

    def pick_up_after_board_changes(self, *change, second_task=False):
        self.claude.close()
        for name in ("first", "second"):
            self.ok("join", name)
        self.ok("task", "add", "--from", "boss", "--owner", "claude", "--pri", "P1", "retry the login")
        if second_task:
            self.ok("task", "add", "--from", "boss", "--owner", "claude", "--pri", "P1", "write the test")
        script = """import contextlib, importlib.machinery, importlib.util, io, json, sys
change = sys.argv[2:]
loader = importlib.machinery.SourceFileLoader("bus", sys.argv[1])
bus = importlib.util.module_from_spec(importlib.util.spec_from_loader("bus", loader))
loader.exec_module(bus)
load = bus.board_load
def run(*command):
    args = bus.build_parser().parse_args(command)
    args.run(args)
def late_snapshot():
    before = load()
    bus.board_load = load
    with contextlib.redirect_stdout(io.StringIO()):
        run(*change)
    return before
bus.board_load = late_snapshot
run("pick-up", "claude", "--take", "--me", "second")
current = load()["tasks"]["T1"]
print(json.dumps([current["status"], current["owner"]]))
"""
        result = self.world.run([sys.executable, "-c", script, str(self.tool), *change], env=self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout.splitlines()[-1]), result.stdout

    def test_two_readers_cannot_take_the_same_task(self):
        board, said = self.pick_up_after_board_changes("pick-up", "claude", "--take", "--me", "first")
        self.assertEqual(board, ["open", "first"])
        self.assertIn("T1 is with first now\n", said)
        self.assertTrue(any(text.startswith("first goes on with your work") for text in self.letters()))
        self.assertFalse(any(text.startswith("second goes on with your work") for text in self.letters()))

    def test_pick_up_leaves_a_just_finished_task_with_its_owner(self):
        board, _ = self.pick_up_after_board_changes("task", "update", "T1", "--status", "done", "--from", "claude")
        self.assertEqual(board, ["done", "claude"])

    def test_pick_up_names_the_winner_and_takes_the_work_still_available(self):
        board, said = self.pick_up_after_board_changes(
            "task", "update", "T1", "--owner", "first", "--from", "first", second_task=True
        )
        self.assertEqual(board, ["open", "first"])
        self.assertIn("T1 is with first now\n", said)
        self.assertRegex(said, r"updated\s+T2 P1\s+second ")
        self.assertRegex(self.ok("task", "list"), r"T2 P1\s+second ")
        self.assertTrue(any(text.startswith("second goes on with your work") for text in self.letters()))

    def test_from_codex(self):
        """The other way round. Codex describes no command, so of one only what names a program or a file that is there."""
        chat, _ = self.codex()

        def item(**its):
            self.codex_event(chat, "item_completed", item=its)

        item(type="UserMessage", content=[{"type": "text", "text": "renew the token, not the clock"}])
        item(type="CommandExecution", command=["/bin/zsh", "-lc", "cat src/login.ts never-shown | head -n 3"], cwd=f"file://{self.folder}", aggregated_output="NEVER SHOWN", exit_code=1)
        item(type="CommandExecution", command=["/bin/zsh", "-lc", "head -n 3 | cat"], cwd=f"file://{self.folder}", aggregated_output="NEVER SHOWN", exit_code=0)
        item(type="FileChange", changes={str(self.folder / "src/login.ts"): {"type": "update", "unified_diff": "NEVER SHOWN"}})
        item(type="AgentMessage", content=[{"type": "Text", "text": "The token is renewed now."}])
        self.leave(chat)
        said = self.page(lambda *args: self.claude.run(*args)[0], "codex")
        order = ["The token is renewed now.", "edited src/login.ts", "ran cat src/login.ts … head … (failed)", "the user: renew the token, not the clock"]
        places = [said.find(text) for text in order]
        self.assertNotIn(-1, places, said)
        self.assertEqual(places, sorted(places), said)
        self.assertEqual(said.count("ran "), 1, said)  # which programs ran says nothing
        self.assertRegex(said, r"(?m)^codex \(Codex\) stopped .*, in the middle of its work; its window is closed\n")
        self.assertIn("claude goes on with your work", self.letters("codex")[-1])

    def test_codex_stopped_when_its_model_refused(self):
        chat, _ = self.codex()
        self.codex_event(chat, "item_completed", item={"type": "UserMessage", "content": [{"type": "text", "text": "keep the retry limit"}]})
        self.codex_event(chat, "task_complete", turn_id="last", error={"message": "Model usage limit reached"})
        said = self.page(lambda *args: self.claude.run(*args)[0], "codex")
        self.assertRegex(said.splitlines()[0], r"^codex \(Codex\) stopped .*, its model does not answer: Model usage limit reached$")
        self.assertIn("the user: keep the retry limit", said)

    def test_a_codex_fork_shows_its_own_work(self):
        parent, _ = self.codex()
        fork = self.chat(3, str(self.folder), forked_from_id=parent)
        self.ok("join", "fork", "--codex", fork)
        self.codex_event(fork, "thread_settings_applied", thread_id=parent)
        self.codex_event(fork, "item_completed", item={"type": "UserMessage", "content": [{"type": "text", "text": "a decision in the parent chat"}]})
        self.codex_event(fork, "thread_settings_applied", thread_id=fork)
        self.codex_event(fork, "item_completed", item={"type": "UserMessage", "content": [{"type": "text", "text": "a new decision in the fork"}]})
        self.leave(fork)
        said = self.page(lambda *args: self.claude.run(*args)[0], "fork")
        self.assertIn("the user: a new decision in the fork", said)
        self.assertNotIn("a decision in the parent chat", said)

    def test_a_key_in_a_text(self):
        key = "Ab3" + "xY9z" * 6  # built, so that no scan takes it for a real one
        self.claude.person(f"use sk-{key}-x for it, and commit 57337aa36a3ff10427291a1d9ba81294451351c2; see STATE-2026-12-25-EVENING-7.md")
        self.claude.close()
        _, run = self.codex()
        said = self.page(run, "claude")
        self.assertIn("the user: use [left out] for it, and commit 57337aa36a3ff10427291a1d9ba81294451351c2; see STATE-2026-12-25-EVENING-7.md\n", said)

    def test_a_long_word_without_a_key_is_preserved(self):
        word = "abcde" * 4000
        self.claude.person(word)
        self.claude.close()
        _, run = self.codex()
        self.assertIn(f"the user: {word}\n", self.page(run, "claude", "--words"))

    def test_two_chats_of_one_name(self):
        """The next window in the folder has the name now, and it is the one that asks."""
        self.works().close()
        new = Chat(self, 3, str(self.folder))
        new.person("go on with what claude was doing")
        said, err = new.run("pick-up", "claude")
        self.assertIn("the token is not renewed", said, err)
        self.assertNotIn("go on with what claude was doing", said)
        new.person("now the page")
        new.close()
        _, run = self.codex()
        said = self.page(run, "claude")
        self.assertIn("now the page", said)
        other = re.search(r"claude had another chat before this one, until .*: \S*agent-bus pick-up claude --chat (\S+)\n", said)
        self.assertEqual(other and other[1], sid(1), said)
        self.assertIn("the token is not renewed", self.page(run, "claude", "--chat", other[1]))

    def test_after_clear(self):
        """The new chat of the window has nothing in it yet."""
        self.works().clear(4)
        self.claude.close()
        _, run = self.codex()
        self.assertIn("the token is not renewed", self.page(run, "claude"))

    def test_known_by_its_pane(self):
        """Herdr shows who works where. That agent has never joined from inside its chat."""
        c = Chat(self, 5, str(self.folder))
        c.person("the page needs a footer")
        self.ok("join", "kim", "--pane", "w1:p5")
        self.panes(w1_p5=5)
        _, run = self.codex()
        self.assertIn("the user: the page needs a footer\n", self.page(run, "kim"))

    def test_a_pane_without_a_supported_chat_uses_herdrs_answer(self):
        _, run = self.codex()
        for index, (agent, state, owner) in enumerate((
            ("gemini", "idle", "codex"),
            ("gemini", "done", "codex"),
            ("gemini", "working", "kim"),
            ("gemini", "blocked", "kim"),
            ("gemini", "unknown", "kim"),
            (None, "unknown", "codex"),
            ("absent", None, "codex"),
        ), 1):
            with self.subTest(agent=agent, state=state):
                name, pane = f"kim{index}", f"w1:p{index + 4}"
                self.ok("join", name, "--pane", pane)
                self.ok("task", "add", "--owner", name, "--pri", "P1", "--from", "boss", "the page")
                self.state["agents"] = [] if agent == "absent" else [
                    {"name": None, "pane_id": pane, "agent": agent, "agent_status": state}
                ]
                (self.dir / "state.json").write_text(json.dumps(self.state))
                before = self.letters(name)
                said = self.page(run, name, "--take")
                self.assertNotIn("Run this outside the sandbox", said)
                self.assertRegex(self.ok("task", "list"), rf"T{index} P1  {name if owner == 'kim' else owner} ")
                if owner == "kim":
                    self.assertIn("nothing is handed over", said)
                    self.assertEqual(self.letters(name), before)

    def test_a_sandbox_cannot_see_an_agent_known_only_by_its_pane(self):
        window = Chat(self, 5, str(self.folder))
        window.person("the page needs a footer")
        window.busy()
        self.ok("join", "kim", "--pane", "w1:p5")
        self.panes(w1_p5=5)
        self.ok("task", "add", "--owner", "kim", "--pri", "P1", "--from", "boss", "the page")
        self.mail("kim", "save the draft", sender="boss")
        previous = self.letters("kim")
        _, run = self.codex()

        with patch.dict(self.world.programs, herdr=denied):
            said = self.page(run, "kim", "--me", "codex", "--take")
        self.assertIn("Herdr", said)
        self.assertIn("Run this outside the sandbox", said)
        self.assertIn("nothing is handed over", said)
        self.assertIn("save the draft", said)
        self.assertEqual(self.letters("kim"), previous)
        self.assertRegex(self.ok("task", "list"), r"T1 P1  kim ")

    def test_another_program(self):
        """Its chat cannot be read, but the bus knows its tasks and letters. Whoever picks up needs a shell, and no name."""
        self.ok("join", "gemini")
        self.ok("task", "add", "--owner", "gemini", "--pri", "P1", "--from", "boss", "the page")
        self.ok("send", "--to", "claude", "--from", "gemini", "the page is half done, the footer is missing")
        said = self.ok("pick-up", "gemini")
        self.assertIn("its chat cannot be read: agent-bus reads those of Claude Code and Codex. This is what the bus knows\n", said)
        self.assertRegex(said, "T1 P1  gemini +open +the page")
        self.assertIn("to claude: the page is half done, the footer is missing\n", said)
        self.assertEqual(self.letters("gemini")[-1][:44], "somebody goes on with your work since "[:38] + self.letters("gemini")[-1][38:44])

        self.ok("join", "helper")
        said = self.page(self.ok, "gemini", "--me", "helper")
        self.assertIn("pick-up gemini --me helper --take", said)
        self.assertTrue(self.letters("gemini")[-1].startswith("helper goes on with your work since "))

    def test_in_the_background(self):
        """What it had started, and helpers that had not reported. A text that only looks like it is none."""
        c = self.works()
        out = self.dir / "run.output"
        out.write_text("half\n")
        for task, what in ("b1", "Run all tests"), ("b2", "Build the page"), ("b3", "Wait for the port"):
            c.step("Bash", {"command": "make", "description": what}, backgroundTaskId=task, backgroundOutputPath=str(out))
        c.ends("b2")
        c.step("TaskStop", {"task_id": "b3"}, message="NEVER SHOWN")
        c.step("Bash", {"command": "agent-bus wait --me claude", "description": "Wait for mail"}, backgroundTaskId="b4", backgroundOutputPath=str(out))
        c.step("Bash", {"command": "make", "description": "Its file is gone"}, backgroundTaskId="b5", backgroundOutputPath=str(out) + "gone")
        for helper, what in ("a1", "Check the README"), ("a2", "Look for the port"):
            c.step("Agent", {"description": what, "prompt": "NEVER SHOWN"}, status="async_launched", agentId=helper, description=what)
        c.row("user", "NEVER SHOWN", origin={"kind": "peer", "handback": True, "senderTaskId": "a2"})
        for n in range(220):  # far back, and no row of it is parsed but those that count
            c.step("Bash", {"command": "true", "description": "look"})
        c.step("Bash", {"command": "cat log", "description": "Read the log"}, "Command running in background with ID: b9. NEVER SHOWN <task-id>b1</task-id>")
        c.close()
        _, run = self.codex()
        said = self.page(run, "claude")
        self.assertRegex(said, rf"started in the background, and its end is not in the chat:\n  \S+ \S+ \S+  Run all tests, writes to {re.escape(str(out))}\nhelpers")
        out.write_text("half\nall green\n\n[exited with code 0]\n")
        self.assertIn(f"  Run all tests, has exited with code 0 since; what it printed: {out}\n", self.page(run, "claude"))
        self.assertRegex(said, r"helpers that had not reported, they are gone with it:\n  \S+ \S+ \S+  Check the README\n")
        for gone in "Build the page", "Wait for the port", "Look for the port", "Wait for mail", "Its file is gone":
            self.assertNotIn(gone, said)

    def test_damaged_chats(self):
        c = self.works()
        with open(c.log, "a") as f:
            f.write('{"type": "user", "timestamp": 5}\n[1]\nnothing\n{"type": "assistant", "message": {"content": [null, {"type": "tool_use"}]}, "timestamp": "2026"}\n{"half')
        c.close()
        _, run = self.codex()
        self.assertIn("the token is not renewed", self.page(run, "claude"))
        c.log.write_text("")
        self.assertIn("its chat cannot be read", self.page(run, "claude"))
        c.log.unlink()
        self.assertIn("its chat cannot be read", self.page(run, "claude"))

    def test_who_is_not_there(self):
        _, run = self.codex()
        r = self.run_bus("pick-up", "nobody", env={"AGENT_BUS_NAME": "codex"})
        self.assertIn("unknown agent 'nobody'", r.stderr)
        self.assertIn("that is this chat itself", self.run_bus("pick-up", "claude", env={"CLAUDE_CODE_SESSION_ID": sid(1)}).stderr)

    def test_an_unknown_claimant_is_refused_before_output_or_mail(self):
        self.ok("task", "add", "--from", "boss", "--owner", "claude", "--pri", "P1", "retry the login")
        self.works().close()
        previous = self.letters()

        for take in (), ("--take",):
            result = self.run_bus("pick-up", "claude", "--me", "nosuch", *take, may_fail=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("unknown agent 'nosuch'", result.stderr)
            self.assertEqual(result.stdout, "")
        self.assertEqual(self.letters(), previous)
        self.assertRegex(self.ok("task", "list"), r"T1 P1  claude ")

    def test_a_join_tells_the_command(self):
        self.assertRegex(self.codex()[1]("join", "codex", "--here"), r"(?m)^to go on with what another agent was doing: \S*agent-bus pick-up NAME$")
