"""A throwaway bus with fake herdr, zoe and swarm commands. No test can reach a real bus: HOME and AGENT_BUS_ROOT are temporary."""
import ast
import functools
import importlib.machinery
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from functools import partialmethod
from pathlib import Path

import stand_in
from world import World

REPO = Path(__file__).resolve().parent.parent
TOOL = Path(os.environ.get("AGENT_BUS_TOOL", REPO / "agent-bus")).resolve()
RULE = "─" * 40
HERE_SCREENS = Path(__file__).resolve().parent / "screens"
WAIT_S = 60  # on the world's clock

FAKE = f"""#!{sys.executable}
import sys, time
sys.path.insert(0, {str(Path(__file__).resolve().parent)!r})
import stand_in
try:
    code, out, err = stand_in.answer(sys.argv)
except stand_in.Hangs as e:
    time.sleep(e.args[0])
    raise SystemExit
sys.stdout.write(out)
sys.stderr.write(err)
raise SystemExit(code)
"""


def box(text=""):
    return f"some output\n{RULE}\n❯ {text}\n{RULE}\n  status line\n"


def agent(name, pane, state="idle", **kw):
    return {"name": name, "pane_id": pane, "agent": "claude", "agent_status": state, "focused": False, "workspace_id": "w1",
            "state_change_seq": 5, "agent_session": {"agent": "claude", "kind": "id", "value": f"sid-{name}"}, **kw}


