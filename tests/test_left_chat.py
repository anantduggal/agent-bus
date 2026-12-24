"""Mail for a Codex chat whose window has just closed. The server here keeps a chat without a window for 60 seconds and starts whatever
is added to it, as the real one does; `seen` is what a person sees, `unseen` what went into a chat that nobody looks at."""
import contextlib
import fcntl
import json
import os
import pty
import runpy
import socket
import subprocess
import sys
import tempfile
import termios
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from harness import TOOL
from test_activity import CODEX, SessionBus

B, C = CODEX, CODEX.replace("2", "3")
MINUTE = 60


class LeftChat(SessionBus):
    def setUp(self):
        super().setUp()
        self.clock = 1_800_000_000.0
        self.chats, self.windows, self.queue, self.later = {}, {}, [], []
        self.seen, self.unseen, self.looks = [], [], 0
        for name, value in dict(codex_link=lambda: contextlib.nullcontext(self.request), codex_windows=self.open_windows,
                                defer_bell=lambda *args, **more: self.later.append((args, more)), herdr_agents=lambda: {},
                                ring_codex=lambda *args: self.fail("went around the server")).items():
            self.bus[name] = value
        self.use(patch("time.time", lambda: self.clock))
        self.use(patch("time.monotonic", lambda: self.clock))
        self.use(patch("time.sleep", self.passes))
        self.window("b", B)
        self.clock += 500

    # what the person does
    def window(self, name, chat=None, made=True):
        self.windows[name] = {"opened": self.clock, "chat": None}
        if chat:
            self.show(name, chat, made)

    def show(self, name, chat, made=True):
        if chat not in self.chats or made:
            self.chats[chat] = {"made": self.clock, "left": None, "source": "user", "loaded": True, "state": "idle"}
        self.leave(self.windows[name]["chat"], name)
        self.windows[name]["chat"] = chat
        self.chats[chat].update(left=None, loaded=True)
        for text in [t for c, t in self.queue if c == chat]:  # what waited there is taken now
            self.queue.remove((chat, text))
            self.starts(chat, text)

    def leave(self, chat, name):
        if chat and not any(w["chat"] == chat for n, w in self.windows.items() if n != name):
            self.chats[chat]["left"] = self.clock

    def quits(self, name):
        self.leave(self.windows[name]["chat"], name)
        del self.windows[name]

    # what the computer and the server say
    def open_windows(self):
        self.looks += 1
        return {f"{name} started": int(w["opened"]) for name, w in self.windows.items()}

    def starts(self, chat, text):
        (self.unseen if self.chats[chat]["left"] is not None else self.seen).append((chat, text))

    def request(self, method, threadId=None, **params):
        if method == "thread/loaded/list":
            return {"data": [c for c, about in self.chats.items() if about["loaded"]], "nextCursor": None}
        about = self.chats[threadId]
        if method == "thread/read":
            return {"thread": {"id": threadId, "status": {"type": about["state"] if about["loaded"] else "notLoaded"}, "ephemeral": about["source"] == "thread_title",
                               "threadSource": about["source"], "originator": "codex-tui", "createdAt": int(about["made"])}}
        if method == "thread/queue/add":
            text = params["input"][0]["text"]
            if about["loaded"]:
                self.starts(threadId, text)
            else:
                self.queue.append((threadId, text))
            return {"queuedSubmission": {"id": "x"}}
        if method == "thread/queue/list":
            return {"data": [], "nextCursor": None}
        self.fail(method)

    def passes(self, seconds=1):
        self.clock += seconds
        for about in self.chats.values():
            if about["left"] is not None and self.clock - about["left"] >= MINUTE:
                about["loaded"] = False
        for at, act in list(getattr(self, "plan", [])):
            if self.clock >= at:
                self.plan.remove((at, act))
                act()

    def mail(self, name="b", *flags, then=()):
        """Send one, and let its observer look until it has nothing left to do; `then`: what happens after so many seconds."""
        self.plan = [(self.clock + after, act) for after, act in then]
        said = self.command("send", "--to", name, "--from", "a", "hi", *flags)
        while self.later:
            (to, _), more = self.later.pop(0)
            self.bus["observe_bell"](to, more["follow"], more["urgent"])
        return said

    def test_nobody_comes_back(self):
        self.quits("b")
        self.assertIn("window may have closed just now", self.mail())
        self.passes(MINUTE)
        self.assertEqual((self.seen, self.unseen, len(self.queue)), ([], [], 1))
        self.window("again", B, made=False)
        self.assertEqual((len(self.seen), self.unseen, self.queue), (1, [], []))

    def test_urgent_mail_waits_as_well(self):
        self.quits("b")
        self.mail("b", "--urgent")
        self.assertEqual((self.seen, self.unseen, len(self.queue)), ([], [], 1))

    def test_the_chat_is_open_again_soon(self):
        self.quits("b")
        self.passes(5)
        began = self.clock
        self.mail(then=[(10, lambda: self.window("again", B, made=False))])
        self.assertEqual((len(self.seen), self.unseen), (1, []))
        self.assertLess(self.clock - began, 75)

    def test_an_open_window_gets_it_at_once(self):
        began = self.clock
        for _ in range(3):
            self.mail()
            self.command("read", "--me", "b")
        self.assertEqual((len(self.seen), self.clock, self.looks), (3, began, 3), "one look at the computer for each")

    def test_of_two_windows_one_quits(self):
        self.command("join", "c", "--codex", C)
        self.window("c", C)
        self.clock += 500
        self.quits("b")
        self.mail("c")
        self.assertEqual(([chat for chat, _ in self.seen], self.unseen), ([C], []), "the open one, as soon as the left one is gone")
        self.mail("b")
        self.assertEqual((len(self.seen), self.unseen, len(self.queue)), (1, [], 1))

    def test_a_new_window_counts_for_its_own_new_chat_only(self):
        self.quits("b")
        self.passes(1)
        self.window("other", C)
        self.mail()
        self.assertEqual((self.seen, self.unseen, len(self.queue)), ([], [], 1))

    def test_a_list_of_chats_to_resume_is_no_window_of_this_one(self):
        self.quits("b")
        self.window("list")
        self.mail()
        self.assertEqual((self.seen, self.unseen, len(self.queue)), ([], [], 1))

    def test_a_new_chat_in_the_same_window(self):
        self.command("join", "c", "--codex", C)
        self.show("b", C)
        self.mail("c")
        self.assertEqual(([chat for chat, _ in self.seen], self.unseen), ([C], []))

    def test_mail_follows_into_the_new_chat_that_reads(self):
        """/new, and the new chat reads its mail without having joined. The old one goes a minute later, with a bell that is held for it."""
        self.show("b", C)
        reads = {"type": "event_msg", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.clock)), "payload": {"type": "item_completed", "item": {"type": "CommandExecution", "exit_code": 0, "command": ["agent-bus", "read", "--me", "b"]}}}
        self.log.with_name(f"rollout-{C}.jsonl").write_text(json.dumps(reads) + "\n")
        with patch.dict("os.environ", {"CODEX_THREAD_ID": C}):
            self.command("read", "--me", "b")
        self.bus["writers"] = lambda path: ["22"] if any(c in path and about["loaded"] for c, about in self.chats.items()) else []
        self.mail()
        self.assertEqual(([chat for chat, _ in self.seen], self.unseen, self.queue), ([C], [], []))

    def test_a_window_that_keeps_two_chats_waits_once(self):
        self.chats[C] = {**self.chats[B]}  # /fork: both stay loaded
        began = self.clock
        self.mail()
        self.assertEqual((len(self.seen), self.unseen), (1, []))
        self.assertLessEqual(self.clock - began, 75)
        self.command("read", "--me", "b")
        began = self.clock
        self.mail()
        self.assertEqual((len(self.seen), self.clock), (2, began), "nobody has left since")

    def test_chats_that_no_person_opened_do_not_count(self):
        for n, source in enumerate(("thread_title", "subagent", "tui_side_chat")):
            self.chats[CODEX.replace("2", str(n + 5))] = {**self.chats[B], "source": source}
        began = self.clock
        self.mail()
        self.assertEqual((len(self.seen), self.clock), (1, began))

    def test_where_nothing_can_be_seen_it_goes_as_before(self):
        def refuses():
            raise FileNotFoundError("ss")
        self.bus["codex_windows"] = refuses
        self.mail()
        self.assertEqual(len(self.seen), 1)

    def test_a_read_while_it_waits_ends_it(self):
        self.quits("b")
        self.mail(then=[(3, lambda: self.command("read", "--me", "b"))])
        self.assertEqual((self.seen, self.unseen, self.queue), ([], [], []))

    def test_a_dead_observer_is_replaced_by_whoever_runs_next(self):
        """Its process was stopped while the line waited. The background `wait` of a Claude Code session looks after such lines, too."""
        self.quits("b")
        self.bus["defer_bell"] = lambda *args, **more: self.later.append((args, more)) or 4242
        self.command("send", "--to", "b", "--from", "a", "hi")
        ((to, _), more), = self.later
        with patch("time.sleep", side_effect=[None, None, SystemExit]), self.assertRaises(SystemExit):
            self.bus["observe_bell"](to, more["follow"], more["urgent"])  # it has looked twice
        self.later.clear()
        self.passes(30)
        self.bus["tell_rest"]()
        self.assertEqual(self.later, [], "it is at work")
        self.dead.add(4242)
        self.bus["tell_rest"]()
        ((to, _), more), = self.later
        self.bus["observe_bell"](to, more["follow"], more["urgent"])
        self.assertEqual((self.seen, self.unseen, len(self.queue)), ([], [], 1))
        self.later.clear()
        self.bus["tell_rest"]()
        self.assertEqual(self.later, [], "the new one came to its end by itself")


