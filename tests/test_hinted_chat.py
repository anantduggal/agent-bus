"""A Codex chat that reads an agent's mail without having joined. The read leaves the chat's id in the bus folder, where anybody can write
one; what makes the bus believe it is the chat's own log."""
import contextlib
import json
import os
import subprocess
import time
from unittest.mock import Mock, patch

from test_activity import CODEX, SessionBus

OLD, NEW, OTHER = CODEX, CODEX.replace("2", "7"), CODEX.replace("2", "8")


class HintedChat(SessionBus):
    def setUp(self):
        super().setUp()
        self.bells = []
        self.closed = {OLD}
        for name, value in dict(writers=lambda path: [] if any(sid in path for sid in self.closed) else ["22"], herdr_agents=lambda: self.herdr,
                                ring_codex=lambda name, sid, text: self.bells.append(sid) or "", defer_bell=Mock(return_value=1),
                                ring_pane=lambda name, pane, text: (self.bells.append("typed") or "", "bell rung")).items():
            self.bus[name] = value
        self.herdr = {}
        self.command("join", "c", "--group", "team")
        os.utime(self.log, (0, time.time() - 60))  # the chat that joined said its last word a minute ago

    def chat(self, sid):
        log = self.root / f".codex/sessions/2026/01/01/rollout-{sid}.jsonl"
        log.touch()
        return log

    def ran(self, sid, command, code=0, kind="item_completed"):
        item = {"type": "CommandExecution", "command": command if isinstance(command, list) else ["/bin/zsh", "-lc", command], "exit_code": code}
        with self.chat(sid).open("a") as log:
            print(json.dumps({"type": "event_msg", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "payload": {"type": kind, "item": item}}), file=log)

    def reads(self, sid, name="b", command=None):
        """The chat reads this agent's mail: the hint in the folder, and the row in its log."""
        with patch.dict(os.environ, {"CODEX_THREAD_ID": sid}):
            self.command("read", "--me", name)
        self.ran(sid, command or f"agent-bus read --me {name}")

    def mail(self, name="b", *flags):
        self.bells.clear()
        self.bus["agent_dir"](name)
        (self.root / name / "last_bell").write_text("0")
        self.command("send", "--to", name, "--from", "c", "hi", *flags)
        rang = list(self.bells)
        self.command("read", "--me", name)
        return rang

    def test_a_restarted_chat_is_rung_after_its_first_read(self):
        self.assertEqual(self.mail(), [OLD], "the closed one keeps it for its resume")
        self.reads(NEW)
        self.assertEqual(self.mail(), [NEW])
        self.closed.clear()
        self.assertEqual(self.mail(), [OLD], "whoever joined comes first while its chat is open")

    def test_a_draft_or_a_dialog_in_its_pane_holds_nothing_up(self):
        self.command("join", "b", "--pane", "w1:p2")
        self.herdr = {"w1:p2": {"pane_id": "w1:p2", "agent": "codex", "name": "b", "agent_status": "blocked", "silence_session": NEW}}
        self.bus["ring_pane"] = lambda name, pane, text: ("a dialog is open", "")
        self.reads(NEW)
        self.assertEqual(self.mail(), [NEW])

    def test_when_typing_fails_its_chat_is_rung(self):
        self.pane_only()
        self.bus["ring_pane"] = lambda *args: ("", "bell failed (exit 4)")
        self.assertEqual(self.write(), [NEW])

    def test_when_nobody_can_say_who_writes_the_joined_chat_its_pane_is_rung(self):
        """After /new the pane may show another chat, and the joined one may be closed: a line in its queue would lie there."""
        self.command("join", "b", "--pane", "w1:p2")
        self.herdr = {"w1:p2": {"pane_id": "w1:p2", "agent": "codex", "name": "b", "agent_status": "idle"}}
        self.bus["writers"] = Mock(side_effect=subprocess.TimeoutExpired("lsof", 1))
        self.assertEqual(self.mail(), ["typed"])

    def test_the_forms_in_which_an_agent_reads(self):
        for n, command in enumerate(("agent-bus read --me b 2>&1 | head -40", "cd ~/shop && agent-bus read --me b", "/opt/x/agent-bus read --me=b",
                                     "agent-bus read --me b; agent-bus board", "git status\nagent-bus read --me b", "X=1 agent-bus read --me b")):
            with self.subTest(command):
                sid = CODEX.replace("2", "abcdef"[n])
                self.reads(sid, command=command)
                self.assertEqual(self.mail(), [sid])

    def test_the_words_alone_are_no_read(self):
        with patch.dict(os.environ, {"CODEX_THREAD_ID": NEW}):
            self.command("read", "--me", "b")
        self.chat(NEW)
        for command in ('agent-bus send --to b "run agent-bus read --me b now"', "echo agent-bus read --me b", "ls # agent-bus read --me b",
                        "cat <<X\nagent-bus read --me b\nX", "echo 'agent-bus read --me b", "agent-bus send read --me b", "true || agent-bus read --me b"):
            self.ran(NEW, command)
        self.ran(NEW, "agent-bus read --me b", code=1)
        self.ran(NEW, "agent-bus read --me b", kind="item_started")
        self.assertEqual(self.mail(), [OLD])

    def test_a_planted_hint_reaches_nobody(self):
        self.bus["agent_dir"]("b")
        (self.root / "b/chat").write_text(NEW)
        self.ran(NEW, "ls")
        self.assertEqual(self.mail(), [OLD])
        for plant in (lambda path: path.write_text("../../x"), os.mkfifo, lambda path: path.symlink_to("/etc/passwd")):
            (self.root / "b/chat").unlink()
            plant(self.root / "b/chat")
            self.assertEqual(self.mail(), [OLD])

    def test_a_lead_who_once_looked_gets_no_bell_of_the_other(self):
        self.reads(NEW, "c")
        self.reads(NEW, "b")
        self.assertEqual(self.mail(), [OLD])

    def test_a_chat_that_joined_as_another_is_that_ones(self):
        self.reads(NEW)
        self.command("join", "c", "--codex", NEW)
        self.assertEqual(self.mail(), [OLD])

    def test_a_private_chat_that_reads_mail_stays_private(self):
        self.reads(NEW)
        self.herdr = {"w1:p9": {"pane_id": "w1:p9", "agent": "codex", "silence_session": NEW}}
        self.command("join", "c", "--quiet-pane", "w1:p9")
        self.assertEqual(self.mail(), [OLD])

    def test_a_name_that_moved_to_claude_code_leaves_its_codex_chat(self):
        self.reads(NEW)
        self.assertEqual(self.mail(), [NEW])
        self.command("join", "b", "--pane", "none")
        with patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": OTHER}):
            self.command("join", "b", "--here")
        self.assertNotIn(NEW, self.mail())

    def test_another_program_under_its_name_in_its_pane_comes_first(self):
        self.command("join", "b", "--pane", "w1:p2")
        self.herdr = {"w1:p2": {"pane_id": "w1:p2", "agent": "claude", "name": "b", "agent_status": "idle"}}
        self.reads(NEW)
        self.assertEqual(self.mail(), ["typed"])

    def test_a_chat_known_by_its_pane_is_still_rung_in_its_running_turn(self):
        """A process of its own: the queue would keep the line to the end of the turn. It takes over when the box is not free."""
        self.command("join", "c2", "--pane", "w1:p2", "--group", "team")
        self.herdr = {"w1:p2": {"pane_id": "w1:p2", "agent": "codex", "name": None, "agent_status": "working", "silence_session": NEW}}
        self.reads(NEW, "c2")
        self.bus["codex_link"] = Mock(side_effect=AssertionError("its window comes first, also on the shared server"))
        self.assertEqual(self.mail("c2"), ["typed"])
        self.bus["codex_link"] = Mock(side_effect=FileNotFoundError)
        self.bus["ring_pane"] = lambda name, pane, text: ("text in its input box", "")
        self.assertEqual(self.mail("c2"), [NEW])
        self.herdr["w1:p2"]["silence_session"] = OTHER
        self.assertEqual(self.mail("c2"), [], "a helper read its mail, and its own window shows another chat")

    def pane_only(self, *problems):
        """An agent known by its pane alone, whose own chat reads; its box answers with these problems, then it is free."""
        self.command("join", "c2", "--pane", "w1:p2", "--group", "team")
        self.herdr = {"w1:p2": {"pane_id": "w1:p2", "agent": "codex", "name": None, "agent_status": "idle", "silence_session": NEW}}
        self.reads(NEW, "c2")
        box = iter(problems)
        def types(name, pane, text):
            if problem := next(box, ""):
                return problem, ""
            self.bus["stamp_bell"](name, self.bus["cursor"](name), "typed")
            self.bells.append("typed")
            return "", "bell rung"
        self.bus.update(ring_pane=types, readable_pane=lambda pane: True, codex_link=Mock(side_effect=FileNotFoundError))

    def write(self):
        self.bells.clear()
        self.command("send", "--to", "c2", "--from", "c", "hi")
        return list(self.bells)

    def test_after_a_draft_the_next_mail_is_typed_at_once(self):
        self.pane_only("text in its input box")
        for link in (Mock(side_effect=FileNotFoundError), lambda: contextlib.nullcontext(self.server)):  # a process of its own, the shared server
            with self.subTest(link=link):
                self.pane_only("text in its input box")
                self.bus["codex_link"] = link
                self.assertEqual(self.write(), [NEW])
                self.command("read", "--me", "c2")
                self.assertEqual(self.write(), ["typed"])
                self.command("read", "--me", "c2")

    def server(self, method, threadId=None, **params):
        if method == "thread/read":
            return {"thread": {"id": threadId, "status": {"type": "idle"}}}
        if method == "thread/queue/add":
            self.bells.append(threadId)
            return {"queuedSubmission": {"id": "x"}}
        return {"data": [], "nextCursor": None}

    def test_in_a_running_turn_it_waits_for_the_box(self):
        self.pane_only("text in its input box", "text in its input box")
        with self.chat(NEW).open("a") as log:
            print(json.dumps({"type": "event_msg", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "payload": {"type": "task_started", "turn_id": "x"}}), file=log)
        self.bus["active_turn"] = lambda sid: "x"
        self.assertEqual(self.write(), [], "the queue would keep it to the end of the turn")
        self.bus["defer_bell"].assert_called()  # that one looks at the box every ten seconds
        self.bus["active_turn"] = lambda sid: ""
        self.command("bell", "--to", "c2")
        self.assertEqual(self.bells, [NEW], "the turn is over, and the draft still stands there")

    def test_a_person_in_that_pane_is_left_alone(self):
        self.pane_only("a person chats in that pane: nothing is ever typed there")
        self.assertEqual(self.write(), [])

    def test_a_chat_that_only_helped_out_before_is_no_successor(self):
        self.reads(NEW)
        os.utime(self.log, (0, time.time() + 5))  # the one that joined went on after that, and closed then
        self.assertEqual(self.mail(), [OLD])

    def test_a_chat_that_never_joined_and_has_no_pane_is_rung(self):
        self.command("join", "c2", "--group", "team")
        self.assertEqual(self.mail("c2"), [])
        self.reads(NEW, "c2")
        self.assertEqual(self.mail("c2"), [NEW])

    def test_urgent_mail_is_not_typed_into_a_stranger_in_its_pane(self):
        self.command("join", "b", "--pane", "w1:p2")
        self.herdr = {"w1:p2": {"pane_id": "w1:p2", "agent": "claude", "name": None, "agent_status": "idle"}}
        self.reads(NEW)
        self.assertEqual(self.mail("b", "--urgent"), [NEW])

    def test_an_unanswered_look_keeps_the_chat_that_joined(self):
        self.reads(NEW)
        self.bus["writers"] = Mock(side_effect=OSError)
        self.assertEqual(self.mail(), [OLD])

    def test_a_long_chat_is_read_once(self):
        for n in range(2000):
            self.ran(NEW, f"ls {n}")
        self.reads(NEW)
        self.assertEqual(self.mail(), [NEW])
        kept = json.loads((self.root / ".config/agent-bus/reads.json").read_text())[str(self.root.resolve())][NEW]
        self.assertEqual((kept["to"], kept["names"]), (self.chat(NEW).stat().st_size, ["b"]))
        with patch.dict(self.bus, names_read=Mock(side_effect=AssertionError("read again from its beginning"))):
            self.assertEqual(self.mail(), [NEW])

    def test_the_lead_hears_of_a_hang_in_that_chat(self):
        self.reads(NEW)
        chat = self.bus["Pinger"].pane_chat
        self.assertEqual(chat("b", {"agent": "codex", "silence_session": None}), (NEW, True))
        self.assertEqual(chat("b", {"agent": "codex", "silence_session": OTHER}), (OTHER, False), "what Herdr shows in its pane comes first, as before")
