"""A person closes the windows of the agents and opens them again: who has which name, and whom does mail reach?"""
import contextlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from unittest.mock import Mock

from harness import Bus
from test_activity import CODEX, SessionBus
from world import Held

STARTED = "Wed Dec 23 00:00:00 2026"  # what the world's ps says of everybody
SHOP = "/work/shop"


def sid(n):
    return "-".join(str(n) * k for k in (8, 4, 4, 4, 12))  # built, so that no scan takes it for a real id


class Window:
    """Claude Code in a terminal: a process, the file that it keeps about itself, and the logs of its chats."""

    def __init__(self, test, chat, folder=SHOP, entrypoint="cli"):
        self.test, self.chat, self.folder, self.got = test, chat, folder, []
        self.claude = test.dir / "home/.claude"
        self.log.parent.mkdir(parents=True, exist_ok=True)
        (self.claude / "sessions").mkdir(exist_ok=True)
        self.process = Held(test.world, test.dir / "nothing", False)
        test.world.held.append(self.process)
        short = Path(tempfile.mkdtemp(prefix="ab", dir="/tmp"))  # a socket's path must be short
        test.addCleanup(shutil.rmtree, short, ignore_errors=True)
        test.world.sockets[str(short / "s")] = self.take
        self.about = {"pid": self.process.pid, "procStart": STARTED, "messagingSocketPath": str(short / "s"), "cwd": folder, "kind": "interactive",
                      "entrypoint": entrypoint, "status": "idle", "statusUpdatedAt": 1, "startedAt": test.now * 1000}
        self.save()
        test.later()

    @property
    def log(self):
        return self.claude / f"projects/{self.folder.replace('/', '-')}/{sid(self.chat)}.jsonl"

    def save(self):
        (self.claude / f"sessions/{self.process.pid}.json").write_text(json.dumps({**self.about, "sessionId": sid(self.chat)}))

    def write(self, *rows):
        with open(self.log, "a") as f:
            f.writelines(json.dumps(row) + "\n" for row in rows)
        os.utime(self.log, (self.test.now,) * 2)

    def says(self, text):
        stamp = self.test.world.time.strftime("%Y-%m-%dT%H:%M:%S.000Z", self.test.world.time.gmtime(self.test.now))
        self.write({"type": "user", "cwd": self.folder, "timestamp": stamp, "message": {"role": "user", "content": text}})

    def take(self, line):
        self.got.append(json.loads(line)["message"]["content"])
        self.says(self.got[-1])

    def run(self, *args):
        """The chat runs agent-bus: (what it prints, its errors)."""
        r = self.test.run_bus(*args, env={"CLAUDE_CODE_SESSION_ID": sid(self.chat)})
        self.test.later()
        return r.stdout, r.stderr

    def join(self, name):
        self.says("join the bus")
        self.test.assertIn("bells are put into its session", self.run("join", name, "--here")[0])
        return self

    def clear(self, chat):
        """/clear begins a new chat in the same process, whose log names the one before."""
        self.write({"type": "cost-state"})
        before, self.chat = self.chat, chat
        self.save()
        self.write({"type": "mode"}, {"type": "derived-from", "v": 1, "sessionId": sid(chat),
                                      "sessions": [{"type": "claude_code_session", "id": sid(before), "via": "clear"}]})
        self.says("/clear")
        self.test.later()

    def close(self):
        self.write({"type": "cost-state"})
        (self.claude / f"sessions/{self.process.pid}.json").unlink()
        self.test.world.held.remove(self.process)
        self.test.later()


class Shop(Bus):
    def setUp(self):
        super().setUp()
        self.state["agents"] = []
        self.cfg = {"agents": {"boss": {"pane": None}}, "groups": {}}
        self.save()

    def later(self, seconds=5):
        self.world.advance(self.now + seconds)

    def mail(self, name, text, sender="boss", **kw):
        said = self.ok("send", "--to", name, "--from", sender, text, **kw)
        self.later()
        return said

    def panes(self, **chats):
        """What Herdr shows."""
        self.state["agents"] = [{"name": None, "pane_id": pane.replace("_", ":"), "agent": "claude", "agent_session": {"value": sid(n)}} for pane, n in chats.items()]
        (self.dir / "state.json").write_text(json.dumps(self.state))

    def chat(self, n, folder=SHOP, **about):
        day = self.dir / "home/.codex/sessions/2026/12/24"
        day.mkdir(parents=True, exist_ok=True)
        made = f"{int(self.now * 1000):012x}"
        chat = f"{made[:8]}-{made[8:]}-7{str(n) * 3}-8{str(n) * 3}-{str(n) * 12}"
        log = day / f"rollout-x-{chat}.jsonl"
        stamp = self.world.time.strftime("%Y-%m-%dT%H:%M:%S.000Z", self.world.time.gmtime(self.now))
        log.write_text(json.dumps({"timestamp": stamp, "type": "session_meta", "payload": {"cwd": folder, "originator": "codex-tui", "thread_source": "user", **about}}) + "\n")
        for path in (log, day):
            os.utime(path, (self.now,) * 2)
        self.world.held.append(Held(self.world, log, True))
        self.later()
        return chat

    def leave(self, chat):
        self.world.held = [h for h in self.world.held if chat not in h.path]
        self.later()

    def threads(self):
        return [call[3] for call in self.queued()]


