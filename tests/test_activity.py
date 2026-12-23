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
from unittest.mock import patch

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
        for owners in ([], ["22", "23"]):
            self.bus["writers"] = lambda path: owners
            self.assertEqual(self.states()["b"], "?")
        self.bus["writers"] = lambda path: ["22"]
        self.event("task_started", "current")
        self.event("task_complete", "older")
        self.assertEqual(self.states()["b"], "?")
        self.event("task_started", None)
        self.event("task_complete", None)
        self.assertEqual(self.states()["b"], "?")

    def test_process_start_uses_utc_and_normalizes_spaces(self):
        start = "Wed Dec  9 12:00:00 2026"
        self.claude(procStart=start)
        self.processes[11] = (1, "/path with spaces/claude", " ".join(start.split()))
        self.assertEqual(self.states()["a"], "idle")
        with patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": CLAUDE}):
            self.command("join", "a", "--here")
        self.assertIsNotNone(self.snapshot)
        with patch("subprocess.run") as ps:
            ps.return_value.stdout = f" 11 1 {start} /path with spaces/claude\n"
            self.assertEqual(self.snapshot(), {11: self.processes[11]})
            env = ps.call_args.kwargs["env"]
            self.assertEqual((env["TZ"], env["LC_ALL"]), ("UTC", "C"))
        self.claude(procStart=start.replace("12:", "13:"))
        self.assertEqual(self.states()["a"], "?")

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
        self.assertEqual(self.states(), {"a": "?", "b": "?"})
        del self.processes[11], self.processes[22]
        self.assertEqual(self.states(), {"a": "?", "b": "?"})
        self.dead.update((11, 22))
        self.assertEqual(self.states(), {"a": "gone", "b": "gone"})
        self.assertEqual(self.command("who").count("state=gone"), 2)
        self.command("join", "b", "--codex", CODEX)
        self.assertEqual(self.states()["b"], "?")
        self.processes[25] = (1, "/app/codex", "Wed Dec 9 12:00:00 2026")
        self.bus["writers"] = lambda path: ["25"]
        self.assertEqual(self.states()["b"], "idle")

    def test_pid_reassigned_after_exit(self):
        self.record.unlink()
        self.processes[11] = (1, "other", "later")
        self.assertEqual(self.states()["a"], "gone")

    def test_no_exit_without_an_observation(self):
        with patch.dict(self.bus, process_tree=lambda: {}):
            self.command("join", "b", "--codex", CODEX)
        self.dead.add(22)
        del self.processes[22]
        self.bus["writers"] = lambda path: []
        self.assertEqual(self.states()["b"], "?")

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