def plant_mail(root, name, senders, text="hi"):
    (root / name).mkdir(exist_ok=True)
    rows = [{"ts": "2026-01-01T00:00:00Z", "from": s, "to": name, "topic": "t", "urgent": False, "text": text} for s in senders]
    (root / name / "inbox.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


@functools.cache
def statements(path):
    return [s for s in ast.walk(ast.parse(Path(path).read_text())) if isinstance(s, (ast.Expr, ast.Return))]


def thrown_away(frame):
    """Whether the result of this command goes nowhere: the test ran it for its own sake, perhaps through functions that hand it on."""
    came_from = {"run_bus"}
    while frame:
        here = [s for s in statements(frame.f_code.co_filename) if s.lineno <= frame.f_lineno <= s.end_lineno]
        name = frame.f_code.co_name
        if name in ("run", "by") or any(isinstance(s, ast.Return) for s in here):  # these two return it one line later
            came_from, frame = {name}, frame.f_back
            continue
        calls = [call for s in here for call in ([s.value.body, s.value.orelse] if isinstance(s.value, ast.IfExp) else [s.value])]
        return any(isinstance(call, ast.Call) and getattr(call.func, "attr", "") in {"run_bus", "run", "by", *came_from} for call in calls)
    return False


def cases(cls, name, check, examples):
    """Give each independent example a unittest ID, a process and a fresh bus."""
    for label, args in examples.items():
        method = f"test_{name}_{label}"
        if hasattr(cls, method):
            raise ValueError(f"Duplicate test {method}")
        setattr(cls, method, partialmethod(check, *args))


PYTHON = socket.socket, importlib.machinery.SourceFileLoader


class Bus(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="agent-bus-test-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.root = self.dir / "bus"
        self.root.mkdir()
        self.tool = self.dir / "agent-bus"
        shutil.copy(TOOL, self.tool)
        self.world = World({name: self.stand_in for name in ("herdr", "zoe", "codex", str(self.dir / "bin/swarm"))})
        self.world.broken = self.broken = getattr(self, "broken", [])  # of every world of this test: some begin several
        self.addCleanup(self.world.close)
        bins = self.dir / "bin"
        bins.mkdir()
        (self.dir / "home").mkdir()
        for p in (bins / "herdr", bins / "zoe", bins / "swarm", bins / "codex"):
            p.write_text(FAKE)
            p.chmod(0o755)
        self.env = {"PATH": f"{bins}:/usr/bin:/bin", "HOME": str(self.dir / "home"), "FAKE_DIR": str(self.dir),
                    "AGENT_BUS_ROOT": str(self.root), "AGENT_BUS_SWARM": f"{bins}/swarm --json", "LANG": "en_US.UTF-8"}
        self.state = {"agents": [agent("a", "w1:p1"), agent("b", "w1:p2")], "screen": box(), "screens": {}, "swarm": []}
        self.cfg = {"agents": {"a": {"pane": "w1:p1", "bell_s": 600, "urgent_s": 60}, "b": {"pane": "w1:p2", "bell_s": 600, "urgent_s": 60},
                               "boss": {"pane": None}}, "groups": {"g": ["a", "b"]}}
        self.save()

    def tearDown(self):
        self.assertEqual(self.broken, [], "commands that ended in an error nobody wrote")
        self.assertEqual((socket.socket, importlib.machinery.SourceFileLoader), PYTHON, "a test leaves the Python it shares with others as it was")

    def save(self):
        (self.dir / "state.json").write_text(json.dumps(self.state))
        (self.root / "config.json").write_text(json.dumps(self.cfg))

    def stand_in(self, args, path, timeout):
        if path is None:
            raise FileNotFoundError(2, "No such file or directory", args[0])
        if Path(path).read_text() != FAKE:
            return None  # the test has put a program of its own there
        def takes(seconds):
            self.world.sleep(min(seconds, timeout or seconds))
            if timeout and timeout < seconds:
                raise subprocess.TimeoutExpired(args, timeout) from None

        takes(self.state.get("takes", {}).get(" ".join(args[1:3]), 0))
        try:
            return stand_in.answer(args)
        except stand_in.Hangs as e:
            takes(e.args[0])
            return 0, "", ""

    @property
    def now(self):
        return self.world.now

    def set_clock(self, now):
        self.world.advance(now)

    def advance_to_bell(self, due):
        self.assertGreater(due, self.now)
        self.world.advance(due + 0.01)

    @staticmethod
    def bell_due(path):
        try:
            return float(path.read_text() or 0)
        except FileNotFoundError:
            return 0

    def sleepers(self):
        """The command lines of the deferred bells that still wait."""
        return [" ".join(map(str, p.args)) for p in self.deferred()]

    def deferred(self):
        return [p for p in self.world.processes if p.returncode is None and "bell" in p.args]

    def stop_deferred(self):
        for p in self.deferred():
            p.terminate()

    def begin(self, *args, env=None, **kw):
        """The command as a process that goes on beside the test."""
        return self.world.popen([sys.executable, self.tool, *args], env={**self.env, **(env or {})}, **kw)

    @contextmanager
    def watch(self, to="g", every=30):
        self.ping_log = self.dir / "ping.log"
        with self.ping_log.open("w") as log:
            p = self.begin("ping", "--to", to, "--watch", str(every), stdout=log, stderr=subprocess.STDOUT)
            try:
                yield p
            finally:
                p.terminate()

    def run_bus(self, *args, stdin=None, env=None, timeout=WAIT_S, cwd=None, may_fail=False):
        """A command that fails where the test throws its result away fails the test, unless it says that this may be."""
        r = self.world.run([sys.executable, self.tool, *args], input=stdin, env={**self.env, **(env or {})}, timeout=timeout, cwd=cwd)
        self.assertFalse(r.returncode and not may_fail and thrown_away(sys._getframe(1)), f"exit {r.returncode}, and the test does not look: {args} {r.stderr}")
        return r

    def ok(self, *args, **kw):
        r = self.run_bus(*args, **kw)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        return r.stdout

    def calls(self, *prefix):
        p = self.dir / "calls.jsonl"
        rows = [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []
        return [r for r in rows if r[:len(prefix)] == list(prefix)]

    def bells(self):
        return self.calls("herdr", "agent", "prompt")

    def queued(self):
        return self.calls("codex", "queue")

    def inbox(self, name):
        p = self.root / name / "inbox.jsonl"
        return [json.loads(x) for x in p.read_text().splitlines() if x[:1] not in ("", "#")] if p.exists() else []

    def wait_for(self, what, seconds=WAIT_S):
        return self.world.until(what, seconds)

    def files(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in sorted(self.root.rglob("*")) if p.is_file()}

    def assertIn(self, member, container, msg=None):
        self.find_task(super().assertIn, self.assertRegex, member, container, msg)

    def assertNotIn(self, member, container, msg=None):
        self.find_task(super().assertNotIn, self.assertNotRegex, member, container, msg)

    @staticmethod
    def find_task(plain, as_word, member, container, msg):
        """A task's number alone counts only as a word: a time such as 2026-01-05T20:06:26Z has a T2 in it, but only in the evening."""
        if isinstance(container, str) and isinstance(member, str) and re.fullmatch(r"T\d+", member):
            as_word(container, rf"\b{member}\b", msg)
        else:
            plain(member, container, msg)
