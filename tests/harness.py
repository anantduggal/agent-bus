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
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOOL = Path(os.environ.get("AGENT_BUS_TOOL", REPO / "agent-bus")).resolve()
RULE = "─" * 40
HERE_SCREENS = Path(__file__).resolve().parent / "screens"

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


class Bus(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="agent-bus-test-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.root = self.dir / "bus"
        self.root.mkdir()
        self.tool = self.dir / "agent-bus"
        shutil.copy(TOOL, self.tool)
        self.addCleanup(self.stop_deferred, self.tool)
        bins = self.dir / "bin"
        bins.mkdir()
        (self.dir / "home").mkdir()
        for p in (bins / "herdr", bins / "zoe", bins / "swarm"):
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

    @staticmethod
    def stop_deferred(tool):
        """Deferred bells sleep in their own process; stop only this test's, found by its unique folder."""
        out = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True).stdout
        for line in out.splitlines():
            if str(tool.parent.name) + "/agent-bus bell" in line:
                try:
                    os.kill(int(line.split()[0]), signal.SIGTERM)
                except ProcessLookupError:
                    pass

    def run_bus(self, *args, stdin=None, env=None, timeout=20, cwd=None):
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

    def inbox(self, name):
        p = self.root / name / "inbox.jsonl"
        return [json.loads(x) for x in p.read_text().splitlines() if x[:1] not in ("", "#")] if p.exists() else []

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
