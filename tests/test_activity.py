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

    def event(self, kind, turn="first", stamp="2026-12-09T12:00:05Z"):
        with self.log.open("a") as file:
            print(json.dumps({"type": "event_msg", "timestamp": stamp, "payload": {"type": kind, "turn_id": turn}}), file=file)

    def call(self, stamp, kind="function_call"):
        with self.log.open("a") as file:
            print(json.dumps({"type": "response_item", "timestamp": stamp, "payload": {"type": kind}}), file=file)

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

    def test_a_finished_turn_may_leave_work(self):
        self.processes[23] = (22, "/bin/sleep", "Wed Dec 9 12:00:06 2026")
        self.assertEqual(self.states()["b"], "working")
        del self.processes[23]
        self.assertEqual(self.states()["b"], "idle")
        self.event("task_started", "interrupted")
        self.event("turn_aborted", "interrupted")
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

    def test_codex_helper_during_turn_is_not_a_command(self):
        self.processes[23] = (22, "/app/codex-helper", "Wed Dec 9 12:00:07 2026")
        self.assertEqual(self.states()["b"], "idle")
        for other in ("/bin/codex-helper", "/app/codex", "/app/sleep"):
            self.processes[24] = (22, other, "Wed Dec 9 12:00:08 2026")
            self.assertEqual(self.states()["b"], "working")

    def test_server_in_the_second_of_the_first_turn_and_work_in_that_turn(self):
        self.processes[23] = (22, "/tools/server", "Wed Dec 9 12:00:05 2026")
        self.assertEqual(self.states()["b"], "idle")
        self.processes[24] = (22, "/bin/sleep", "Wed Dec 9 12:00:06 2026")
        self.assertEqual(self.states()["b"], "working")

    def test_a_turn_without_a_call_does_not_start_work(self):
        self.log.write_text("")
        self.event("task_started")
        self.call("2026-12-09T12:00:05Z", "function_call_output")
        self.event("task_complete")
        self.processes[23] = (22, "/tools/server", "Wed Dec 9 12:00:05 2026")
        self.assertEqual(self.states()["b"], "idle")

    def test_codex_resume_and_a_command_from_the_previous_turn(self):
        self.processes[22] = (1, "/app/codex", "Wed Dec 9 12:05:00 2026")
        self.processes[23] = (22, "/tools/server", "Wed Dec 9 12:05:01 2026")
        for turn, stamp in (("after resume", "2026-12-09T12:05:03Z"), ("next", "2026-12-09T12:06:00Z")):
            self.event("task_started", turn, stamp)
            if turn == "after resume":
                self.call("2026-12-09T12:05:04Z", "custom_tool_call")
            self.event("task_complete", turn, "2026-12-09T12:05:07Z" if turn == "after resume" else stamp)
        self.assertEqual(self.states()["b"], "idle")
        self.processes[24] = (22, "/bin/sleep", "Wed Dec 9 12:05:04 2026")
        self.assertEqual(self.states()["b"], "working")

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
