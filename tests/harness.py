"""A throwaway bus with fake herdr, zoe and swarm commands. No test can reach a real bus: HOME and AGENT_BUS_ROOT are temporary."""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from functools import partialmethod
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOOL = Path(os.environ.get("AGENT_BUS_TOOL", REPO / "agent-bus")).resolve()
RULE = "─" * 40
HERE_SCREENS = Path(__file__).resolve().parent / "screens"
WAIT_S = 60  # A ceiling on waiting for a process, independent of the tool's clock.

FAKE = r'''#!%s
import json, os, sys
here = os.environ["FAKE_DIR"]
me = os.path.basename(sys.argv[0])
args = sys.argv[1:]
with open(os.path.join(here, "calls.jsonl"), "a") as f:
    f.write(json.dumps([me] + args) + "\n")
state = json.load(open(os.path.join(here, "state.json")))
if me == "herdr":
    if state.get("herdr_exit"):
        sys.exit(state["herdr_exit"])
    if args[:2] == ["agent", "list"]:
        print(json.dumps({"result": {"agents": state["agents"]}}))
    elif args[:2] == ["pane", "get"]:
        if state.get("read_exit"):
            sys.exit(state["read_exit"])
        found = next((a for a in state["agents"] if a["pane_id"] == args[2] or args[2] == "--current"), None)
        if not found:
            print(json.dumps({"error": {"code": "pane_not_found"}}))
            sys.exit(1)
        # as the real one: no name and no state_change_seq here, only in `agent list`
        print(json.dumps({"result": {"pane": {k: v for k, v in found.items() if k not in ("name", "state_change_seq")}}}))
    elif args[:2] in (["pane", "read"], ["agent", "read"]):
        if state.get("read_exit"):
            sys.exit(state["read_exit"])
        if state.get("read_hangs"):
            import time
            time.sleep(state["read_hangs"])
        sys.stdout.write(state["screens"].get(args[2], state["screen"]))
    elif args[:2] == ["pane", "send-keys"] and args[3:] == ["esc"] and state.get("esc", "closes") != "closes":
        sys.exit(state["esc"])
    elif args[:2] == ["pane", "send-keys"]:  # Esc closes the dialog
        next(a for a in state["agents"] if a["pane_id"] == args[2])["agent_status"] = "idle"
        state.update(state.get("after_esc", {}))
        for row in state.get("chat_rows", []):  # what Claude Code notes then
            with open(state["chat"], "a") as chat:
                chat.write((row if isinstance(row, str) else json.dumps(row)) + "\n")
        json.dump(state, open(os.path.join(here, "state.json"), "w"))
    elif args[:2] == ["agent", "prompt"]:
        sys.exit(state.get("prompt_exit", 0))
    elif args[:2] == ["tab", "create"]:
        print(json.dumps({"result": {"root_pane": {"pane_id": "w9:p9"}}}))
elif me == "codex":  # as Codex 0.179.0: a queued line stays in its database until the session's turn ends
    if state.get("codex_exit"):
        sys.exit(state.get("codex_says", "Error") if state["codex_exit"] == 1 else state["codex_exit"])
    import sqlite3, time
    os.makedirs(os.environ["HOME"] + "/.codex", exist_ok=True)
    with sqlite3.connect(os.environ["HOME"] + "/.codex/queue_1.sqlite") as db:
        db.execute("create table if not exists queued_items (thread_id text, payload_json text)")
        if state.get("codex_busy"):
            text = json.dumps({"UserInput": {"content": [{"type": "text", "text": args[4]}]}}, separators=(",", ":"))
            db.execute("insert into queued_items values (?, ?)", (args[2], text))
elif me == "swarm":
    if state.get("swarm_exit"):
        sys.exit(state["swarm_exit"])
    print(state["swarm_text"] if "swarm_text" in state else json.dumps(state["swarm"]))
elif me == "zoe":
    print("session tree for " + args[-1])
''' % sys.executable


