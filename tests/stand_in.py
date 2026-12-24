"""Stand-ins for herdr, zoe, codex and a swarm command. They note each call and answer from the test's state.json."""
import contextlib
import json
import os
import sqlite3
from pathlib import Path


class Hangs(Exception):
    """This command gives no answer for so many seconds."""


def answer(args):
    """(exit code, output, errors). The folder and the home are those of the command that calls."""
    here, args = Path(os.environ["FAKE_DIR"]), [os.path.basename(args[0]), *args[1:]]
    with open(here / "calls.jsonl", "a") as f:
        f.write(json.dumps(args) + "\n")
    state = json.loads((here / "state.json").read_text())
    return {"herdr": herdr, "codex": codex, "swarm": swarm, "zoe": zoe}[args[0]](args[1:], state, here)


def herdr(args, state, here):
    if state.get("herdr_exit"):
        return state["herdr_exit"], "", ""
    if args[:2] == ["agent", "list"]:
        return 0, json.dumps({"result": {"agents": state["agents"]}}), ""
    if args[:2] == ["pane", "get"]:
        if state.get("read_exit"):
            return state["read_exit"], "", ""
        found = next((a for a in state["agents"] if a["pane_id"] == args[2] or args[2] == "--current"), None)
        if not found:
            return 1, json.dumps({"error": {"code": "pane_not_found"}}), ""
        # as the real one: no name and no state_change_seq here, only in `agent list`
        return 0, json.dumps({"result": {"pane": {k: v for k, v in found.items() if k not in ("name", "state_change_seq")}}}), ""
    if args[:2] in (["pane", "read"], ["agent", "read"]):
        if state.get("read_exit"):
            return state["read_exit"], "", ""
        if state.get("read_hangs"):
            raise Hangs(state["read_hangs"])
        return 0, state["screens"].get(args[2], state["screen"]), ""
    if args[:2] == ["pane", "send-keys"]:
        if args[3:] == ["esc"] and state.get("esc", "closes") != "closes":
            code = state["esc"]
            return (code, "", "") if isinstance(code, int) else (1, "", f"{code}\n")
        next(a for a in state["agents"] if a["pane_id"] == args[2])["agent_status"] = "idle"  # Esc closes the dialog
        state.update(state.get("after_esc", {}))
        for row in state.get("chat_rows", []):  # what Claude Code notes then
            with open(state["chat"], "a") as chat:
                chat.write((row if isinstance(row, str) else json.dumps(row)) + "\n")
        (here / "state.json").write_text(json.dumps(state))
    if args[:2] == ["agent", "prompt"]:
        return state.get("prompt_exit", 0), "", ""
    if args[:2] == ["tab", "create"]:
        return 0, json.dumps({"result": {"root_pane": {"pane_id": "w9:p9"}}}), ""
    return 0, "", ""


def codex(args, state, here):
    """As Codex 0.179.0: a queued line stays in its database until the session's turn ends."""
    if state.get("codex_exit"):
        return state["codex_exit"], "", state.get("codex_says", "Error") + "\n" if state["codex_exit"] == 1 else ""
    home = Path(os.environ["HOME"]) / ".codex"
    home.mkdir(exist_ok=True)
    with contextlib.closing(sqlite3.connect(home / "queue_1.sqlite")) as db:
        try:
            db.execute("create table if not exists queued_items (thread_id text, payload_json text)")
        except sqlite3.DatabaseError as e:
            return 1, "", f"Error: {e}\n"
        if state.get("codex_busy"):
            text = json.dumps({"UserInput": {"content": [{"type": "text", "text": args[4]}]}}, separators=(",", ":"))
            db.execute("insert into queued_items values (?, ?)", (args[2], text))
        db.commit()
    return 0, f"Queued message 00000000-0000-7000-8000-000000000001 for thread {args[2]}.\n", ""


def swarm(args, state, here):
    if state.get("swarm_exit"):
        return state["swarm_exit"], "", ""
    return 0, state["swarm_text"] if "swarm_text" in state else json.dumps(state["swarm"]), ""


def zoe(args, state, here):
    return 0, f"session tree for {args[-1]}\n", ""
