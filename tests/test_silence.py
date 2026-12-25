"""Stories of a session over time, told by the file that its program keeps: the clock is moved on, and the pinger looks. The rows have the
shape of real failed requests of Codex and of Claude Code."""
import json
import time

from harness import Bus, cases
from world import Held

ONE, TWO = ("-".join(str(n) * k for k in (8, 4, 4, 4, 12)) for n in (1, 2))  # built, so that no scan takes them for real ids


class Silence(Bus):
    def setUp(self):
        super().setUp()
        self.start, self.seq, self.out = self.now, 5, []
        self.ok("join", "boss", "--leads", "g")
        self.session()

    def shows(self, status, **kw):
        self.seq += 1
        self.state["agents"][0].update(agent_status=status, state_change_seq=self.seq, **kw)
        self.save()

    def session(self, program="codex", session=ONE):
        """A session with one answered turn, long ago."""
        if held := getattr(self, "held", None):
            held.close()
        if program == "codex":
            self.ok("join", "a", "--codex", session, "--pane", "w1:p1")
        self.shows("idle", agent=program, agent_session={"agent": program, "kind": "id", "value": session})
        name = f".claude/projects/p/{session}.jsonl" if program == "claude" else f".codex/sessions/2026/12/22/rollout-x-{session}.jsonl"
        self.chat = self.dir / "home" / name
        self.chat.parent.mkdir(parents=True, exist_ok=True)
        self.turn(-5000, "text" if program == "claude" else "reasoning")
        if program == "codex":
            self.held = self.chat.open("a")  # by its window
            self.addCleanup(self.held.close)
            self.look(0)

    def turn(self, t, *answers, fails=False):
        """A turn at `t` seconds: the line that the session got, what came from the model, and whether a request failed at its end."""
        if ".claude" in str(self.chat):
            rows = [{"type": "user", "message": {"role": "user", "content": "a line"}},
                    *({"type": "assistant", "message": {"model": "<synthetic>" if a == "note" else "m", "content": []}} for a in answers),
                    *([{"type": "assistant", "isApiErrorMessage": True, "message": {"model": "<synthetic>", "content": []}}] if fails else [])]
        else:
            said = [{"type": "message", "role": "user"}, *({"type": a, **({"role": "assistant"} if a == "message" else {})} for a in answers)]
            end = {"type": "task_complete", "turn_id": str(t), **({"error": {"message": "no", "codex_error_info": "x"}} if fails else {})}
            rows = [{"type": "event_msg", "payload": {"type": "task_started", "turn_id": str(t)}}, *({"type": "response_item", "payload": p} for p in said),
                    {"type": "event_msg", "payload": end}]
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S.123Z", time.gmtime(self.start + t))
        self.add(*(json.dumps({"timestamp": stamp, **r}) + "\n" for r in rows))

    def add(self, *lines):
        with open(self.chat, "a") as f:
            f.writelines(lines)

    def look(self, *times):
        for t in times:
            self.set_clock(self.start + t)
            self.out += [x for x in self.ok("ping", "--to", "a").splitlines() if "TOLD" in x or "FAILED" in x]

    def reports(self):
        return [m["text"] for m in self.inbox("boss") if m["from"] == "pinger" and "does not answer" in m["text"]]

    def refuses(self, program):
        self.session(program)
        self.turn(5, fails=True)
        self.look(60, 600)
        self.assertEqual(self.reports(), [])
        self.turn(603, fails=True)
        self.look(610, 670, 5000, 90000)
        (text,) = self.reports()
        first = time.strftime("%Y-%m-%d %H:%M", time.gmtime(self.start + 5))
        self.assertEqual(text, f"a does not answer: every request to its model has failed since {first} UTC. Look inside: agent-bus look a")

    def test_the_lead_hears_which_task_it_was_reminded_of(self):
        self.session("claude")
        self.ok("task", "add", "--owner", "a", "--pri", "P0", "--from", "boss", "--no-bell", "login is down")
        self.ok("read", "--me", "a")
        self.look(0, 700)
        self.assertIn("T1 P0 is your main task and you are idle: login is down", self.inbox("a")[-1]["text"])
        self.turn(703, fails=True)
        self.look(760, 1310)
        (text,) = self.reports()
        self.assertRegex(text, r"^a does not answer: it was reminded of T1 P0, and every request to its model has failed since ")
        self.assertEqual(self.inbox("boss")[-1]["topic"], "T1")

    def first_reminder(self, by):
        self.session("claude")
        self.ok("task", "add", "--owner", "a", "--pri", "P0", "--from", by, "--no-bell", "login is down")
        self.ok("read", "--me", "a")
        self.look(0, 700)
        self.assertEqual(len(self.bells()), 1)

    def reminded(self, act=None, by="boss", reports=0):
        """Three reminders of a task; `act` is what the agent does between the first and the second."""
        self.first_reminder(by)
        if act:
            act()
        self.look(1700, 2100, 3700, 4000, 4200)
        self.assertEqual((len(self.bells()), len(self.reports())), (3, reports), "three reminders, and the last one has its time")
        self.look(4400, 4460, 8000, 12000)

    def test_reminded_three_times_without_a_turn(self):
        self.reminded()
        (text,) = self.reports()
        self.assertEqual(text, "a does not answer: it was reminded of T1 P0, and it has begun nothing since the first of 3 reminders. Look inside: agent-bus look a "
                               "Yours now, do it or give it to another agent: task T1")
        self.assertEqual(self.task("T1")["owner"], "boss")
        self.assertFalse([m for m in self.inbox("boss") if "is idle on T1" in m["text"]], "the same news twice")

    def old_reminder(self, **saved):
        self.first_reminder("b")
        path = self.root / "a/ping.json"
        memory = json.loads(path.read_text())
        record = memory["tasks"]["T1"]
        del record["since"]
        record.update(saved)
        path.write_text(json.dumps(memory))

    def test_an_update_in_the_middle_of_the_reminders_stops_none(self):
        """A reminder with no record of the idle interval cannot prove continuous silence."""
        self.old_reminder(reported=True)
        self.look(1500)
        self.assertEqual(len(self.bells()), 1, "keep the old reminder's back-off")
        self.look(1700, 2700, 4500, 5099)
        self.assertEqual(len(self.bells()), 4, "one old and three new reminders")
        self.assertEqual(self.task("T1")["owner"], "a")
        self.look(5101, 9000)
        self.assertEqual(self.task("T1")["owner"], "boss")
        self.assertEqual(len(self.handed()), 1)

    def test_three_old_reminders_with_no_interval_start_again(self):
        self.old_reminder(count=3, since=None)
        self.look(4400, 5400, 7300)
        self.assertEqual(len(self.bells()), 4)
        self.look(8000)
        self.assertEqual(len(self.handed()), 1)
        self.assertEqual(self.task("T1")["owner"], "boss")

    def test_a_turn_after_the_first_new_reminder_prevents_handover(self):
        self.old_reminder()
        self.look(1700)
        self.shows("working")
        self.shows("idle")
        self.look(1800, 2700, 4500, 5200, 8400)
        self.assertEqual(len(self.bells()), 4)
        self.assertEqual(self.handed(), [])
        self.assertEqual(self.task("T1")["owner"], "a")
        self.assertEqual(len([m for m in self.inbox("b") if "is idle on T1" in m["text"]]), 1)

    def test_an_upgrade_does_not_reopen_a_finished_set_of_reminders(self):
        self.old_reminder(count=3, told=True)
        self.look(4400, 9000)
        self.assertEqual(len(self.bells()), 1)
        self.assertEqual(self.handed(), [])
        self.assertEqual(self.inbox("b"), [])

    def task(self, tid):
        return json.loads((self.root / "board.json").read_text())["tasks"][tid]

    def handed(self):
        return [m["text"] for m in self.inbox("boss") if "Yours now" in m["text"]]

    def test_what_a_silent_agent_has_goes_to_the_lead(self):
        """Tasks and unread mail. It keeps the mail, and its last line says who has it."""
        self.ok("send", "--to", "a", "--from", "b", "read before")
        self.ok("read", "--me", "a")
        for status in ("open", "doing", "blocked", "done"):
            self.ok("task", "add", "--owner", "a", "--pri", "P2", "--from", "b", "--no-bell", f"was {status}")
        for tid, status in (("T2", "doing"), ("T3", "blocked"), ("T4", "done")):
            self.ok("task", "update", tid, "--status", status, "--from", "a")
        self.ok("read", "--me", "a")
        self.ok("send", "--to", "a", "--from", "boss", "how far are you?")
        self.ok("send", "--to", "a", "--from", "b", "which port?")
        self.stop_deferred()
        self.turn(5, fails=True)
        self.look(700)
        self.assertEqual([(self.task(t)["owner"], self.task(t)["status"]) for t in ("T1", "T2", "T3", "T4")],
                         [("boss", "open"), ("boss", "open"), ("boss", "blocked"), ("a", "done")])
        (text,) = self.handed()
        self.assertRegex(text, "Yours now, .*: tasks T1, T2, T3 and 1 unread message, here in your mail$")
        self.assertRegex(self.ok("read", "--me", "boss"), r"b: which port\? \(first written to a, who does not answer: it is for you now\)\n#")
        self.assertIn("which port?", self.ok("read", "--me", "a", "--keep"))
        self.assertNotIn("read before", self.ok("read", "--me", "a", "--keep"))
        self.look(760, 5000)
        self.assertEqual(len(self.handed()), 1, "once")
        *_, asked, last = self.ok("read", "--me", "a").split("#")
        self.assertIn("which port?", asked)
        self.assertIn("boss got your tasks T1, T2, T3 and 1 unread message: leave that alone unless boss gives it back", last)

    def test_what_comes_while_it_is_silent_goes_to_the_lead_too(self):
        self.turn(5, fails=True)
        self.look(700)
        self.assertEqual(self.handed(), [], "it had nothing")
        self.ok("task", "add", "--owner", "a", "--pri", "P1", "--from", "b", "--no-bell", "try this")
        self.ok("send", "--to", "a", "--from", "b", "and this")
        self.stop_deferred()
        self.look(1200)
        self.assertEqual((self.handed(), self.task("T1")["owner"]), ([], "a"), "it may be a try whether it answers again")
        self.look(1400, 1460, 5000)
        (text,) = self.handed()
        self.assertRegex(text, "^a still does not answer. Yours now, .*: task T1 and 1 unread message, here in your mail$")
        self.assertEqual(self.task("T1")["owner"], "boss")

    def test_a_damaged_line_holds_up_no_mail(self):
        self.turn(5, fails=True)
        self.look(700)
        with open(self.root / "a/inbox.jsonl", "a") as f:
            f.write("{\n")
        self.ok("send", "--to", "a", "--from", "b", "which port?")
        self.stop_deferred()
        self.look(1400, 1460)
        self.assertEqual(len(self.handed()), 1)
        self.assertIn("which port?", self.ok("read", "--me", "boss"))

    def test_mail_that_the_lead_has_does_not_come_twice(self):
        self.ok("send", "--to", "a", "--from", "b", "which port?")
        self.stop_deferred()
        self.turn(5, fails=True)
        self.look(700)
        self.turn(800, "reasoning")
        self.look(900)
        self.turn(1000, fails=True)
        self.look(1650, 2400)
        self.assertEqual((len(self.reports()), str(self.inbox("boss")).count("which port?"), len(self.handed())), (2, 1, 1))

    def begins(self, t):
        """A turn that begins and then only shows that the program asks its model again and again."""
        stamp = lambda at: time.strftime("%Y-%m-%dT%H:%M:%S.123Z", time.gmtime(self.start + at))
        if ".claude" in str(self.chat):
            rows = [(t, {"type": "user", "message": {"role": "user", "content": "a line"}}), *((t + n * 300, {"type": "api-request"}) for n in range(1, 5)),
                    *((t + n * 600, {"type": "assistant", "message": {"model": "<synthetic>", "content": []}}) for n in range(1, 3))]
        else:
            rows = [(t, {"type": "event_msg", "payload": {"type": "task_started", "turn_id": str(t)}}), *((t + n * 300, {"type": "event_msg", "payload": {"type": "note"}}) for n in range(1, 5))]
        self.add(*(json.dumps({"timestamp": stamp(at), **row}) + "\n" for at, row in rows))

    def hangs(self, program):
        self.session(program)
        self.ok("task", "add", "--owner", "a", "--pri", "P1", "--from", "b", "--no-bell", "the work")
        self.shows("working")
        self.begins(100)
        self.look(1000, 1890)
        self.assertEqual((self.reports(), self.task("T1")["owner"]), ([], "a"), "a command may be quiet for long")
        self.look(1910, 1970, 9000)
        (text,) = self.reports()
        since = time.strftime("%Y-%m-%d %H:%M", time.gmtime(self.start + 100))
        self.assertIn(f"a does not answer: it hangs in the middle of a turn, with no sign of life since {since} UTC. Look inside", text)
        self.assertIn("Yours now, do it or give it to another agent: task T1", text)
        self.assertEqual(self.task("T1")["owner"], "boss")
        self.begins(9100)
        self.look(9200, 10800)
        self.assertEqual(len(self.reports()), 1, "it went on")
        self.look(11000)
        self.assertEqual(len(self.reports()), 2, "and hangs again")

    def test_an_old_compaction_summary_does_not_take_recent_work_away(self):
        self.session("claude")
        self.ok("task", "add", "--owner", "a", "--pri", "P1", "--from", "b", "--no-bell", "the work")
        self.shows("working")
        self.turn(100)
        self.turn(3098)
        # The summary arrives last but carries the time it was started.
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.start + 100))
        self.add(json.dumps({"type": "user", "isCompactSummary": True, "timestamp": stamp,
                             "message": {"role": "user", "content": "summary"}}) + "\n")
        self.look(3100, 4897)
        self.assertEqual((self.task("T1")["owner"], self.reports()), ("a", []))
        self.look(4898)
        self.assertEqual((self.task("T1")["owner"], len(self.reports())), ("boss", 1))

    def calls_tools(self, program):
        """A healthy agent at work whose model called two tools; one is done, and the other command runs on and on."""
        self.session(program)
        self.ok("task", "add", "--owner", "a", "--pri", "P1", "--from", "b", "--no-bell", "the work")
        self.shows("working")
        if program == "claude":
            rows = [{"type": "user", "message": {"role": "user", "content": "a line"}},
                    *({"type": "assistant", "message": {"id": "m", "content": [{"type": "tool_use", "id": i, "name": "Bash", "input": {}}]}} for i in "xy"),
                    {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "y", "content": "ok"}]}}]
        else:
            rows = [{"type": "event_msg", "payload": {"type": "task_started", "turn_id": "tools"}}, *({"type": "response_item", "payload": p} for p in (
                {"type": "function_call", "call_id": "x"}, {"type": "function_call", "call_id": "y"}, {"type": "function_call_output", "call_id": "y"}))]
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S.123Z", time.gmtime(self.start + 100))
        self.add(*(json.dumps({"timestamp": stamp, **row}) + "\n" for row in rows))

    def runs_long(self, program):
        self.calls_tools(program)
        self.look(1000, 2000, 90000)
        self.assertEqual((self.reports(), self.task("T1")["owner"]), ([], "a"))

    def is_over(self, end):
        """Codex' turn ended before a command had its result: that one holds nothing up any more."""
        self.calls_tools("codex")
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S.123Z", time.gmtime(self.start + 110))
        self.add(json.dumps({"timestamp": stamp, "type": "event_msg", "payload": {"type": end, "turn_id": "tools"}}) + "\n")
        self.look(1000, 2000)
        self.assertEqual((len(self.reports()), self.task("T1")["owner"]), (0, "a"))

    def test_no_command_runs_in_a_turn_that_was_interrupted_codex(self):
        self.is_over("turn_aborted")

    def test_no_command_runs_in_a_turn_that_is_complete_codex(self):
        self.is_over("task_complete")

    def stopped(self, program):
        """The same, but the program itself is stopped: nobody will ever read what the command says."""
        self.calls_tools(program)
        if program == "codex":
            self.held.close()
        p, reader = Held(self.world, self.chat, True), Held(self.world, self.chat, False)  # somebody may read along
        self.world.held += [p, reader]
        about = self.dir / "home/.claude/sessions/1.json"
        about.parent.mkdir(parents=True, exist_ok=True)
        about.write_text(json.dumps({"pid": p.pid, "sessionId": ONE, "messagingSocketPath": "x"}))
        reader.stopped = True
        self.look(2000)
        self.assertEqual(self.reports(), [], "it runs, whoever else is stopped")
        reader.stopped, p.stopped = False, True
        self.look(2060)
        self.assertEqual((len(self.reports()), self.task("T1")["owner"]), (1, "boss"))

    def test_only_an_agent_at_work_hangs(self):
        self.ok("task", "add", "--owner", "a", "--pri", "P2", "--from", "b", "--no-bell", "the work")
        self.begins(100)
        for status in ("idle", "blocked", "unknown"):
            self.shows(status)
            self.look(2500, 2600)
        self.shows("working", agent_session=None, agent="claude")
        self.look(5000)
        self.assertEqual((self.reports(), self.out), ([], []))

    def test_a_task_that_has_a_new_owner_meanwhile_stays_there(self):
        """Somebody gives the task away between the look at the board and the change."""
        self.ok("task", "add", "--owner", "a", "--pri", "P2", "--from", "b", "--no-bell", "the work")
        self.turn(5, fails=True)
        whole = self.tool.read_text()
        look = "tasks = [t for t in board_load()"
        self.assertEqual(whole.count(look), 1)
        given = "subprocess.run([sys.executable, __file__, 'task', 'update', 'T1', '--owner', 'b', '--from', 'b'], stdout=subprocess.DEVNULL)"
        self.tool.write_text(whole.replace("        for t in tasks:\n            with contextlib.redirect_stdout", f"        {given}\n        for t in tasks:\n            with contextlib.redirect_stdout"))
        self.look(700)
        self.assertEqual((self.task("T1")["owner"], len(self.reports()), self.handed()), ("b", 1, []))

    def test_an_agent_that_answers_again_keeps_what_comes(self):
        self.turn(5, fails=True)
        self.look(700)
        self.turn(800, "reasoning")
        self.shows("working")
        self.shows("idle")
        self.ok("task", "add", "--owner", "a", "--pri", "P2", "--from", "b", "--no-bell", "new work")
        self.look(900, 3000)
        self.assertEqual((self.handed(), self.task("T1")["owner"]), ([], "a"))

    def test_a_short_turn_between_two_reminders_is_life(self):
        self.reminded(lambda: (self.shows("working"), self.shows("idle")))
        self.assertEqual(self.reports(), [])
        self.assertEqual(len([m for m in self.inbox("boss") if "is idle on T1" in m["text"]]), 1, "its creator hears that the task stands still")

    def answered(self, program, *answers):
        self.session(program)
        self.turn(5, fails=True)
        self.turn(300, *answers)
        self.look(400, 700, 5000)
        self.assertEqual(self.reports(), [])

    def test_a_program_s_own_note_is_no_answer(self):
        self.session("claude")
        self.turn(5, fails=True)
        self.turn(300, "note")
        self.look(700)
        self.assertEqual(len(self.reports()), 1)

    def test_a_turn_that_failed_at_its_end_counts_from_there(self):
        self.turn(5, "reasoning", "function_call", fails=True)
        self.look(700)
        self.assertEqual(len(self.reports()), 1)

    def test_nothing_is_said_of_an_agent_that_was_only_quiet(self):
        """Unread mail, a turn without an answer that did not fail, hours without work: none of it is a refusal."""
        self.ok("send", "--to", "a", "--from", "b", "hello")
        self.stop_deferred()
        self.turn(5)
        self.look(700, 5000, 90000)
        self.assertEqual(self.reports(), [])

    def test_a_later_stop_is_a_new_one(self):
        self.turn(5, fails=True)
        self.look(700)
        self.turn(800, "reasoning")
        self.look(900)
        self.turn(1000, fails=True)
        self.look(1010, 1550)
        self.assertEqual(len(self.reports()), 1)
        self.look(1650, 2400)
        self.assertEqual(len(self.reports()), 2)

    def reported_once(self, what):
        self.ok("task", "add", "--owner", "a", "--pri", "P1", "--from", "boss", "--no-bell", "the work")
        self.turn(5, fails=True)
        self.look(700)
        pane = self.state["agents"][0]
        session = pane["agent_session"]
        if what == "away":
            self.state["agents"].remove(pane)
            self.save()
        elif what == "no session":
            self.shows("idle", agent_session=None)
        elif isinstance(what, str):
            self.shows(what)
        else:
            self.ok("task", "update", "T1", *what, "--from", "boss")
        self.look(760)
        if what == "away":
            self.state["agents"].insert(0, pane)
        self.shows("idle", agent_session=session)
        self.look(820, 1600)
        self.assertEqual(len(self.reports()), 1)

    def test_a_new_session_in_the_pane_has_its_own_file(self):
        self.turn(5, fails=True)
        self.ok("join", "a", "--codex", TWO, "--pane", "w1:p1")
        self.shows("idle", agent_session={"agent": "codex", "kind": "id", "value": TWO})
        self.look(700, 1400)
        self.assertEqual(self.reports(), [])

    def test_nothing_is_said_while_a_turn_goes_on(self):
        self.turn(5, fails=True)
        self.shows("working")
        self.look(700, 1400)
        self.shows("blocked")
        self.look(1460, 2400)
        self.assertEqual(self.reports(), [])
        self.shows("idle")
        self.look(2460)
        self.assertEqual(self.reports(), [], "the refusal predates the observed turn")

    def test_the_first_refusal_may_stand_far_from_the_end_of_the_file(self):
        self.turn(5, fails=True)
        self.add(json.dumps({"timestamp": "2026-12-22T00:00:00Z", "type": "response_item",
                             "payload": {"type": "function_call_output", "output": "\u00e9" * 900000}}) + "\n")
        self.turn(200, fails=True)
        self.look(700)
        self.assertEqual(len(self.reports()), 1)

    def test_only_with_a_lead_and_only_the_agent_itself(self):
        self.session("claude")
        self.turn(5, fails=True)
        self.shows("idle", name="b")
        self.look(700)
        self.shows("idle", name="a")
        lead = self.dir / "home/.config/agent-bus/local.json"
        kept = lead.read_text()
        lead.unlink()
        self.look(760)
        self.assertEqual((self.reports(), self.out), ([], []))
        lead.write_text(kept)
        self.look(820)
        self.assertEqual(len(self.reports()), 1)

    def test_a_dry_run_changes_nothing(self):
        self.turn(5, fails=True)
        self.look(60)
        self.set_clock(self.start + 700)
        before = self.files()
        self.assertIn("WOULD TELL boss that a does not answer", self.ok("ping", "--to", "a", "--dry-run"))
        self.assertEqual(self.files(), before)

    def test_damaged_rows_stop_nothing(self):
        self.turn(5, fails=True)
        self.add("{half a row\n", "[1]\n", "7\n", '{"type": "assistant"}\n', '{"type": "assistant", "message": 5}\n', '{"type": "event_msg", "payload": [1]}\n',
                 '{"type": "response_item"}\n', '{"timestamp": 5, "isApiErrorMessage": true}\n', '{"timestamp": "x", "isApiErrorMessage": true}\n', "[" * 100000 + "\n")
        self.look(700, 760)
        self.assertEqual((len(self.reports()), len(self.out)), (1, 1), self.out)


cases(Silence, "a_refusing_model_is_reported_once", Silence.refuses, {"claude": ("claude",), "codex": ("codex",)})
cases(Silence, "a_hung_agent_gives_its_work_away", Silence.hangs, {"claude": ("claude",), "codex": ("codex",)})
cases(Silence, "a_long_command_is_no_hang", Silence.runs_long, {"claude": ("claude",), "codex": ("codex",)})
cases(Silence, "a_stopped_program_hangs_also_in_a_command", Silence.stopped, {"claude": ("claude",), "codex": ("codex",)})
cases(Silence, "an_answer_ends_it", Silence.answered,
      {"text": ("claude", "text"), "reasoning": ("codex", "reasoning"), "message": ("codex", "message"), "call": ("codex", "function_call")})
cases(Silence, "no_second_report_when", Silence.reported_once,
      {"away": ("away",), "no_session": ("no session",), "blocked": ("blocked",), "unknown": ("unknown",),
       "task_blocked": (("--status", "blocked"),), "task_dropped": (("--status", "dropped"),)})
