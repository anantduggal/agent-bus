"""Real board, inbox, registration and reminder decisions. No Herdr, no real CLI sessions."""
import contextlib
import io
import json
import os
import time
from unittest.mock import Mock, patch

from test_activity import CLAUDE, CODEX, SessionBus


NEW = CLAUDE.replace("1", "3")


class SessionPing(SessionBus):
    def setUp(self):
        super().setUp()
        self.clock = time.time()
        self.use(patch("time.time", lambda: self.clock))
        self.command("join", "lead", "--leads", "team")
        self.alerts = []
        self.bus["stands_still"] = lambda *args: False
        self.bus["ring_codex"] = lambda name, sid, text: self.alerts.append((name, text)) or ""
        self.bus["put_line"] = lambda record, text: self.alerts.append(("a", text))
        self.bus["box_problem"] = self.fail
        self.bus["defer_bell"] = self.fail

    def begin(self, name):
        self.command("task", "add", "--owner", name, "--pri", "P1", "--from", "lead", "--no-bell", "the work")
        self.command("read", "--me", name)
        self.name = name
        self.look(0)

    def look(self, seconds, *flags):
        self.clock += seconds
        return self.command("ping", "--to", self.name, *flags)

    def owner(self):
        return self.bus["board_load"]()["tasks"]["T1"]["owner"]

    def three(self):
        for delay in [601, 901, 1801]:
            self.look(delay)

    def transfer(self, name):
        self.begin(name)
        sender = "b" if name == "a" else "a"
        self.command("send", "--from", sender, "--to", name, "--no-bell", "important")
        self.three()
        self.assertEqual([recipient for recipient, _ in self.alerts], [name] * 3)
        self.assertEqual(self.owner(), name)
        self.look(601)
        self.look(601)
        self.assertEqual(self.owner(), "lead")
        mail = self.command("read", "--me", "lead")
        self.assertEqual(mail.count("important"), 1)
        self.assertEqual(mail.count("it has begun nothing"), 1)
        self.assertNotIn("agent-bus look", mail)
        self.assertIn("Run agent-bus now to check its work. Yours now,", mail)

    def test_claude_wait_gets_reminders_then_hands_over(self):
        self.background_wait()
        self.transfer("a")

    def test_codex_gets_reminders_then_hands_over(self):
        self.transfer("b")

    def codex_server(self, state):
        pending = []

        def call(method, **params):
            self.assertEqual(params["threadId"], CODEX)
            if method == "thread/read":
                return {"thread": {"id": CODEX, "status": {"type": state}}}
            if method == "turn/start":
                self.alerts.append(("b", params["input"]))
                return {"turn": {"id": "started"}}
            if method == "thread/queue/add":
                self.alerts.append(("b", params["input"]))
                item = dict(params, id=str(len(self.alerts)))
                if state == "notLoaded":  # a private window has not yet taken it
                    pending.append(item)
                return {"queuedSubmission": item}
            if method == "thread/queue/list":
                return {"data": list(pending), "nextCursor": None}
            self.fail(method)

        self.bus["codex_link"] = lambda: contextlib.nullcontext(call)

    def test_three_distinct_reminders_on_shared_codex(self):
        self.codex_server("idle")
        self.transfer("b")

    def test_one_pending_private_reminder_never_counts_as_three(self):
        self.codex_server("notLoaded")
        self.begin("b")
        self.three()
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(self.bus["ping_memory"]("b")["tasks"]["T1"]["count"], 1)
        self.look(601)
        self.assertEqual(self.owner(), "b")

    def test_running_turn_acceptance_counts_for_the_watcher(self):
        # A different turn can start just after the watcher observed idle.
        self.codex_server("active")
        self.begin("b")
        self.look(601)
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(self.bus["ping_memory"]("b")["tasks"]["T1"]["count"], 1)

    def test_unconfirmed_turn_does_not_prevent_three_later_reminders(self):
        self.codex_server("active")
        self.begin("b")
        with self.bus["codex_link"]() as call:
            def lost(method, **params):
                result = call(method, **params)
                if method == "turn/start":
                    raise ConnectionResetError
                return result

            with patch.dict(self.bus, codex_link=lambda: contextlib.nullcontext(lost)):
                self.look(601)
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(self.bus["ping_memory"]("b")["tasks"]["T1"]["count"], 0)
        self.three()
        self.assertEqual(len(self.alerts), 4)
        self.assertEqual(self.bus["ping_memory"]("b")["tasks"]["T1"]["count"], 3)
        self.assertEqual(self.owner(), "b")
        self.look(601)
        self.assertEqual(self.owner(), "lead")

    def test_one_pass_releases_its_lock(self):
        self.begin("a")
        locks = []
        take = self.bus["take_ping_lock"]
        def track(watch):
            locks.append(take(watch))
            self.addCleanup(locks[-1].close)
            return locks[-1]
        with patch.dict(self.bus, take_ping_lock=track):
            self.look(1)
        self.assertTrue(locks[0].closed)

    def test_another_bell_cannot_confirm_a_failed_reminder(self):
        self.begin("b")
        def unsuccessful(*args):
            # A different sender rings between our failed attempt and the next check.
            (self.root / "b/last_bell").write_text(str(self.clock))
            return "codex queue failed"
        self.bus["ring_codex"] = unsuccessful
        self.three()
        self.look(601)
        self.assertEqual(self.owner(), "b")
        memory = self.bus["ping_memory"]("b")
        self.assertIn("tasks", memory)
        self.assertEqual(memory["tasks"]["T1"]["count"], 0)

    def test_no_transfer_on_a_failed_wake(self):
        self.begin("b")
        self.bus["ring_codex"] = lambda *args: "codex queue failed"
        self.three()
        self.look(601)
        self.assertEqual(self.owner(), "b")
        self.assertEqual(len(self.bus["unread"]("b")), 1)
        memory = self.bus["ping_memory"]("b")
        self.assertIn("tasks", memory)
        self.assertEqual(memory["tasks"]["T1"]["count"], 0)

    def test_codex_turn_between_passes_breaks_the_idle_interval(self):
        self.begin("b")
        self.three()
        self.event("task_started", "new")
        self.event("task_complete", "new")
        self.look(601)
        self.assertEqual(len(self.alerts), 3)
        self.assertEqual(self.owner(), "b")

    def test_claude_turn_between_passes_restarts_idle(self):
        self.begin("a")
        self.claude(statusUpdatedAt=2000)
        self.look(601)
        self.assertFalse(self.alerts)
        self.look(301)
        self.assertEqual(len(self.alerts), 1)

    def test_dry_run_and_opt_out_without_a_pane(self):
        self.begin("b")
        self.assertIn("WOULD PING", self.look(601, "--dry-run"))
        self.assertFalse(self.alerts)
        self.assertFalse(self.bus["unread"]("b"))
        self.command("join", "b", "--ping", "off")
        self.three()
        self.assertEqual(self.owner(), "b")
        self.assertFalse(self.alerts)

    def test_read_mail_invalidates_a_silence_decision(self):
        self.begin("b")
        self.three()
        self.command("read", "--me", "b")
        self.look(601)
        self.assertEqual(len(self.alerts), 3)
        self.assertEqual(self.owner(), "b")

    def test_work_appearing_during_a_pass_stops_the_bell(self):
        self.begin("b")
        def swarm():
            self.event("task_started", "another")
            return []
        with patch.dict(self.bus, swarm_rows=swarm):
            self.assertIn("moved", self.look(601))
        self.assertFalse(self.alerts)

    def test_work_appearing_during_a_pass_stops_handover(self):
        self.begin("b")
        self.three()
        def check(*args):
            self.event("task_started", "back")
            return ""
        with patch.dict(self.bus, failing_since=check):
            self.look(601)
        self.assertEqual(len(self.alerts), 3)
        self.assertEqual(self.owner(), "b")

    def test_silent_codex_turn_hands_over_without_a_pane(self):
        self.begin("b")
        self.event("task_started", "working", self.bus["utc"](self.clock))
        self.look(1790)
        self.assertEqual(self.owner(), "b")
        self.look(20)
        self.assertEqual(self.owner(), "lead")
        self.assertIn("it hangs in the middle of a turn", self.command("read", "--me", "lead"))

    def claude_turn(self):
        self.begin("a")
        self.claude(status="busy", statusUpdatedAt=2000)
        log = self.root / f".claude/projects/p/{CLAUDE}.jsonl"
        log.parent.mkdir(parents=True)
        row = {"type": "user", "message": {"role": "user", "content": "go"}, "timestamp": self.bus["utc"](self.clock)}
        log.write_text(json.dumps(row) + "\n")
        return log

    def test_silent_claude_turn_uses_the_last_input_before_compaction(self):
        log = self.claude_turn()
        # A summary can arrive after a newer message, carrying its original timestamp.
        with log.open("a") as f:
            print(json.dumps({"type": "user", "isCompactSummary": True, "timestamp": self.bus["utc"](self.clock - 3000),
                              "message": {"role": "user", "content": "summary"}}), file=f)
        self.look(120)
        self.assertEqual(self.owner(), "a")
        self.look(1700)
        self.assertEqual(self.owner(), "lead")
        self.assertIn("it hangs in the middle of a turn", self.command("read", "--me", "lead"))

    def test_waiting_claude_has_no_call_in_its_log_yet(self):
        self.claude_turn()
        self.claude(status="waiting", waitingFor="permission prompt", statusUpdatedAt=3000)
        self.look(3601)
        self.assertEqual(self.owner(), "a")

    def test_a_build_can_outlive_a_claude_turn(self):
        self.claude_turn()
        self.claude(status="shell", statusUpdatedAt=3000)
        self.processes[15] = (11, "make", "start")
        self.assertEqual(self.states()["a"], "working")
        self.look(3601)
        self.assertEqual(self.owner(), "a")

    def test_a_build_can_outlive_a_codex_turn(self):
        self.begin("b")
        self.event("task_started", "build")
        self.commands({"7": {"status": "Running"}})
        self.event("task_complete", "build")
        self.assertEqual(self.states()["b"], "working")
        self.look(3601)
        self.assertEqual(self.owner(), "b")

    def test_a_live_command_or_an_approval_is_no_hang(self):
        self.begin("b")
        self.event("task_started", "working")
        self.append("response_item", {"type": "custom_tool_call", "call_id": "c1", "name": "exec_command"})
        self.processes[23] = (22, "/bin/sleep", "Wed Dec 9 12:00:06 2026")
        self.look(3601)
        del self.processes[23]
        self.look(3601)
        self.assertEqual(self.owner(), "b")
        self.assertFalse(self.alerts)
        self.event("task_complete", "working")
        self.look(1)
        self.look(601)
        self.assertEqual(len(self.alerts), 1)

    def test_a_stopped_session_is_reported(self):
        self.begin("b")
        self.event("task_started", "working")
        self.append("response_item", {"type": "function_call", "call_id": "c1", "name": "shell"})
        with patch.dict(self.bus, stands_still=lambda *args: True):
            self.look(3601)
        self.assertEqual(self.owner(), "lead")

    def test_no_swarm_pane_does_not_match_an_unrelated_agent(self):
        self.begin("b")
        with patch.dict(self.bus, swarm_rows=lambda: [{"name": "other", "sid": "another", "subs": 1}]):
            self.look(601)
        self.assertEqual(len(self.alerts), 1)

    def test_a_pane_assigned_during_delivery_is_never_typed_into(self):
        self.begin("a")
        ring = self.bus["ring"]
        def reassign(*args, **kw):
            self.command("join", "a", "--pane", "w1:p8")
            return ring(*args, **kw)
        with patch.dict(self.bus, ring=reassign):
            self.look(601)
        self.assertEqual(len(self.alerts), 1)

    def test_sustained_failures_reach_the_lead(self):
        self.begin("b")
        stamp = self.bus["utc"]()
        with self.log.open("a") as f:
            print(json.dumps({"type": "event_msg", "timestamp": stamp, "payload":
                              {"type": "task_started", "turn_id": "failed"}}), file=f)
            print(json.dumps({"type": "event_msg", "timestamp": stamp, "payload":
                              {"type": "task_complete", "turn_id": "failed", "error": "no"}}), file=f)
        self.look(601)
        self.assertEqual(self.owner(), "lead")
        self.assertIn("every request", self.command("read", "--me", "lead"))

    def close_window(self, name):
        pid = 11 if name == "a" else 22
        self.dead.add(pid)
        del self.processes[pid]
        if name == "a":
            self.record.unlink()
        else:
            self.bus["writers"] = lambda path: []

    def test_closed_window_hands_over_all_work_once(self):
        self.begin("a")
        self.command("task", "add", "--owner", "a", "--from", "lead", "--pri", "P2", "--no-bell", "follow up")
        self.command("send", "--from", "b", "--to", "a", "--no-bell", "important")
        self.close_window("a")
        self.assertEqual(self.states()["a"], "gone")
        self.look(1)
        self.look(299)
        self.assertEqual(self.owner(), "a")
        self.assertFalse(self.bus["unread"]("lead"))
        self.assertIn("WOULD TELL", self.look(1, "--dry-run"))
        self.assertEqual(self.owner(), "a")
        self.look(0)
        self.look(1)
        self.look(601)
        tasks = self.bus["board_load"]()["tasks"]
        self.assertEqual([t["owner"] for t in tasks.values()], ["lead", "lead"])
        mail = self.command("read", "--me", "lead")
        self.assertEqual(mail.count("its session closed"), 1)
        self.assertIn("tasks T1, T2", mail)
        self.assertEqual(mail.count("important"), 1)
        self.assertFalse(self.alerts)

    def test_rejoin_stops_forwarding(self):
        self.begin("b")
        self.close_window("b")
        self.look(1)
        self.look(300)
        self.assertEqual(self.owner(), "lead")
        self.command("read", "--me", "lead")
        self.processes[24] = (1, "/app/codex", "Wed Dec 9 12:00:01 2026")
        self.bus["writers"] = lambda path: ["24"]
        self.command("join", "b", "--codex", CODEX)
        self.command("send", "--from", "a", "--to", "b", "--no-bell", "new mail")
        self.look(601)
        self.assertEqual(self.states()["b"], "idle")
        self.assertFalse(self.bus["unread"]("lead"))
        self.assertIn("new mail", self.command("read", "--me", "b"))

    def test_a_watcher_can_establish_identity_after_join(self):
        with patch.dict(self.bus, process_tree=lambda: {}), patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": CLAUDE}):
            self.command("join", "a", "--here")
        self.name = "a"
        self.look(1, "--dry-run")
        self.states()
        self.command("who")
        self.assertNotIn("a", self.bus["read_local"]("local.json").get("process", {}))
        self.begin("a")
        self.close_window("a")
        self.look(1)
        self.look(300)
        self.assertEqual(self.owner(), "lead")

    def test_unreadable_and_opted_out_sessions_keep_their_work(self):
        self.begin("b")
        self.bus["writers"] = Mock(side_effect=PermissionError)
        self.look(3601)
        self.look(300)
        self.assertEqual(self.owner(), "b")
        self.command("join", "b", "--ping", "off")
        self.close_window("b")
        self.look(3601)
        self.assertEqual(self.owner(), "b")

    def test_rejoin_before_transfer_keeps_the_work(self):
        self.begin("b")
        self.close_window("b")
        self.look(1)
        def reopen(*args, **kwargs):
            self.processes[24] = (1, "/app/codex", "Wed Dec 9 12:00:01 2026")
            self.bus["writers"] = lambda path: ["24"]
            self.command("join", "b", "--codex", CODEX)
            return []
        with patch.dict(self.bus, writers=reopen):
            self.assertIn("moved", self.look(300))
        self.assertEqual(self.owner(), "b")
        self.assertFalse(self.bus["unread"]("lead"))

    def test_chat_closed_while_another_chat_keeps_the_writer_alive(self):
        other = CODEX.replace("2", "4")
        first = self.log
        self.log = first.with_name(f"rollout-{other}.jsonl")
        self.event("task_started", "second")
        self.command("join", "c", "--codex", other)
        self.begin("b")
        self.look(601)
        self.assertEqual(self.owner(), "b")
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(self.states()["b"], "idle")
        self.assertEqual(self.states()["c"], "working")
        self.assertNotIn("b", self.bus["read_local"]("local.json").get("process", {}))
        self.bus["herdr_agents"] = lambda: {"w1:p1": {"name": "b", "agent_status": "working",
                                                    "agent_session": {"value": other}}}
        self.bus["writers"] = lambda path: [] if path == str(first) else ["22"]
        self.assertIn(22, self.processes)
        self.assertEqual(self.states()["b"], "gone")
        self.assertEqual(self.states()["c"], "working")
        self.look(1)
        self.look(299)
        self.assertEqual(self.owner(), "b")
        self.look(1)
        self.assertEqual(self.owner(), "lead")

    def test_watch_log_respects_the_foreground_terminal(self):
        def watch(terminal, foreground):
            output = io.StringIO()
            output.isatty = lambda: terminal
            output.fileno = lambda: 1
            args = self.parser.parse_args(["ping", "--to", "a", "--watch", "60"])
            with contextlib.redirect_stdout(output), patch("time.sleep", side_effect=KeyboardInterrupt), \
                    patch("os.tcgetpgrp", return_value=os.getpgrp() if foreground else os.getpgrp() + 1):
                args.run(args)
            return output.getvalue()
        self.assertEqual(watch(True, False), "")
        self.assertEqual(json.loads((self.root / "pinger.json").read_text())["to"], "a")
        self.assertIn("skip", watch(True, True))
        self.assertIn("skip", watch(False, False))

    def test_four_minute_restart_keeps_the_task(self):
        self.begin("b")
        self.close_window("b")
        self.look(0)
        self.processes[24] = (1, "/app/codex", "Wed Dec 9 12:00:01 2026")
        self.bus["writers"] = lambda path: ["24"]
        self.command("join", "b", "--codex", CODEX)
        self.look(240)
        self.look(61)
        self.assertEqual(self.owner(), "b")
        self.assertFalse(self.bus["unread"]("lead"))

    def test_watcher_starts_after_the_window_closed(self):
        self.command("task", "add", "--owner", "a", "--pri", "P1", "--from", "lead", "--no-bell", "work")
        self.name = "a"
        self.close_window("a")
        self.look(3600)
        self.look(299)
        self.assertEqual(self.owner(), "a")
        self.look(1)
        self.assertEqual(self.owner(), "lead")

    def test_unreadable_look_breaks_confirmed_absence(self):
        self.begin("b")
        self.close_window("b")
        self.look(0)
        with patch.dict(self.bus, process_tree=Mock(side_effect=PermissionError)):
            self.look(240)
        self.look(61)
        self.look(299)
        self.assertEqual(self.owner(), "b")
        self.look(1)
        self.assertEqual(self.owner(), "lead")

    def test_unreadable_final_check_restarts_absence(self):
        self.begin("a")
        self.close_window("a")
        self.look(0)
        with patch.dict(self.bus, process_tree=Mock(side_effect=[self.processes, PermissionError])):
            self.look(300)
        self.look(1)
        self.look(299)
        self.assertEqual(self.owner(), "a")
        self.look(1)
        self.assertEqual(self.owner(), "lead")

    def test_closed_without_a_lead_does_not_get_reminders(self):
        self.command("join", "lead", "--leads", "none")
        self.begin("b")
        self.close_window("b")
        self.look(0)
        self.look(601)
        self.assertFalse(self.alerts)
        self.assertFalse(self.bus["unread"]("b"))
        self.assertEqual(self.owner(), "b")

    def test_missed_herdr_answers_keep_the_pane_clock(self):
        name = "builder"
        self.command("join", name, "--pane", "w1:p1")
        self.name = name
        seen = {"w1:p1": {"name": name, "agent_status": "idle", "state_change_seq": 8}}
        self.bus["herdr_agents"] = lambda: seen
        start = self.clock
        self.look(0)
        before = self.bus["ping_memory"](name)
        for delay in (270, 240):
            with patch.dict(self.bus, herdr_agents=lambda: None):
                self.assertIn("skip: herdr did not answer", self.look(delay))
                self.assertEqual(self.bus["ping_memory"](name), before)
        self.look(30)
        self.assertEqual(self.clock - start, 540)
        self.assertEqual(self.bus["ping_memory"](name)["idle_since"], start)
        with patch.dict(self.bus, herdr_agents=lambda: {}):
            self.look(1)
            self.assertNotEqual(self.bus["ping_memory"](name)["idle_since"], start)

    def test_restart_in_a_pane_keeps_the_work(self):
        self.command("join", "b", "--pane", "w1:p1")
        pane = {"name": "b", "agent": "codex", "agent_status": "working", "agent_session": {"value": NEW}}
        self.bus["herdr_agents"] = lambda: {"w1:p1": pane}
        self.begin("b")
        self.close_window("b")
        for name in ("b", None):
            pane["name"] = name
            self.look(1)
            self.look(601)
            self.assertEqual(self.owner(), "b")
            self.assertFalse(self.bus["unread"]("lead"))

    def test_join_in_a_pane_follows_it_through_clear(self):
        with patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": CLAUDE, "HERDR_PANE_ID": "w1:p1"}):
            self.command("join", "worker", "--here", "--group", "team")
        self.assertEqual(self.bus["config"]()["agents"]["worker"]["pane"], "w1:p1")
        self.claude(sessionId=NEW)
        pane = {"name": "worker", "agent": "claude", "agent_status": "idle", "state_change_seq": 8,
                "agent_session": {"value": NEW}}
        self.bus["herdr_agents"] = lambda: {"w1:p1": pane}
        self.bus["box_problem"] = lambda *args: ""
        self.bus["ring_pane"] = Mock(return_value=("", "bell rung"))
        self.begin("worker")
        self.look(601)
        self.bus["ring_pane"].assert_called_once()
        self.assertFalse(self.alerts)

    def test_join_in_a_terminal_leaves_the_old_pane(self):
        self.command("join", "b", "--pane", "w1:p1")
        self.bus["herdr_agents"] = lambda: None
        with patch.dict(os.environ, {"CODEX_THREAD_ID": CODEX}):
            self.command("join", "b", "--here")
            self.assertEqual(self.bus["config"]()["agents"]["b"]["pane"], "w1:p1")
            self.command("join", "b", "--here", "--pane", "none")
        self.assertIsNone(self.bus["config"]()["agents"]["b"]["pane"])
        self.begin("b")
        self.look(601)
        self.assertEqual(len(self.alerts), 1)
        self.close_window("b")
        self.look(1)
        self.look(300)
        self.assertEqual(self.owner(), "lead")

    def test_join_respects_an_explicit_pane_and_checks_the_implicit_one(self):
        self.command("join", "b", "--pane", "w1:p1")
        with patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": CLAUDE, "HERDR_PANE_ID": "w1:p1"}):
            with self.assertRaisesRegex(SystemExit, "is b's"):
                self.command("join", "worker", "--here")
            os.environ["HERDR_PANE_ID"] = "w1:p3"
            self.command("join", "worker", "--here", "--pane", "w1:p2")
            self.assertEqual(self.bus["config"]()["agents"]["worker"]["pane"], "w1:p2")
            self.command("join", "worker", "--here")
            self.assertEqual(self.bus["config"]()["agents"]["worker"]["pane"], "w1:p2")
            self.command("join", "worker", "--here", "--pane", "none")
            self.assertIsNone(self.bus["config"]()["agents"]["worker"]["pane"])

    def test_clear_keeps_mail_status_and_reminders_in_the_same_process(self):
        self.claude(sessionId=NEW, status="busy")
        self.assertEqual(self.states()["a"], "working")
        self.assertIn("state=working", next(line for line in self.command("who").splitlines() if line.startswith("a ")))
        with patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": NEW}):
            self.assertEqual(self.bus["name_here"](), "a")
        arrived = []
        self.bus["put_line"] = lambda record, text: arrived.append((record["sessionId"], text))
        self.bus["seen_in_chat"] = lambda sid, *args: "read" if sid == NEW else ""
        self.assertIn("read by a", self.command("send", "--from", "b", "--to", "a", "hello"))
        self.assertIn("hello", arrived[0][1])
        self.claude(sessionId=NEW)
        self.begin("a")
        self.look(601)
        self.assertEqual([sid for sid, _ in arrived], [NEW, NEW])
        self.assertIn("unread for a", arrived[1][1])
        self.close_window("a")
        self.look(1)
        self.look(300)
        self.assertEqual(self.owner(), "lead")

    def test_clear_cannot_move_mail_to_another_process(self):
        for change in (dict(pid=99), dict(procStart="later")):
            self.claude(sessionId=NEW, **change)
            self.assertIsNone(self.bus["session_of"]("a")[0])
            self.assertEqual(self.states()["a"], "?")
        self.claude(sessionId=NEW)
        with patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": NEW}):
            self.command("join", "c", "--here")
            self.assertEqual(self.bus["name_here"](), "c")
        self.assertFalse(self.bus["registered"]("a"))
        self.assertIsNone(self.bus["session_of"]("a")[0])
        self.assertEqual(self.bus["session_of"]("c")[0]["sessionId"], NEW)

    def test_clear_checks_the_new_session_against_quiet_and_renamed_panes(self):
        self.claude(sessionId=NEW)
        self.bus["herdr_agents"] = lambda: {"w1:p2": {"name": "other", "agent_session": {"value": NEW}}}
        self.assertIsNone(self.bus["session_of"]("a")[0])
        self.assertEqual(self.states()["a"], "?")
        self.command("join", "other", "--quiet-pane", "w1:p2")
        self.bus["herdr_agents"] = lambda: {}
        self.assertIsNone(self.bus["session_of"]("a")[0])
        self.assertEqual(self.states()["a"], "?")

    def test_a_pane_without_a_session_needs_a_reply_before_observing(self):
        self.command("join", "builder", "--pane", "w1:p1")
        self.name = "builder"
        self.assertIn("skip: herdr did not answer", self.look(0))
        self.assertFalse((self.root / self.name / "ping.json").exists())