def box(text=""):
    return f"some output\n{RULE}\n❯ {text}\n{RULE}\n  status line\n"


def agent(name, pane, state="idle", **kw):
    return {"name": name, "pane_id": pane, "agent": "claude", "agent_status": state, "focused": False, "workspace_id": "w1",
            "state_change_seq": 5, "agent_session": {"agent": "claude", "kind": "id", "value": f"sid-{name}"}, **kw}


def plant_mail(root, name, senders, text="hi"):
    (root / name).mkdir(exist_ok=True)
    rows = [{"ts": "2026-01-01T00:00:00Z", "from": s, "to": name, "topic": "t", "urgent": False, "text": text} for s in senders]
    (root / name / "inbox.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


def cases(cls, name, check, examples):
    """Give each independent example a unittest ID, a process and a fresh bus."""
    for label, args in examples.items():
        method = f"test_{name}_{label}"
        if hasattr(cls, method):
            raise ValueError(f"Duplicate test {method}")
        setattr(cls, method, partialmethod(check, *args))


class Bus(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="agent-bus-test-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.root = self.dir / "bus"
        self.root.mkdir()
        self.tool = self.dir / "agent-bus"
        shutil.copy(TOOL, self.tool)
        self.addCleanup(self.stop_deferred)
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

    def save(self):
        (self.dir / "state.json").write_text(json.dumps(self.state))
        (self.root / "config.json").write_text(json.dumps(self.cfg))

    def hold_clock(self):
        """Only the tool and its children see this clock. Test deadlines still use real time."""
        shutil.copy(Path(__file__).with_name("bell_clock.py"), self.dir)
        source = self.tool.read_text()
        self.assertEqual(source.count("\nimport time\n"), 1)
        self.tool.write_text(source.replace("\nimport time\n", "\nimport bell_clock as time\n"))
        self.set_clock(time.time())

    def set_clock(self, now):
        self.now = now
        temp = self.dir / "next"
        temp.write_text(str(now))
        temp.replace(self.dir / "now")

    @staticmethod
    def bell_due(path):
        try:
            return float(path.read_text() or 0)
        except FileNotFoundError:
            return 0

    def advance_to_bell(self, due):
        self.assertGreater(due, self.now)
        self.assertTrue(self.wait_for((self.dir / f"started-{due}").exists), f"bell due at {due} did not start")
        self.set_clock(due)

    def sleepers(self):
        out = subprocess.run(["ps", "-ww", "-axo", "pid=,command="], capture_output=True, text=True, timeout=WAIT_S, check=True).stdout
        return [x for x in out.splitlines() if f"{self.tool.parent.name}/agent-bus bell" in x]

    def stop_deferred(self):
        """Deferred bells sleep in their own process; stop only this test's, found by its unique folder."""
        for line in self.sleepers():
            try:
                os.kill(int(line.split()[0]), signal.SIGTERM)
            except ProcessLookupError:
                pass

    @contextmanager
    def watch(self, to="g", every=30):
        """Keep the pinger's flushed log readable while the test waits for a pass."""
        self.ping_log = self.dir / "ping.log"
        with self.ping_log.open("w") as log:
            p = subprocess.Popen([sys.executable, str(self.tool), "ping", "--to", to, "--watch", str(every)],
                                 env=self.env, stdout=log, stderr=subprocess.STDOUT)
        try:
            yield p
        finally:
            p.terminate()
            try:
                p.wait(WAIT_S)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(WAIT_S)
                raise

    def run_bus(self, *args, stdin=None, env=None, timeout=WAIT_S, cwd=None):
        return subprocess.run([sys.executable, str(self.tool), *args], capture_output=True, text=True, input=stdin,
                              env={**self.env, **(env or {})}, timeout=timeout, cwd=cwd)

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
        end = time.monotonic() + seconds
        while True:
            seen = what()
            if seen or time.monotonic() >= end:
                return seen
            time.sleep(0.1)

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