class NameBack(Shop):
    def two(self):
        """lead and helper at work in one folder."""
        return Window(self, 1).join("lead"), Window(self, 2).join("helper")

    def reached(self, *windows):
        """Which window a message to lead gets to, by its place, and one to helper."""
        found = []
        for name in ("lead", "helper"):
            before = [len(w.got) for w in windows]
            self.mail(name, "a question")
            found.append(next((i for i, w in enumerate(windows) if len(w.got) > before[i]), None))
        return tuple(found)

    def test_two_windows_closed_and_opened_again(self):
        """The one opened first gets the name that was used last. Its first message says who it is, its first command the rest."""
        one = two = None
        for closing in (0, 1):
            lead, helper = (one, two) if closing else self.two()
            helper.close()
            lead.close()
            one, two, three = Window(self, 3 + 4 * closing), Window(self, 4 + 4 * closing), Window(self, 5 + 4 * closing)
            self.assertEqual(self.reached(one, two, three), (0, 1))
            three.close()
        self.assertRegex(one.got[0], r'message #2 for lead from agent boss .*you are lead here, answer with: \S+ send --to boss --from lead "\.\.\."\]$')
        out, err = two.run("send", "--to", "boss", "it is done")
        self.assertRegex(err, r"this chat is helper on agent-bus now(.|\n)*start this in the background NOW.* wait --me helper(.|\n)*join none --here")
        self.assertEqual((self.inbox("boss")[-1]["from"], two.run("read")[1]), ("helper", ""), "it hears that once")
        self.mail("helper", "one more")
        self.assertNotIn("you are helper here", two.got[-1])

    def test_the_same_chat_opened_again_is_itself(self):
        """With `claude --continue` it keeps its id, in a new process. After /clear the last chat of the window counts."""
        for cleared in (False, True):
            with self.subTest(cleared=cleared):
                lead, helper = Window(self, 1 + 4 * cleared).join("lead"), Window(self, 2 + 4 * cleared).join("helper")
                if cleared:
                    lead.clear(7)
                lead.close()
                helper.close()
                fresh, *again = [Window(self, n) for n in ((4, 5, 7) if cleared else (3, 1))]
                self.assertEqual(self.reached(fresh, *again), (len(again), 0))
                for window in (fresh, *again):
                    window.close()

    def test_clear_before_the_window_closes(self):
        """The name was used until the window closed, not until /clear. A window that was open beside it is no successor."""
        lead, helper = self.two()
        lead.clear(3)
        lead.clear(4)
        beside = Window(self, 5)
        helper.close()
        lead.close()
        self.assertIn("has ended", self.mail("lead", "nobody is there"))
        self.assertEqual(self.reached(beside, Window(self, 6), Window(self, 7)), (1, 2))
        self.assertEqual(beside.got, [])

    def test_who_does_not_get_a_name(self):
        def lives(lead):
            """While another name is given back beside it."""
            Window(self, 2).join("helper").close()
            Window(self, 3), Window(self, 4)
            self.mail("helper", "a question")

        def cleared_and_lives(lead):
            lead.clear(5)
            lives(lead)

        def another_folder(lead):
            lead.close()
            Window(self, 3, "/work/other")

        def headless(lead):
            """`claude -p` calls itself interactive, too."""
            lead.close()
            Window(self, 3, entrypoint="sdk-cli")

        def no_log(lead):
            lead.close()
            lead.log.unlink()
            Window(self, 3)

        def wants_none(lead):
            lead.close()
            window = Window(self, 3)
            window.says("no name")
            self.assertIn("has no name", window.run("join", "none", "--here")[0])
            window.clear(4)

        def another_pane(lead):
            lead.close()
            Window(self, 3)
            self.panes(w1_p7=3)

        def not_known_since_when(lead):
            lead.close()
            window = Window(self, 3)
            del window.about["startedAt"]
            window.save()
            self.assertNotIn("this chat is", window.run("who")[1])

        for what in (lives, cleared_and_lives, another_folder, headless, no_log, wants_none, another_pane, not_known_since_when):
            with self.subTest(what.__name__):
                self.setUp()
                lead = Window(self, 1).join("lead")
                before = json.loads((self.dir / "home/.config/agent-bus/local.json").read_text())
                what(lead)
                self.mail("lead", "a question")
                after = json.loads((self.dir / "home/.config/agent-bus/local.json").read_text())
                self.assertEqual(*[next(iter(x.values()))["here"]["lead"] for x in (before, after)])

    def test_in_herdr_a_name_stays_with_its_pane(self):
        lead = Window(self, 1).join("lead")
        self.ok("join", "lead", "--pane", "w1:p2")
        lead.close()
        first, second = Window(self, 3), Window(self, 4)
        self.panes(w1_p1=3, w1_p2=4)
        self.mail("lead", "a question")
        self.assertEqual((len(first.got), len(second.got)), (0, 1))

    def test_a_chat_that_is_awake_says_or_chooses_its_name(self):
        lead, helper = self.two()
        early = Window(self, 3)
        helper.close()
        lead.close()
        self.assertIn("Free in this folder: lead, helper. ", early.run("help")[1], "it was open before they closed, so it is asked as well")
        late = Window(self, 4)
        self.assertIn("Free in this folder: lead, helper. ", late.run("help")[1])
        self.assertIn("this chat is helper", late.run("read", "--me", "helper")[1])
        self.assertIn("Free in this folder: lead. ", early.run("who")[1])
        self.assertIn("this chat is lead", Window(self, 5).run("board")[1], "the only one that is left")
        self.assertEqual(early.run("help")[1], "")

    def test_a_name_that_is_given_up_is_free_for_the_next_one(self):
        Window(self, 1).join("lead").close()
        for n, args in ((3, ("join", "none", "--here")), (4, ("join", "other", "--here"))):
            window = Window(self, n)
            window.says("hello")
            self.assertIn("this chat is lead", window.run("help")[1])
            window.run(*args)
        self.assertIn("this chat is lead", Window(self, 5).run("help")[1])

    def test_a_chat_that_wants_no_name_signs_for_nobody_and_gets_no_mail(self):
        window = Window(self, 1).join("lead")
        window.clear(3)
        beside = Window(self, 2)
        self.assertIn("has no name", window.run("join", "none", "--here")[0])
        for chat in (4, 5):
            self.assertIn("say who you are", window.run("read")[1])
            self.mail("lead", "a question")
            self.assertNotIn("unread", window.run("wait", "--me", "lead")[0], "nor does the listener that it started before")
            window.clear(chat)
        after = Window(self, 6)
        self.mail("lead", "a question")
        self.assertEqual([len(w.got) for w in (window, beside, after)], [0, 0, 1], "the next one has the name")
        after.close()
        window.join("lead")
        self.mail("lead", "a question")
        self.assertEqual((len(window.got), len(after.got)), (1, 1), "until it takes one")

    def test_in_the_pane_of_an_agent_too(self):
        self.ok("join", "lead", "--pane", "w1:p1")
        for chat, wishes, bells in ((1, ["join", "none", "--here"], 0), (2, ["help"], 1)):
            window = Window(self, chat)
            self.panes(w1_p1=chat)
            here = {"CLAUDE_CODE_SESSION_ID": sid(chat), "HERDR_PANE_ID": "w1:p1"}
            self.ok(*wishes, env=here)
            self.assertEqual(self.run_bus("read", env=here).returncode, 1 - bells)
            self.mail("lead", "a question")
            self.assertEqual((len(self.bells()), window.got), (bells, []))

    def test_chats_without_a_name_are_forgotten_when_they_have_ended(self):
        windows = [Window(self, n) for n in (1, 2, 3)]
        for n, window in enumerate(windows):
            window.says("no name")
            window.run("join", "none", "--here")
            if n == 0:
                window.clear(4)
            elif n == 1:
                window.close()
        noted = json.loads((self.dir / "home/.config/agent-bus/local.json").read_text())
        self.assertEqual(set(next(iter(noted.values()))["nameless"]), {sid(1), sid(3)})
        windows[2].log.write_text("damaged\n")
        self.assertIn("say who you are", windows[2].run("read")[1])

    def test_old_mail_rings_nobody_and_is_told_once(self):
        Window(self, 1).join("lead").close()
        self.mail("lead", "from last week")
        self.later(3 * 86400)
        window = Window(self, 3)
        self.later(700)
        self.assertEqual(window.got, [])
        self.mail("lead", "from today")
        self.assertEqual(["today" in text for text in window.got], [True])
        out, err = window.run("read")
        self.assertRegex(err, r"1 older message waits since \S+Z, for the chat before you: ask your user")
        self.assertIn("from last week", out)

    def test_a_name_that_nobody_has(self):
        """An answer could not reach it. A script in the agent's own shell may sign like this."""
        helper = Window(self, 1).join("helper")
        out, err = helper.run("send", "--to", "boss", "--from", "ci", "build green")
        self.assertIn("no agent 'ci' here: this goes out from helper", err)
        self.assertEqual([(m["from"], m["text"]) for m in self.inbox("boss")], [("helper", "(ci) build green")])
        self.ok("send", "--to", "boss", "--from", "ci", "from a shell that nobody knows")
        self.assertEqual(self.inbox("boss")[-1]["from"], "ci")

    def test_a_script_in_the_agents_own_shell_reaches_that_agent(self):
        """The agent did not say it, so it hears of it like everybody else. What it says itself it is not told."""
        helper = Window(self, 1).join("helper")
        for name in ("boss", "helper"):
            self.ok("join", name, "--group", "shop")
        helper.run("subscribe", "topic:build")
        for task, sender, heard in (("T1", "helper", 0), ("T2", "ci", 1)):
            for command in (["send", "--to", "shop", "build red"], ["publish", "topic:build", "red"], ["ask", "--to", "helper", "build again?"],
                            ["task", "add", "--owner", "helper", "--pri", "P1", "cure it"], ["task", "update", task, "--status", "done"]):
                with self.subTest(sender=sender, command=command):
                    before = len(self.inbox("helper"))
                    self.run_bus(*command, env={"CLAUDE_CODE_SESSION_ID": sid(1), "AGENT_BUS_NAME": sender}, may_fail=command[0] == "ask")  # it cannot ask itself
                    self.assertEqual(["(ci) " in m["text"] for m in self.inbox("helper")[before:]], [True] * heard)


