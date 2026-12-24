"""The CLI on a private bus, with no Herdr or swarm on PATH. Only OS observations are supplied."""
import contextlib
import fcntl
import io
import json
import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from harness import TOOL


CLAUDE, CODEX = ("-".join(str(n) * k for k in (8, 4, 4, 4, 12)) for n in (1, 2))  # built, so that no scan takes them for real ids


class SessionBus(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.use(patch.dict(os.environ, {"HOME": folder.name, "AGENT_BUS_ROOT": folder.name, "PATH": ""}, clear=True))
        self.bus = runpy.run_path(str(TOOL))["cmd_now"].__globals__
        self.parser = self.bus["build_parser"]()
        self.processes = {11: (1, "claude", "start"), 12: (11, "caffeinate", "start"), 22: (1, "/app/codex", "Wed Dec 9 12:00:00 2026")}
        self.snapshot = self.bus.get("process_tree")
        self.observe_writers = self.bus["writers"]
        self.dead = set()
        self.use(patch.dict(self.bus, is_gone=self.dead.__contains__, process_tree=lambda: self.processes, writers=lambda path: ["22"]))
        self.record = self.root / ".claude/sessions/11.json"
        self.record.parent.mkdir(parents=True)
        self.claude()
        self.log = self.root / f".codex/sessions/2026/01/01/rollout-{CODEX}.jsonl"
        self.log.parent.mkdir(parents=True)
        self.event("task_started")
        self.call("2026-12-09T12:00:06Z")
        self.event("task_complete", stamp="2026-12-09T12:00:08Z")
        for name, key, sid in (("a", "CLAUDE_CODE_SESSION_ID", CLAUDE), ("b", "CODEX_THREAD_ID", CODEX)):
            with patch.dict(os.environ, {key: sid}):
                self.command("join", name, "--here", "--group", "team")

    def use(self, change):
        change.start()
        self.addCleanup(change.stop)

    def command(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            parsed = self.parser.parse_args(args)
            parsed.run(parsed)
        return out.getvalue()

    def claude(self, **kwargs):
        record = dict(sessionId=CLAUDE, pid=11, procStart="start", messagingSocketPath="live",
                      status="idle", statusUpdatedAt=1000)
        self.record.write_text(json.dumps({**record, **kwargs}))

    def append(self, kind, payload, stamp="2026-12-09T12:00:08Z"):
        with self.log.open("a") as file:
            print(json.dumps({"type": kind, "timestamp": stamp, "payload": payload}), file=file)

    def event(self, kind, turn="first", stamp="2026-12-09T12:00:05Z"):
        self.append("event_msg", {"type": kind, "turn_id": turn}, stamp)

    def call(self, stamp, kind="function_call"):
        self.append("response_item", {"type": kind}, stamp)

    def commands(self, sessions, **fields):
        commands = {"sessions": sessions, **fields} if sessions is not None else None
        self.append("world_state", {"state": {"command_sessions": commands}, "full": False})

    def ended(self, number):
        self.append("event_msg", {"type": "item_completed", "item": {"type": "CommandExecution", "process_id": number}})

    def states(self):
        view = json.loads(self.command("now", "--json"))
        return {row["name"]: row["state"] for row in view["agents"]}

    def background_wait(self):
        lock = self.root / "a/wait.lock"
        lock.parent.mkdir(exist_ok=True)
        handle = lock.open("w")
        self.addCleanup(handle.close)
        fcntl.flock(handle, fcntl.LOCK_SH)
        self.processes.update({13: (11, "sh", "start"), 14: (13, "python", "start")})
        self.bus["writers"] = lambda path: ["14"] if Path(path) == lock.resolve() else ["22"]
        self.claude(status="shell")
        return handle


class Activity(SessionBus):
    def resume_quiet_chat(self, quiet_name, status, sid, kind="codex"):
        self.command("join", "lead", "--leads", "team")
        self.command("join", "c", "--pane", "w1:p2", "--group", "team")
        row = dict(agent=kind, pane_id="w1:p1", agent_session={"agent": kind, "value": sid})
        panes, reads = [row], []

        def herdr(*args):
            if args == ("agent", "list"):
                return Mock(stdout=json.dumps({"result": {"agents": panes}}))
            if args == ("pane", "get", "w1:p2"):
                return Mock(returncode=0, stdout=json.dumps({"result": {"pane": row}}))
            self.assertEqual(args[:3], ("pane", "read", "w1:p2"))
            reads.append(args[2])
            if status == "idle":
                if kind == "claude":
                    return Mock(returncode=0, stdout="text\n────\n❯ \n────\n")
                return Mock(returncode=0, stdout="text\n\n› \x1b[2mAsk Codex\x1b[0m\n\n  model\n")
            return Mock(stdout="Allow this command?\n$ echo example\n› 1. Yes\n2. No\nEsc to cancel")

        self.bus["ask_herdr"] = herdr
        said = self.command("join", quiet_name, "--quiet-pane", "w1:p1")
        watcher = self.bus["StuckWatch"]("c")
        panes.clear()
        watcher.look()
        row.update(pane_id="w1:p2", agent_status=status, state_change_seq=7)
        panes.append(row)
        return row, reads, watcher, said

    def check_quiet_dialog(self, quiet_name, sid, kind="codex"):
        _, reads, watcher, said = self.resume_quiet_chat(quiet_name, "blocked", sid, kind)
        for _ in range(2):
            watcher.look()
        self.assertEqual(self.bus["unread"]("lead"), [])
        self.assertEqual((reads, self.bus["open_questions"]()), ([], []))
        self.assertIn("nor where its session moves", said)

        self.command("join", quiet_name, "--quiet-pane", "none")
        for _ in range(2):
            watcher.look()
        message, = self.bus["unread"]("lead")
        self.assertIn("Allow this command?", message["text"])

    def test_a_quiet_codex_dialog_stays_private_after_resume_in_another_pane(self):
        self.check_quiet_dialog("b", CODEX)

    def test_the_lead_can_make_another_chats_dialog_private(self):
        self.check_quiet_dialog("lead", CODEX.replace("2", "3"))

    def check_quiet_mail(self, kind):
        row, reads, _, _ = self.resume_quiet_chat("lead", "idle", CODEX.replace("2", "3"), kind)
        self.bus["defer_bell"] = Mock(return_value=1)
        self.bus["last_bell"] = lambda name: 0
        with patch("subprocess.run", return_value=Mock(returncode=0)) as prompt:
            for flags in ((), ("--urgent",)):
                with self.subTest(flags=flags):
                    prompt.reset_mock()
                    self.command("send", "--to", "c", "--from", "a", *flags, "hello")
                    prompt.assert_not_called()
                    self.assertEqual(reads, [])
            prompt.reset_mock()
            row["agent_session"]["value"] = CODEX.replace("2", "4")
            self.command("bell", "--to", "c")
            prompt.assert_called_once()
            self.assertEqual(prompt.call_args.args[0][:4], ["herdr", "agent", "prompt", "w1:p2"])
            row["agent_session"]["value"] = CODEX.replace("2", "3")
            self.command("join", "lead", "--quiet-pane", "none")
            for flags in ((), ("--urgent",)):
                prompt.reset_mock()
                self.command("send", "--to", "c", "--from", "a", *flags, "hello")
                prompt.assert_called_once()

    def test_a_resumed_quiet_chat_gets_no_typed_mail(self):
        self.check_quiet_mail("codex")

    def test_a_resumed_quiet_claude_keeps_its_privacy(self):
        self.check_quiet_mail("claude")
        self.check_quiet_dialog("lead", CLAUDE.replace("1", "3"), "claude")

    def test_a_wrong_pane_report_cannot_silence_a_registered_queue(self):
        self.resume_quiet_chat("lead", "idle", CODEX)
        self.bus["defer_bell"] = Mock(return_value=1)
        self.bus["ring_live"] = Mock(return_value="")
        self.bus["ring_codex"] = queue = Mock(return_value="")
        self.command("send", "--to", "b", "--from", "a", "hello")
        queue.assert_called_once()
        self.assertEqual(queue.call_args.args[:2], ("b", CODEX))

    def test_now_and_who_show_the_joined_sessions(self):
        self.assertEqual(self.states(), {"a": "idle", "b": "idle"})
        self.assertNotIn("herdr did not answer", self.command("now"))
        self.claude(status="busy")
        self.event("task_started", "second")
        self.assertEqual(self.states(), {"a": "working", "b": "working"})
        self.assertEqual(self.command("who").count("state=working"), 2)

    def test_only_the_wait_branch_is_idle(self):
        handle = self.background_wait()
        self.assertEqual(self.states()["a"], "idle")
        self.processes[15] = (11, "sh", "start")
        self.processes[16] = (15, "make", "start")
        self.assertEqual(self.states()["a"], "working")
        self.processes[15] = (13, "make", "start")
        self.assertEqual(self.states()["a"], "working")
        del self.processes[15], self.processes[16]
        self.bus["writers"] = lambda path: ["999"]
        self.assertNotEqual(self.states()["a"], "idle")
        self.bus["writers"] = lambda path: ["14"]
        handle.close()
        self.assertNotEqual(self.states()["a"], "idle")

    def test_one_codex_writer_can_serve_an_idle_and_a_working_chat(self):
        other = CODEX.replace("2", "3")
        first = self.log
        self.log = first.with_name(f"rollout-{other}.jsonl")
        self.event("task_started", "second")
        self.call("2026-12-09T12:00:11Z")
        self.processes[23] = (22, "/bin/sleep", "Wed Dec 9 12:00:11 2026")
        self.command("join", "c", "--codex", other)
        self.assertEqual(self.states(), {"a": "idle", "b": "idle", "c": "working"})
        rows = self.command("who").splitlines()
        for name, state in (("b", "idle"), ("c", "working")):
            self.assertIn("state=" + state, next(line for line in rows if line.startswith(name + " ")))
        self.event("turn_aborted", "second")
        self.assertEqual(self.states()["c"], "idle")
        self.log = first
        self.event("task_started", "third")
        self.assertEqual(self.states(), {"a": "idle", "b": "working", "c": "idle"})

    def test_codex_requires_evidence_of_a_turn_in_its_own_log(self):
        self.log.write_text("")
        self.processes[23] = (22, "/bin/sleep", "Wed Dec 9 12:00:11 2026")
        self.call("2026-12-09T12:00:11Z")
        self.assertEqual(self.states()["b"], "?")
        self.event("task_complete")
        self.assertEqual(self.states()["b"], "?")
        self.event("task_started", "new")
        self.event("task_complete", "new")
        self.event("task_complete", "new")
        self.assertEqual(self.states()["b"], "?")

    def test_yielded_command_ends_after_the_turn(self):
        self.event("task_started", "sleep")
        self.commands({"7": {"status": "Running"}})
        self.event("task_complete", "sleep")
        self.commands({"7": {"in_use": False}})
        self.assertEqual(self.states()["b"], "working")
        self.ended("8")
        self.assertEqual(self.states()["b"], "working")
        self.ended("7")
        self.assertEqual(self.states()["b"], "idle")
        self.commands({"7": {"status": "Running"}})
        self.assertEqual(self.states()["b"], "working")
        self.commands({"7": {"status": "Exited"}})
        self.assertEqual(self.states()["b"], "idle")

    def test_command_snapshots_and_removals_end_the_previous_state(self):
        for reset in ({"7": None}, None):
            self.commands({"7": {"status": "Running"}})
            self.commands(reset)
            self.assertEqual(self.states()["b"], "idle")
        self.commands({"7": {"status": "Running"}})
        self.append("world_state", {"state": {}, "full": True})
        self.assertEqual(self.states()["b"], "idle")
        self.commands({}, omitted=1)
        self.assertEqual(self.states()["b"], "?")
        self.commands({"8": {"status": "Running"}})
        self.assertEqual(self.states()["b"], "working")

    def test_two_chats_ignore_the_shared_servers_pane(self):
        other = CODEX.replace("2", "3")
        self.log = self.log.with_name(f"rollout-{other}.jsonl")
        self.event("task_started", "second")
        row = {"name": "b", "agent": "codex", "agent_session": {"value": other}, "agent_status": "working"}
        self.bus["herdr_agents"] = lambda: {"w1:p1": row}
        self.command("join", "b", "--pane", "w1:p1")
        self.command("join", "c", "--pane", "w1:p3")
        with patch.dict(os.environ, {"HERDR_PANE_ID": "w1:p1", "CODEX_THREAD_ID": other}):
            try:
                self.command("join", "c", "--here")
            except SystemExit as exc:
                self.fail(str(exc))
            self.assertEqual(self.bus["config"]()["agents"]["c"]["pane"], "w1:p3")
            self.command("join", "c", "--pane", "none")
            self.assertEqual(self.bus["name_here"](), "c")
        self.assertEqual(self.states()["b"], "working")  # the explicit pane is busy
        self.assertEqual(self.states()["c"], "working")  # its own chat is busy, even under the wrong pane name
        calls = []
        self.bus["ring_codex"] = lambda name, sid, text: calls.append((name, sid)) or ""
        self.bus["defer_bell"] = lambda *a, **kw: None
        for name in ("b", "c"):
            self.command("send", "--to", name, "--from", "a", "hello")
        self.assertEqual(calls, [("b", CODEX), ("c", other)])
        self.command("join", "b", "--codex", CODEX)
        self.assertEqual(self.bus["config"]()["agents"]["b"]["pane"], "w1:p1")
        self.command("join", "b", "--pane", "none")
        self.assertIsNone(self.bus["config"]()["agents"]["b"]["pane"])
        self.assertNotIn("b", self.bus["read_local"]("local.json").get("process", {}))
        self.bus["swarm_rows"] = lambda: [{"name": "b", "pane": "w1:p1"}]
        self.assertEqual(self.states()["b"], "idle")

    def test_closed_chat_receives_a_line_on_resume_unless_it_has_a_pane(self):
        self.bus["writers"] = lambda path: []
        calls = []
        self.bus["ring_codex"] = lambda name, sid, text: calls.append(sid) or ""
        self.bus["defer_bell"] = lambda *a, **kw: None
        self.bus["ring_pane"] = lambda name, pane, text: (calls.append(pane) or "", "bell rung")
        self.command("send", "--to", "b", "--from", "a", "first")
        self.assertEqual(calls, [CODEX])
        self.assertIn("first", self.command("read", "--me", "b"))
        self.command("join", "b", "--pane", "w1:p2")
        self.bus["herdr_agents"] = lambda: {"w1:p2": {"name": "b", "agent": "claude"}}
        (self.root / "b/last_bell").write_text("0")
        self.command("send", "--to", "b", "--from", "a", "second")
        self.assertEqual(calls, [CODEX, "w1:p2"])

    def test_no_pane_needs_no_access_to_the_writer_list(self):
        self.bus["writers"] = Mock(side_effect=PermissionError)
        self.bus["ring_codex"] = queue = Mock(return_value="")
        self.bus["defer_bell"] = Mock(return_value=1)
        self.command("send", "--to", "b", "--from", "a", "hello")
        queue.assert_called_once()
        self.assertEqual(queue.call_args.args[:2], ("b", CODEX))

    def test_closed_chat_keeps_its_bell_when_the_pane_is_gone(self):
        self.command("join", "b", "--pane", "w1:p2")
        self.bus["writers"] = lambda path: []
        self.bus["ring_codex"] = queue = Mock(return_value="")
        self.bus["defer_bell"] = Mock(return_value=1)
        for row in (None, {"agent": None}, {"name": "c", "agent": "codex"}):
            self.bus["herdr_agents"] = Mock(return_value={} if row is None else {"w1:p2": row})
            pane = {"pane_id": "w1:p2", "agent": (row or {}).get("agent")}
            reply = Mock(returncode=int(row is None), stdout=json.dumps({"result": {"pane": pane}}),
                         stderr="pane_not_found" if row is None else "")
            self.bus["ask_herdr"] = Mock(return_value=reply)
            for flags in ((), ("--urgent",)):
                with self.subTest(row=row, flags=flags):
                    self.command("send", "--to", "b", "--from", "a", *flags, "hello")
                    queue.assert_called_once()
                    self.assertEqual(queue.call_args.args[:2], ("b", CODEX))
                    self.assertIn("read --me b", queue.call_args.args[2])
                    queue.reset_mock()
                    self.command("read", "--me", "b")
                    (self.root / "b/last_bell").write_text("0")

    def test_closed_chat_needs_a_named_pane_for_ordinary_mail(self):
        self.command("join", "b", "--pane", "w1:p2")
        self.bus["writers"] = lambda path: []
        self.bus["defer_bell"] = Mock(return_value=1)
        calls = []
        self.bus["ring_codex"] = lambda name, sid, text: calls.append(sid) or ""
        self.bus["ring_pane"] = lambda name, pane, text: (calls.append(pane) or "", "bell rung")
        for row, ordinary, urgent in (
            ({"agent": "claude", "name": None}, CODEX, "w1:p2"),
            ({"agent": "codex", "name": None}, CODEX, "w1:p2"),
            ({"agent": "other"}, CODEX, "w1:p2"),
            ({"agent": "claude", "name": "b"}, "w1:p2", "w1:p2"),
            ({"agent": "codex", "name": "b"}, "w1:p2", "w1:p2"),
            ({"agent": "codex", "name": "c"}, CODEX, CODEX),
            ({"agent": None}, CODEX, CODEX),
        ):
            self.bus["herdr_agents"] = Mock(return_value={"w1:p2": row})
            for flags, expected in (((), ordinary), (("--urgent",), urgent)):
                with self.subTest(row=row, flags=flags):
                    calls.clear()
                    self.command("send", "--to", "b", "--from", "a", *flags, "hello")
                    self.command("read", "--me", "b")
                    (self.root / "b/last_bell").write_text("0")
                    self.assertEqual(calls, [expected])

    def test_closed_chat_leaves_a_busy_box_with_its_agent(self):
        self.command("join", "b", "--pane", "w1:p2")
        self.bus["writers"] = lambda path: []
        self.bus["herdr_agents"] = lambda: {"w1:p2": {"name": "b", "agent": "codex"}}
        self.bus["ring_codex"] = queue = Mock(return_value="")
        self.bus["defer_bell"] = Mock(return_value=1)
        for reason in ("a dialog is open", "text in its input box"):
            self.bus["box_problem"] = Mock(return_value=reason)
            self.assertIn(reason, self.command("send", "--to", "b", "--from", "a", "hello"))
            queue.assert_not_called()

    def test_a_held_bell_rechecks_the_pane_after_herdr_quits(self):
        self.command("join", "b", "--pane", "w1:p2")
        self.bus["writers"] = lambda path: []
        self.bus["herdr_agents"] = shown = Mock(return_value={"w1:p2": {"name": "b", "agent": "codex"}})
        self.bus["box_problem"] = Mock(return_value="text in its input box")
        self.bus["ring_codex"] = queue = Mock(return_value="")
        self.bus["defer_bell"] = Mock(return_value=1)
        self.command("send", "--to", "b", "--from", "a", "hello")
        queue.assert_not_called()
        shown.return_value = None
        self.command("bell", "--to", "b", "--held", "1")
        queue.assert_called_once()
        self.assertEqual(queue.call_args.args[:2], ("b", CODEX))

    def test_closed_chat_gets_mail_without_herdr(self):
        self.command("join", "b", "--pane", "w1:p2")
        self.bus["writers"] = lambda path: []
        self.bus["defer_bell"] = Mock(return_value=1)
        self.bus["ring_codex"] = queue = Mock(return_value="")
        self.bus["ask_herdr"] = Mock(return_value=Mock(returncode=1, stdout="", stderr="unavailable"))
        for flags in ((), ("--urgent",)):
            with self.subTest(flags=flags):
                self.command("send", "--to", "b", "--from", "a", *flags, "hello")
                queue.assert_called_once()
                self.assertEqual(queue.call_args.args[:2], ("b", CODEX))
                self.assertFalse((self.root / "b/bell_wanted").exists())
                queue.reset_mock()
                self.command("read", "--me", "b")
                (self.root / "b/last_bell").write_text("0")

    def test_closed_chat_requests_the_relay_when_the_queue_is_barred(self):
        self.command("join", "b", "--pane", "w1:p2")
        self.bus["writers"] = lambda path: []
        self.bus["ask_herdr"] = Mock(side_effect=FileNotFoundError)
        self.bus["ring_codex"] = queue = Mock(return_value=self.bus["BARRED"])
        self.bus["pinger_running"] = lambda: True
        self.bus["defer_bell"] = Mock(return_value=1)
        for flags in ((), ("--urgent",)):
            self.assertIn("the pinger rings", self.command("send", "--to", "b", "--from", "a", *flags, "hello"))
            queue.assert_called_once()
            queue.reset_mock()
        self.assertEqual((self.root / "b/bell_wanted").read_text(), "normal 0\nurgent 0\n")

    def hidden_chat(self):
        self.command("join", "b", "--pane", "w1:p2")
        self.use(patch.dict(os.environ, {"CODEX_THREAD_ID": CODEX.replace("2", "4")}))
        self.bus["writers"] = Mock(side_effect=PermissionError)
        self.bus["ask_herdr"] = Mock(side_effect=PermissionError)
        self.bus["defer_bell"] = Mock(return_value=1)
        self.bus["ring_codex"] = Mock(side_effect=AssertionError("unverified chat"))

    def test_hidden_chat_keeps_the_sandbox_advice(self):
        self.hidden_chat()
        for flags in ((), ("--urgent",)):
            said = self.command("send", "--to", "b", "--from", "a", *flags, "hello")
            self.assertIn("run this outside the sandbox", said)

    def test_hidden_chat_reaches_the_relay_after_a_read(self):
        self.hidden_chat()
        self.bus["pinger_running"] = lambda: True
        self.command("send", "--to", "b", "--from", "a", "--no-bell", "first")
        self.command("read", "--me", "b")
        now = self.bus["time"].time()
        self.bus["stamp_bell"]("b", 0, "queued")
        with patch("time.time", return_value=now + 10):
            self.assertIn("the pinger rings", self.command("send", "--to", "b", "--from", "a", "second"))
            self.assertIn("bell held", self.command("send", "--to", "b", "--from", "a", "--urgent", "third"))
        self.assertEqual((self.root / "b/bell_wanted").read_text(), "normal 0\n")

    def test_invisible_caller_cannot_confirm_closure(self):
        other = CODEX.replace("2", "4")
        sibling = self.log.with_name(f"rollout-{other}.jsonl")
        sibling.touch()
        self.bus["writers"] = lambda path: []
        for caller in (CODEX, other):
            with patch.dict(os.environ, {"CODEX_THREAD_ID": caller}):
                self.assertEqual(self.states()["b"], "?")
        self.bus["writers"] = lambda path: ["22"] if path == str(sibling) else []
        with patch.dict(os.environ, {"CODEX_THREAD_ID": other}):
            self.assertEqual(self.states()["b"], "gone")

    def test_a_busy_pane_cannot_borrow_the_joined_chats_old_turn(self):
        other = CODEX.replace("2", "4")
        row = {"name": "b", "pane_id": "w1:p1", "agent": "codex", "agent_status": "working",
               "agent_session": {"agent": "codex", "kind": "id", "value": other}}
        self.command("join", "b", "--pane", "w1:p1")
        def report(*args):
            return Mock(stdout=json.dumps({"result": {"agents": [row]}}))
        with patch.dict(self.bus, ask_herdr=report):
            pane = self.bus["herdr_agents"]()["w1:p1"]
            self.assertEqual(pane["agent_status"], "working")
            self.assertIsNone(pane["agent_session"])
            row["agent_session"]["value"] = CODEX
            self.assertIsNone(self.bus["herdr_agents"]()["w1:p1"]["agent_session"])

    def joined_pane(self):
        self.command("join", "lead", "--leads", "team")
        self.command("join", "b", "--pane", "w1:p1")
        self.command("task", "add", "--owner", "b", "--pri", "P1", "--from", "lead", "--no-bell", "work")
        row = {"name": "b", "pane_id": "w1:p1", "agent": "codex", "agent_status": "working", "state_change_seq": 1,
               "agent_session": {"agent": "codex", "kind": "id", "value": CODEX}}
        self.bus["ask_herdr"] = lambda *args: Mock(stdout=json.dumps({"result": {"agents": [row]}}))
        return row

    def check_owner(self, elapsed, owner):
        with patch("time.time", return_value=self.bus["seconds"]("2026-12-09T12:00:00Z") + elapsed):
            self.assertNotIn("FAILED", self.command("ping", "--to", "b"))
        self.assertEqual(self.bus["board_load"]()["tasks"]["T1"]["owner"], owner)
        self.assertEqual(bool(self.bus["unread"]("lead")), owner == "lead")

    def unregistered_pane(self):
        row = self.joined_pane()
        with self.bus["local_change"]("local.json") as local:
            del local["codex"]["b"]
        self.bus["writers"] = lambda path: []
        self.bus["ring_codex"] = lambda *args: self.fail("queued for a chat that never joined")
        return row

    def check_look(self, expected):
        with patch("shutil.which", return_value="zoe"), patch("subprocess.run", return_value=Mock(returncode=0)) as run:
            with self.assertRaises(SystemExit) as exit:
                self.command("look", "b")
        if expected:
            self.assertEqual(exit.exception.code, 0)
            run.assert_called_once_with(["zoe", "inspect", "--provider", "codex", expected])
        else:
            self.assertIn("join b --here", str(exit.exception))
            run.assert_not_called()

    def test_look_shows_a_pane_only_chat_when_herdr_names_one(self):
        row = self.unregistered_pane()
        self.check_look(CODEX)
        row["agent_session"]["value"] = "invalid"
        self.check_look(None)
        row["agent_session"] = None
        self.check_look(None)

    def test_look_follows_a_restart_only_after_verified_closure(self):
        self.restarted_pane("working")
        self.check_look(CODEX)
        with patch.dict(self.bus, writers=Mock(side_effect=OSError)):
            self.check_look(CODEX)
        self.bus["writers"] = lambda path: []
        self.check_look(CODEX.replace("2", "4"))

    def test_pane_only_hang_goes_to_the_lead(self):
        row = self.unregistered_pane()
        self.append("event_msg", {"type": "task_started"})
        self.check_owner(1700, "b")
        row["name"] = "someone-else"
        self.check_owner(1900, "b")
        row["name"] = "b"
        self.check_owner(2000, "lead")

    def test_pane_only_failure_goes_to_the_lead(self):
        row = self.unregistered_pane()
        row.update(agent_status="idle")
        self.append("event_msg", {"type": "task_complete", "error": "no"})
        row["agent_session"]["value"] = CODEX.replace("2", "4")
        self.check_owner(700, "b")
        row["agent_session"]["value"] = CODEX
        self.check_owner(710, "lead")

    def restarted_pane(self, status):
        row = self.joined_pane()
        row["agent_status"] = status
        sid = CODEX.replace("2", "4")
        row["agent_session"]["value"] = sid
        self.log = self.log.with_name(f"rollout-{sid}.jsonl")
        self.append("event_msg", {"type": "task_started"})

    def check_restarted_pane(self):
        self.check_owner(2000, "b")  # The registered chat is still open.
        with patch.dict(self.bus, writers=Mock(side_effect=OSError)):
            self.check_owner(2200, "b")
        self.bus["writers"] = lambda path: ["22"] if Path(path) == self.log else []
        self.check_owner(2300, "lead")

    def test_hang_in_a_new_pane_chat_after_the_joined_chat_closes(self):
        self.restarted_pane("working")
        self.check_restarted_pane()

    def test_failure_in_a_new_pane_chat_after_the_joined_chat_closes(self):
        self.restarted_pane("idle")
        self.append("event_msg", {"type": "task_complete", "error": "no"})
        self.check_restarted_pane()

    def test_a_hang_needs_an_open_turn_in_the_joined_chat(self):
        self.joined_pane()
        self.check_owner(2000, "b")
        self.commands({"7": {"status": "Running"}})
        self.check_owner(2100, "b")
        self.event("task_started", "live")
        self.check_owner(2200, "lead")

    def test_quiet_pane_hang_reaches_only_the_lead(self):
        self.joined_pane()["agent_session"]["value"] = CODEX.replace("2", "4")
        self.command("join", "b", "--quiet-pane", "w1:p1")
        self.assertFalse(self.bus["codex_session"]("b"))
        self.event("task_started", "live")
        self.check_owner(2200, "lead")

    def test_quiet_pane_failure_reaches_only_the_lead(self):
        self.failure(2)["agent_session"]["value"] = CODEX.replace("2", "4")
        self.command("join", "b", "--quiet-pane", "w1:p1")
        self.assertFalse(self.bus["codex_session"]("b"))
        self.check_owner(700, "lead")

    def test_late_summary_during_a_build_keeps_the_task(self):
        self.command("join", "lead", "--leads", "team")
        self.command("join", "a", "--pane", "w1:p1")
        self.command("task", "add", "--owner", "a", "--pri", "P1", "--from", "lead", "--no-bell", "build")
        row = {"name": "a", "agent": "claude", "agent_status": "working", "agent_session": {"value": CLAUDE}}
        self.bus["herdr_agents"] = lambda: {"w1:p1": row}
        self.bus["stands_still"] = lambda *args: False
        log = self.root / f".claude/projects/p/{CLAUDE}.jsonl"
        log.parent.mkdir(parents=True)
        call = {"type": "assistant", "timestamp": "2026-12-09T12:00:08Z",
                "message": {"content": [{"type": "tool_use", "name": "Bash", "id": "build"}]}}
        summary = {"type": "user", "timestamp": "2026-12-09T11:00:00Z", "isCompactSummary": True,
                   "message": {"content": "summary"}}
        log.write_text(json.dumps(call) + "\n" + json.dumps(summary) + "\n")
        with patch("time.time", return_value=self.bus["seconds"]("2026-12-09T13:00:00Z")):
            self.command("ping", "--to", "a")
        self.assertEqual(self.bus["board_load"]()["tasks"]["T1"]["owner"], "a")
        self.assertTrue(self.bus["command_runs"]("claude", CLAUDE))
        with log.open("a") as file:
            print(json.dumps({"type": "user", "message": {"content": "new turn"}}), file=file)
        self.assertFalse(self.bus["command_runs"]("claude", CLAUDE))

    def test_a_command_does_not_hold_up_an_ended_turn(self):
        for end in ("task_complete", "turn_aborted"):
            self.event("task_started", end)
            self.append("response_item", {"type": "function_call", "call_id": "x"})
            self.assertTrue(self.bus["command_runs"]("codex", CODEX))
            self.event(end, end)
            self.assertFalse(self.bus["command_runs"]("codex", CODEX))

    def failure(self, seq):
        row = self.joined_pane()
        self.event("task_started", "new")
        self.check_owner(6, "b")
        self.append("event_msg", {"type": "task_complete", "turn_id": "new", "error": "no"})
        row.update(agent_status="idle", state_change_seq=seq)
        self.check_owner(60, "b")
        return row

    def test_a_failure_before_another_turn_in_the_pane_expires(self):
        row = self.failure(2)
        row.update(agent_status="working", state_change_seq=3)
        self.check_owner(70, "b")
        row.update(agent_status="idle", state_change_seq=4)
        self.check_owner(130, "b")
        self.bus["writers"] = lambda path: []  # Codex has let go of the previous chat after /new.
        self.check_owner(700, "b")

    def test_a_failure_cannot_cross_a_missed_turn_in_the_pane(self):
        self.failure(4)
        self.bus["writers"] = lambda path: []
        self.check_owner(700, "b")

    def test_a_switch_just_before_the_report_leaves_time_to_release_the_log(self):
        row = self.failure(2)
        self.check_owner(580, "b")
        row["state_change_seq"] += 2  # Another chat worked and finished before the next look.
        self.check_owner(610, "b")
        self.bus["writers"] = lambda path: []
        self.check_owner(730, "b")

    def test_a_quick_failure_between_two_idle_checks_is_reported(self):
        row = self.joined_pane()
        row["agent_status"] = "idle"
        self.check_owner(1, "b")
        self.event("task_started", "quick")
        self.append("event_msg", {"type": "task_complete", "turn_id": "quick", "error": "no"})
        row["state_change_seq"] += 2
        self.check_owner(60, "b")
        self.check_owner(610, "lead")

    def test_short_failed_turns_between_checks_are_reported_after_quiet(self):
        row = self.joined_pane()
        row["agent_status"] = "idle"
        self.check_owner(1, "b")
        for t in range(5, 1000, 90):
            turn = str(t)
            stamp = self.bus["utc"](self.bus["seconds"]("2026-12-09T12:00:00Z") + t)
            self.event("task_started", turn, stamp)
            self.append("event_msg", {"type": "task_complete", "turn_id": turn, "error": "no"}, stamp)
            row["state_change_seq"] += 2
            self.check_owner(t + 40, "b")
        self.check_owner(1154, "b")  # 119 seconds since the last change was observed.
        self.check_owner(1155, "lead")

    def test_an_unreadable_writer_list_is_no_proof_of_a_failure_in_this_pane(self):
        self.failure(2)
        with patch.dict(self.bus, writers=Mock(side_effect=OSError)):
            self.check_owner(700, "b")
        self.check_owner(760, "lead")

    def test_a_failure_in_the_observed_turn_is_reported(self):
        self.failure(2)
        self.check_owner(700, "lead")

    def pane_only(self):
        pane = "w1:p1"
        row = {"name": "c", "agent": "codex", "agent_session": {"value": CODEX.replace("2", "4")}}
        self.bus["herdr_agents"] = lambda: {pane: row}
        self.command("join", "c", "--pane", pane)
        self.bus["box_problem"] = Mock(return_value="")
        self.defer = self.bus["defer_bell"]
        self.bus["defer_bell"] = Mock(return_value=1)
        self.bus["ring_codex"] = Mock(return_value="")
        prompts = Mock(return_value=Mock(returncode=0))
        self.use(patch("subprocess.run", prompts))
        self.now = self.bus["seconds"]("2026-12-09T12:00:00Z")
        self.use(patch("time.time", lambda: self.now))
        return prompts

    def test_read_releases_the_next_pane_only_bell(self):
        prompts = self.pane_only()
        send = ("send", "--to", "c", "--from", "a")
        self.command(*send, "first")
        self.assertEqual(prompts.call_count, 1)
        self.now += 1
        self.command(*send, "together")
        self.assertEqual(prompts.call_count, 1)
        self.assertIn("together", self.command("read", "--me", "c"))
        self.now += 60
        self.assertIn("bell rung", self.command(*send, "second"))
        self.assertEqual(prompts.call_count, 2)
        self.assertIn("1 unread for c", prompts.call_args.args[0][-1])
        self.bus["ring_codex"].assert_not_called()

    def test_pane_read_keeps_the_draft_check_and_urgent_interval(self):
        prompts = self.pane_only()
        send = ("send", "--to", "c", "--from", "a")
        self.command(*send, "first")
        self.command("read", "--me", "c")
        self.now += 10
        self.command(*send, "--urgent", "urgent")
        self.assertEqual(prompts.call_count, 1)
        self.now += 55
        self.bus["box_problem"].return_value = "text in its input box"
        self.assertIn("text in its input box", self.command(*send, "second"))
        self.assertEqual(prompts.call_count, 1)

    def after_draft(self, length, problem="text in its input box", after_read=False):
        prompts = self.pane_only()
        self.bus["defer_bell"] = self.defer
        if after_read:
            self.command("send", "--to", "c", "--from", "a", "read this")
            self.command("read", "--me", "c")
            prompts.reset_mock()
            self.bus["box_problem"].reset_mock()
        clear = self.now + length
        self.bus["box_problem"].side_effect = lambda *_: problem if self.now < clear else ""
        def sleep(seconds):
            self.now += seconds
            self.assertLessEqual(self.now, clear + 10, "a cleared box waited for the whole bell interval")
        with patch("time.sleep", sleep), patch("time.monotonic", lambda: self.now), patch("subprocess.Popen") as child:
            self.command("send", "--to", "c", "--from", "a", "first")
            for i in range(3):
                if prompts.called:
                    break
                self.assertGreater(child.call_count, i, "the sleeper stopped while there was still a draft")
                self.command(*child.call_args_list[i].args[0][2:])
        self.assertGreaterEqual(self.now, clear)
        self.assertEqual(prompts.call_count, 1)
        self.assertLessEqual(child.call_count, 2)
        self.assertLessEqual(self.bus["box_problem"].call_count, length // 10 + 4)

    def test_short_draft_releases_a_pane_only_bell(self):
        self.after_draft(10)

    def test_long_draft_releases_a_pane_only_bell(self):
        self.after_draft(900, after_read=True)

    def test_old_sleeper_sees_a_new_draft_after_a_read(self):
        prompts = self.pane_only()
        self.bus["defer_bell"] = self.defer
        send = ("send", "--to", "c", "--from", "a")
        start = self.now
        def box(*_):
            elapsed = self.now - start
            return "text in its input box" if elapsed < 4 or 60 <= elapsed < 70 else ""
        self.bus["box_problem"].side_effect = box
        def sleep(seconds):
            before = self.now
            self.now += seconds
            self.assertLessEqual(self.now, start + 80, "the old sleeper kept its original reason for waiting")
            if before < start + 40 <= self.now:
                self.command("read", "--me", "c")
            if before < start + 60 <= self.now:
                self.command(*send, "three")
        with patch("time.sleep", sleep), patch("time.monotonic", lambda: self.now), patch("subprocess.Popen") as child:
            self.command(*send, "one")
            self.now = start + 5
            self.command(*send, "two")
            self.assertEqual(prompts.call_count, 1)
            for i in range(3):
                if prompts.call_count == 2:
                    break
                self.assertGreater(child.call_count, i)
                self.command(*child.call_args_list[i].args[0][2:])
        self.assertGreaterEqual(self.now, start + 70)
        self.assertEqual(prompts.call_count, 2)
        self.assertIn("1 unread for c", prompts.call_args.args[0][-1])

    def test_multiline_draft_waits_for_a_readable_empty_box(self):
        self.after_draft(20, "cannot read its input box")

    def test_dialog_waits_for_a_readable_empty_box(self):
        self.after_draft(20, "a dialog is open")

    def test_unreachable_herdr_stays_with_the_relay(self):
        prompts = self.pane_only()
        self.bus["box_problem"].return_value = self.bus["NO_HERDR"]
        self.bus["pinger_running"] = lambda: False
        said = self.command("send", "--to", "c", "--from", "a", "first")
        self.assertIn("tries again in 600 s", said)
        self.assertEqual((self.root / "c/bell_wanted").read_text(), "normal 0\n")
        prompts.assert_not_called()

    def test_deferred_bell_sees_a_read_that_missed_the_second_send(self):
        prompts = self.pane_only()
        self.bus["defer_bell"] = self.defer
        send = ("send", "--to", "c", "--from", "a")
        self.command(*send, "first")
        start = self.now
        def sleep(seconds):
            self.now += seconds
            self.assertLessEqual(self.now, start + 5)
            self.bus["set_cursor"]("c", 1)
        with patch("time.sleep", sleep), patch("time.monotonic", lambda: self.now), patch("subprocess.Popen") as child:
            self.command(*send, "second")
            self.assertEqual(prompts.call_count, 1)
            self.command(*child.call_args.args[0][2:])
        self.assertEqual(prompts.call_count, 2)
        self.assertIn("1 unread for c", prompts.call_args.args[0][-1])

    def test_a_pane_cannot_identify_an_unregistered_codex_chat(self):
        sid = CODEX.replace("2", "4")
        row = {"name": "c", "agent": "codex", "agent_session": {"value": sid}}
        self.bus["herdr_agents"] = lambda: {"w1:p1": row}
        self.command("join", "c", "--pane", "w1:p1")
        with patch.dict(os.environ, {"CODEX_THREAD_ID": sid, "HERDR_PANE_ID": "w1:p1"}):
            with self.assertRaises(SystemExit):
                self.bus["name_here"]()
        calls = []
        self.bus["ring_codex"] = lambda *args: self.fail("queued for a chat that never joined")
        self.bus["ring_pane"] = lambda name, pane, text: (calls.append(pane) or "", "bell rung")
        self.command("send", "--to", "c", "--from", "a", "hello")
        self.assertEqual(calls, ["w1:p1"])

    def test_command_cannot_cross_a_process_boundary(self):
        self.commands({"7": {"status": "Running"}})
        self.processes[22] = (1, "/app/codex", "Wed Dec 9 12:05:00 2026")
        self.assertEqual(self.states()["b"], "idle")

    def test_interrupted_turn_cannot_cross_a_process_boundary(self):
        self.event("task_started", "cut", "2026-12-09T12:04:58Z")
        self.call("2026-12-09T12:04:59Z")
        self.assertEqual(self.states()["b"], "working")
        self.processes[22] = (1, "/app/codex", "Wed Dec 9 12:05:00 2026")
        self.assertEqual(self.states()["b"], "idle")
        self.append("event_msg", {"type": "thread_settings_applied", "thread_id": CODEX}, "2026-12-09T12:05:00Z")
        self.assertEqual(self.states()["b"], "idle")
        self.event("task_started", "new", "2026-12-09T12:05:00Z")
        self.assertEqual(self.states()["b"], "working")
        self.event("task_complete", "new", "2026-12-09T12:05:02Z")
        self.assertEqual(self.states()["b"], "idle")

    def test_fork_discards_parent_turns_and_commands(self):
        self.log.write_text("")
        self.append("session_meta", {"id": CODEX, "forked_from_id": CLAUDE})
        self.append("session_meta", {"id": CLAUDE})
        self.append("event_msg", {"type": "thread_settings_applied", "thread_id": CLAUDE})
        self.event("task_started", "parent")
        self.commands({"7": {"status": "Running"}})
        self.event("task_complete", "parent")
        self.assertEqual(self.states()["b"], "?")
        self.append("event_msg", {"type": "thread_settings_applied", "thread_id": CODEX})
        self.assertEqual(self.states()["b"], "?")
        self.event("task_started", "own")
        self.event("task_complete", "own")
        self.assertEqual(self.states()["b"], "idle")
        self.commands({"8": {"status": "Running"}})
        self.append("event_msg", {"type": "thread_settings_applied", "thread_id": CODEX})
        self.assertEqual(self.states()["b"], "working")
        self.ended("8")
        self.assertEqual(self.states()["b"], "idle")

    def test_ambiguous_command_is_not_idle(self):
        self.event("task_started", "cancel")
        self.call("2026-12-09T12:00:06Z", "function_call_output")
        self.event("turn_aborted", "cancel")
        self.assertEqual(self.states()["b"], "?")
        self.ended("7")
        self.assertEqual(self.states()["b"], "idle")

    def test_older_log_cannot_establish_a_command_finished(self):
        self.log.write_text("")
        self.append("session_meta", {"cli_version": "0.173.0"})
        self.event("task_started")
        self.call("2026-12-09T12:00:06Z")
        self.event("task_complete")
        self.assertEqual(self.states()["b"], "?")
        self.commands({"7": {"status": "Exited"}})
        self.assertEqual(self.states()["b"], "idle")

    def test_session_identity_and_turn_evidence(self):
        self.claude(waitingFor="permission")
        self.assertEqual(self.states()["a"], "blocked")
        for change in (dict(pid=99), dict(procStart="another process"), dict(procStart=None),
                       dict(statusUpdatedAt=None), dict(status="unexpected")):
            self.claude(**change)
            self.assertEqual(self.states()["a"], "?")
        self.bus["writers"] = lambda path: ["22", "23"]
        self.assertEqual(self.states()["b"], "?")
        self.bus["writers"] = lambda path: ["22"]
        self.event("task_started", "current")
        self.event("task_complete", "older")
        self.assertEqual(self.states()["b"], "?")
        self.event("task_started", None)
        self.event("task_complete", None)
        self.assertEqual(self.states()["b"], "?")

    def test_legacy_linux_join_still_follows_the_same_process(self):
        stamp = "Wed Dec 9 12:00:00 2026"
        self.processes[11] = (1, "claude", stamp)
        with self.bus["local_change"]("local.json") as local:
            local["process"]["a"] = [CLAUDE, 11, stamp]
        self.claude(procStart="12345")
        original = Path.read_text
        def read(path, *args, **kwargs):
            if str(path) == "/proc/11/stat":
                return "11 (claude) S " + "0 " * 18 + "12345"
            return original(path, *args, **kwargs)
        with patch.object(sys, "platform", "linux"), patch.object(Path, "read_text", read):
            self.assertEqual(self.states()["a"], "idle")
            self.claude(procStart="12345", sessionId=CLAUDE.replace("1", "3"), status="busy")
            self.assertEqual(self.states()["a"], "working")
            self.assertEqual(self.bus["session_of"]("a")[0]["sessionId"], CLAUDE.replace("1", "3"))
            self.claude(procStart="12346")
            self.assertIsNone(self.bus["session_of"]("a")[0])
            self.assertEqual(self.states()["a"], "?")
            self.claude(procStart="12345")
            self.processes[11] = (1, "claude", "Wed Dec 9 12:00:01 2026")
            self.assertIsNone(self.bus["session_of"]("a")[0])
            self.assertEqual(self.states()["a"], "gone")

    def test_process_start_uses_utc_and_normalizes_spaces(self):
        start = "Wed Dec  9 12:00:00 2026"
        self.claude(procStart=start)
        self.processes[11] = (1, "/path with spaces/claude", " ".join(start.split()))
        with patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": CLAUDE}):
            self.command("join", "a", "--here")
        self.assertEqual(self.states()["a"], "idle")
        self.assertIsNotNone(self.snapshot)
        with patch("subprocess.run") as ps:
            ps.return_value.stdout = f" 11 1 {start} /path with spaces/claude\n"
            self.assertEqual(self.snapshot(), {11: self.processes[11]})
            env = ps.call_args.kwargs["env"]
            self.assertEqual((env["TZ"], env["LC_ALL"]), ("UTC", "C"))
        self.claude(procStart=start.replace("12:", "13:"))
        self.assertEqual(self.states()["a"], "?")
        with patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": CLAUDE}):
            self.command("join", "a", "--here")
        self.assertNotIn("a", self.bus["read_local"]("local.json")["process"])

    def test_quiet_and_conflicting_names_do_not_expose_activity(self):
        self.assertEqual(self.states()["a"], "idle")
        with patch.dict(self.bus, herdr_agents=lambda: {"w1:p2": {"name": "other", "agent_session": {"value": CLAUDE}}}):
            self.assertNotEqual(self.states()["a"], "idle")
        self.command("join", "a", "--quiet-pane", "w1:p2")
        self.assertNotEqual(self.states()["a"], "idle")

    def test_claude_helpers_are_not_builds(self):
        self.processes[17] = (11, "/tools/server", "start")
        self.processes[18] = (17, "worker", "start")
        self.assertEqual(self.states()["a"], "idle")
        self.background_wait()
        self.assertEqual(self.states()["a"], "idle")
        self.processes[19] = (11, "sh", "start")
        self.assertEqual(self.states()["a"], "working")

    def test_completed_codex_turn_ignores_helpers_and_overlapping_commands(self):
        for program in ("/app/codex-helper", "/tools/server", "/bin/sleep"):
            self.processes[23] = (22, program, "Wed Dec 9 12:00:06 2026")
            self.assertEqual(self.states()["b"], "idle")

    def test_latest_codex_turn_decides_after_resume(self):
        self.processes[22] = (1, "/app/codex", "Wed Dec 9 12:05:00 2026")
        self.event("task_started", "resumed", "2026-12-09T12:05:03Z")
        self.call("2026-12-09T12:05:04Z", "custom_tool_call")
        self.assertEqual(self.states()["b"], "working")
        self.event("task_complete", "resumed", "2026-12-09T12:05:07Z")
        self.processes[24] = (22, "/bin/sleep", "Wed Dec 9 12:05:04 2026")
        self.assertEqual(self.states()["b"], "idle")

    def test_linux_start_ticks_after_a_name_with_parentheses(self):
        self.assertIn("same_process", self.bus)
        stat = "11 (a (name)) S " + "0 " * 18 + "127 123"
        with patch.object(sys, "platform", "linux"), patch.object(Path, "read_text", return_value=stat):
            self.assertTrue(self.bus["same_process"](11, "unused", "127"))
            self.assertFalse(self.bus["same_process"](11, "unused", "123"))

    def test_verified_exit_and_rejoin(self):
        self.record.unlink()
        self.bus["writers"] = lambda path: []
        self.assertEqual(self.states(), {"a": "?", "b": "gone"})
        del self.processes[11], self.processes[22]
        self.assertEqual(self.states(), {"a": "?", "b": "gone"})
        self.dead.update((11, 22))
        self.assertEqual(self.states(), {"a": "gone", "b": "gone"})
        self.assertEqual(self.command("who").count("state=gone"), 2)
        self.command("join", "b", "--codex", CODEX)
        self.assertEqual(self.states()["b"], "gone")
        self.processes[25] = (1, "/app/codex", "Wed Dec 9 12:00:00 2026")
        self.bus["writers"] = lambda path: ["25"]
        self.assertEqual(self.states()["b"], "idle")

    def test_pid_reassigned_after_exit(self):
        self.record.unlink()
        self.processes[11] = (1, "other", "later")
        self.assertEqual(self.states()["a"], "gone")

    def test_no_exit_without_an_observation(self):
        with patch.dict(self.bus, writers=Mock(side_effect=PermissionError)):
            self.assertEqual(self.states()["b"], "?")
        self.log.unlink()
        self.assertEqual(self.states()["b"], "?")

    def test_a_reader_proves_the_writer_check_answered(self):
        mine = f"p{os.getpid()}\nar\n"
        with patch.dict(self.bus, writers=self.observe_writers), patch("os.path.isdir", return_value=False), patch("subprocess.run") as listing:
            for reply, expected in (("", "?"), ("p91\nar\n", "?"), (mine + "p22\na?\n", "?"), (mine, "gone"), (mine + "p22\nau\n", "idle")):
                listing.return_value.stdout = reply
                self.assertEqual(self.bus["session_activity"]("b", {}, lambda: self.processes)["agent_status"], expected)

    def test_reassigned_pane_does_not_supply_another_agents_activity(self):
        self.command("join", "a", "--pane", "w1:p1")
        pane = {"name": "b", "agent_status": "working"}
        swarm = [{"name": "b", "pane": "w1:p1", "pct": 35, "ours": 2, "tool": "other build"}]
        with patch.dict(self.bus, herdr_agents=lambda: {"w1:p1": pane}, swarm_rows=lambda: swarm):
            def check(state):
                row = next(line for line in self.command("who").splitlines() if line.startswith("a "))
                self.assertIn("state=" + state, row)
                self.assertEqual(self.states()["a"], state)
            check("idle")
            self.claude(status="busy")
            check("working")
            agent = next(r for r in json.loads(self.command("now", "--json"))["agents"] if r["name"] == "a")
            self.assertEqual((agent["doing"], agent["context_pct"], agent["usd"]), ("", None, None))
            self.record.unlink()
            check("?")
            del pane["name"]
            check("working")
            pane["name"] = "a"
            check("working")

    def test_now_does_not_use_a_reassigned_pane_without_a_registration(self):
        self.command("join", "c", "--pane", "w1:p2")
        pane = {"name": "b", "agent_status": "working"}
        with patch.dict(self.bus, herdr_agents=lambda: {"w1:p2": pane}):
            self.assertEqual(self.states()["c"], "?")
            del pane["name"]
            self.assertEqual(self.states()["c"], "working")