class RealWindows(unittest.TestCase):
    """The real computer: a program at a terminal that is connected to the server is a window."""

    def begin(self, code, *args, terminal):
        ours, theirs = pty.openpty() if terminal else (None, subprocess.PIPE)
        p = subprocess.Popen([sys.executable, "-c", code, self.path, *args], stdin=theirs, stdout=subprocess.PIPE, start_new_session=True,
                             preexec_fn=(lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0)) if terminal else None)
        for end in (ours, theirs) if terminal else ():
            self.addCleanup(os.close, end)
        self.addCleanup(p.communicate)
        self.addCleanup(p.kill)
        line = self.server.accept()[0]
        self.addCleanup(line.close)
        return p, line

    def test_who_is_connected_from_a_terminal(self):
        folder = tempfile.TemporaryDirectory(dir="/tmp")  # a socket's path must be short
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(os.path.realpath(folder.name), "s")
        self.server = socket.socket(socket.AF_UNIX)
        self.addCleanup(self.server.close)
        self.server.bind(self.path)
        self.server.listen()
        link = "import json, runpy, socket, sys; from pathlib import Path; s = socket.socket(socket.AF_UNIX); s.connect(sys.argv[1]); s.recv(1); "
        window, _ = self.begin(link, terminal=True)
        self.begin(link, terminal=False)
        # who asks sits at a terminal, too, as somebody who types `agent-bus send`
        asks, line = self.begin(link + "bus = runpy.run_path(sys.argv[2])['codex_windows'].__globals__; bus['CODEX_SOCKET'] = Path(sys.argv[1]); "
                                "print(json.dumps(bus['codex_windows']()))", str(TOOL), terminal=True)
        line.sendall(b"!")
        ((who, opened),) = json.loads(asks.stdout.readline()).items()
        self.assertEqual(who.split()[0], str(window.pid))
        self.assertLess(abs(time.time() - opened), 60)

    def test_who_does_not_see_himself_knows_nothing(self):
        bus = runpy.run_path(str(TOOL))["codex_windows"].__globals__
        bus["CODEX_SOCKET"] = Path("/tmp/nobody-listens-here")
        self.assertRaises(ValueError, bus["codex_windows"])