class Codex(Shop):
    """A Codex chat has no process of its own: it is open while somebody writes its log."""

    def test_mail_wakes_the_next_chat_of_the_folder(self):
        old = self.chat(1)
        self.ok("join", "codex", "--codex", old)
        self.leave(old)
        self.chat(2, "/work/other")
        self.chat(3, thread_source="subagent")
        new = self.chat(4)
        self.ok("join", "none", "--codex", self.chat(5))
        self.assertNotRegex(self.ok("who"), "(?m)^none")
        self.mail("codex", "a question")
        self.assertEqual(self.threads(), [new])

    def test_a_chat_that_is_open_keeps_its_name(self):
        old = self.chat(1)
        self.ok("join", "codex", "--codex", old)
        self.chat(2)
        self.mail("codex", "a question")
        self.assertEqual(self.threads(), [old])

    def test_codex_writes_first_from_its_sandbox(self):
        """It may not note a name, reach a session or see a process. Its trusted hook runs outside, after the same command, and does it."""
        def refused(*_):
            raise PermissionError(1, "Operation not permitted")

        old = self.chat(1)
        self.ok("join", "codex", "--codex", old)
        Window(self, 1).join("claude").close()
        self.leave(old)
        new, window = self.chat(2), Window(self, 3)
        noted = self.dir / "home/.config/agent-bus"
        for path in (*noted.iterdir(), noted):
            path.chmod(0o500 if path.is_dir() else 0o400)
        ps, self.world.programs["ps"] = self.world.programs["ps"], refused
        self.world.sockets[window.about["messagingSocketPath"]] = refused
        said = self.run_bus("send", "--to", "claude", "--from", "codex", "a question", env={"CODEX_THREAD_ID": new})
        self.world.programs["ps"] = ps
        self.world.sockets[window.about["messagingSocketPath"]] = window.take
        for path in (noted, *noted.iterdir()):
            path.chmod(0o700 if path.is_dir() else 0o600)
        self.assertIn("run this outside the sandbox", said.stdout)
        self.assertEqual(window.got, [])
        self.ok("codex-hook", stdin=json.dumps({"hook_event_name": "PostToolUse", "session_id": new, "turn_id": "t", "tool_use_id": "c"}))
        self.assertRegex("".join(window.got), "^bus: 1 unread for claude from codex")


class SharedServer(SessionBus):
    def test_a_window_without_a_word_in_it_is_found_through_the_server(self):
        """It has no log yet. Codex' common server knows it, and where it was opened."""
        self.log.write_text(json.dumps({"type": "session_meta", "payload": {"cwd": SHOP}}) + "\n")
        new = f"ffffffff-ffff-7{CODEX[1:4]}-8{CODEX[1:4]}-{CODEX[:8]}2222"  # its time is after any other
        self.bus.update(writers=lambda path: [], codex_link=lambda: contextlib.nullcontext(), ring_live=Mock(return_value="rung"),
                        window_chats=lambda call: {new.replace("f", "e"): {"cwd": "/work/other"}, new: {"cwd": SHOP}})
        self.command("send", "--from", "a", "--to", "b", "a question")
        self.assertEqual(self.bus["ring_live"].call_args.args[:2], ("b", new))
