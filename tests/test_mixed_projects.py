"""Two projects got onto one bus before each had its own. Who works together, only their user knows."""
import contextlib
import fcntl
import itertools
import json
import os
import re
import shlex
import shutil
from unittest.mock import patch

from harness import agent
from test_name_back import STARTED, Window, sid
from test_two_projects import Projects

ASKED = r"(?s)blog and shop share this bus from before.*Ask your user"


class Killed(BaseException):
    """The command ends here, whatever it was doing."""


class MixedProjects(Projects):
    def stamp(self):
        return self.world.time.strftime("%Y-%m-%dT%H:%M:%SZ", self.world.time.gmtime(self.now))

    def ran(self, chat, command, printed, code=0, takes=1, meanwhile=lambda: None):
        """What a chat's log shows of a command: Claude Code asks for it in one row and has its result in another, Codex writes one at its end."""
        if isinstance(chat, Window):
            call = f"call{self.now}"
            chat.write({"type": "assistant", "cwd": chat.folder, "timestamp": self.stamp(), "message": {"id": call, "role": "assistant", "content": [
                {"type": "tool_use", "id": call, "name": "Bash", "input": {"command": command}}]}})
        self.later(takes / 2)
        meanwhile()
        self.later(takes / 2)
        if isinstance(chat, Window):
            chat.write({"type": "user", "cwd": chat.folder, "timestamp": self.stamp(), "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": call, "is_error": bool(code), "content": printed}]}})
        else:
            with open(next(self.dir.glob(f"home/.codex/sessions/*/*/*/*{chat}.jsonl")), "a") as f:
                f.write(json.dumps({"timestamp": self.stamp(), "type": "event_msg", "payload": {"type": "item_completed", "item": {
                    "type": "CommandExecution", "command": ["/bin/zsh", "-lc", command], "aggregated_output": printed, "exit_code": code}}}) + "\n")
        self.later(1)

    def before(self, groups=None, joined=True, **where):
        """The one bus of the version before: every agent with its open window and nothing noted of its project."""
        windows, chats = {}, {}
        for n, (name, folder) in enumerate(where.items(), 1):
            if name.startswith("codex"):
                chats[name] = windows[name] = self.chat(n, str(folder))
            elif folder:
                windows[name] = Window(self, n, str(folder))
                windows[name].says("hello")
            if joined and name in windows:
                self.ran(windows[name], f"agent-bus join {name} --here", f"{name} joined: no pane, so no bells")
        self.today(*where)
        if groups:
            config = json.loads((self.bus / "config.json").read_text())
            (self.bus / "config.json").write_text(json.dumps({**config, "groups": groups}))
        self.noted(here={name: sid(w.chat) for name, w in windows.items() if name not in chats}, codex=chats,
                   process={name: [sid(w.chat), w.process.pid, STARTED] for name, w in windows.items() if name not in chats})
        return windows

    def words(self, said):
        """The commands that are shown, each as it stands in its line."""
        self.assertRegex(said, ASKED)
        return {line.split()[-1]: shlex.split(line)[1:] for line in said.splitlines() if re.search(r" --bus (own|shared)$", line)}

    def flat(self, said):
        """Each thing stands in a line of its own. Here they are one behind the other."""
        return said.replace(":\n  ", ": ").replace("\n  ", "; ")

    def letters(self, name, folder):
        return re.findall(r"^#\d+ .*?: (.*)$", self.ok("read", "--keep", "--me", name, cwd=folder), re.M)

    def tasks(self, folder):
        return sorted(re.findall(r"^ *T\d+ P\d +(\w+) +\w+ +(\w+)", self.ok("task", "list", cwd=folder), re.M))

    def test_it_is_asked_wherever_the_projects_meet(self):
        """Nobody ever has to write across for it. Nothing goes across, however often it is tried, until the user has said the word."""
        w = self.before({"team": ["coder", "builder"]}, lead=self.shop, coder=self.shop, builder=self.blog)
        w["builder"].run("task", "add", "--owner", "builder", "--pri", "P1", "--files", "blog/src/cart.py", "blogs")
        lead = w["lead"]
        lead.run("send", "--to", "path:blog/src/cart.py", "may I?")  # it names the other repository, so it is meant so
        self.assertEqual(len(w["builder"].got), 1)
        del w["builder"].got[:]
        for command in (["send", "--to", "builder", "hello"], ["send", "--to", "coder,builder", "hello"], ["ask", "--to", "builder", "well?"],
                        ["task", "add", "--owner", "builder", "--pri", "P1", "shops"]) * 2:
            with self.subTest(command):
                self.assertRegex(lead.run(*command)[1], r"^builder is blog's, so nothing was done")
                self.words(lead.run(*command)[1])
        for to in ("all", "team"):
            out, err = lead.run("send", "--to", to, f"for {to}")
            self.assertRegex(err, rf"^{to} means your own project here, so builder did not get this")
            self.words(err)
        self.assertEqual((w["builder"].got, len(w["coder"].got)), ([], 2))
        for command in ("board",), ("task", "list"), ("who",):
            out = lead.run(*command)[0]
            self.assertIn("builder", out)
            self.assertEqual(self.words(out)["shared"], shlex.split(out.splitlines()[-1])[1:])  # the question is the last that is read
        self.run_bus("send", "--to", "builder@blog", "on purpose", env={"CLAUDE_CODE_SESSION_ID": sid(lead.chat)}, cwd=self.shop)
        self.later()
        self.assertRegex("".join(w["builder"].got), "from agent lead@shop .*: on purpose")
        w["builder"].run("send", "--to", "lead@shop", "an answer")
        self.assertRegex(lead.got[-1], "from agent builder@blog .*: an answer")
        lead.run(*self.words(lead.run("board")[0])["shared"])
        w["builder"].run("send", "--to", "all", "one team")
        self.assertIn("one team", lead.got[-1])
        self.assertNotRegex(lead.run("board")[0] + lead.run("join", "lead", "--here")[0], ASKED)

    def half_mixed(self):
        """claude is blog's by now, codex still shop's, and shop's claude window has no name. What it wrote before that is shop's all the same."""
        early = self.world.time.strftime("%Y-%m-%dT%H:%M:%SZ", self.world.time.gmtime(self.now - 3600))
        w = self.before({"team": ["claude", "codex"]}, claude=self.blog, codex=self.shop, builder=self.blog, bot="")
        old = Window(self, 8, str(self.shop))
        old.says("hello")
        self.assertEqual(self.run_bus("who", cwd=self.home).returncode, 0)
        late = self.world.time.strftime("%Y-%m-%dT%H:%M:%SZ", self.world.time.gmtime(self.now))
        rows = {"claude": [("codex", "shops letter"), ("builder", "blogs letter"), ("bot", "whose letter")], "codex": [("claude", "blogs reply"), ("bot", "to codex"), ("claude", "from before")],
                "builder": [("codex", "to builder before")]}
        for name, letters in rows.items():
            (self.bus / name).mkdir()
            seen = {"ts": late, "from": "codex", "to": name, "text": "an old one"}
            (self.bus / name / "inbox.jsonl").write_text("".join(json.dumps(r) + "\n" for r in [seen, *(
                {**seen, "from": a, "text": t, "ts": early if "before" in t else late} for a, t in letters)]))
            (self.bus / name / "cursor").write_text("1")
        made = [("claude", "codex", "shops"), ("claude", "builder", "blogs"), ("claude", "bot", "whose"), ("codex", "codex", "own"), ("codex", "claude", "reply"),
                ("codex", "claude", "before"), ("codex", "claude", "begun")]
        tasks = {f"T{n}": {"id": f"T{n}", "pri": "P1", "owner": owner, "title": title, "status": "open", "pr": "", "by": by, "notes": [],
                           "created": early if title == "before" else late, "updated": late} for n, (owner, by, title) in enumerate(made, 1)}
        tasks["T4"].update(status="blocked", waiting=True, after=["T2"])  # behind one that stays
        tasks["T7"].update(status="doing", notes=[{"ts": late, "by": "codex", "text": "open -> doing"}])  # whoever gave it, codex is at it
        (self.bus / "board.json").write_text(json.dumps({"next": 8, "tasks": tasks, "subs": {"topic:x": {"who": ["claude", "codex"]}}}))
        questions = {f"Q{n}": {"id": f"Q{n}", "from": by, "to": to, "text": by, "short": "", "pane": None, "dialog": None, "state": "raised", "answer": "",
                               "created": late, "updated": late, "told": self.now, "times": 1}
                     for n, (by, to) in enumerate((("codex", "claude"), ("builder", "claude")), 1)}
        (self.home / ".config/agent-bus/questions.json").write_text(json.dumps({str(self.bus): questions}))
        return w, old

    def apart(self, w, old, letters=("shops letter",)):
        """Each has what is its own, once; shop's old window has its name back with the next plain join."""
        self.assertRegex(old.run("join", "claude", "--here")[0], "claude (joined|is updated)")
        self.assertEqual((self.letters("claude", self.shop), self.letters("codex", self.shop)), ([*letters], ["to codex", "from before"]))
        self.assertEqual((self.letters("claude", self.blog), self.letters("codex", self.blog)), (["blogs letter", "whose letter"], ["blogs reply"]))
        self.assertEqual(self.tasks(self.shop), [("claude", "shops"), ("codex", "before"), ("codex", "begun"), ("codex", "own")])
        self.assertEqual(self.tasks(self.blog), [("claude", "blogs"), ("claude", "whose"), ("codex", "reply")])
        self.assertRegex(self.ok("task", "show", "T4", cwd=self.shop), r"codex +open ")
        for folder, asker in ((self.shop, "codex"), (self.blog, "builder")):
            self.assertEqual(re.findall(r"Q\d (\w+) -> claude", self.ok("question", cwd=folder)), [asker])
            self.assertNotRegex(self.ok("board", cwd=folder), ASKED)
            self.assertIn("topic:x", (next(self.bus.glob("@shop-*")) if folder == self.shop else self.bus).joinpath("board.json").read_text())
        self.assertNotIn("nobody has the name", self.by(w["codex"], "send", "--to", "claude,team", "ours"))
        self.assertEqual((len(old.got), w["claude"].got), (1, []))
        w["claude"].run("send", "--to", "codex", "theirs")
        self.assertNotIn("theirs", self.letters("codex", self.shop))
        self.assertIn("asked Q3", self.by(w["codex"], "ask", "--to", "claude", "a number that letters on neither side have"))

    def test_each_project_by_itself(self):
        """The word is said by shop's codex, or in the window that is refused its name."""
        for said_by in ("codex", "the old window"):
            with self.subTest(said_by):
                self.setUp()
                w, old = self.half_mixed()
                if said_by == "codex":
                    said = self.by(w["codex"], *self.words(self.by(w["codex"], "send", "--to", "claude", "for shop"))["own"])
                else:
                    refused = old.run("join", "claude", "--here")[1]
                    self.assertIn("claude is taken", refused)
                    said = "".join(old.run(*self.words(refused)["own"]))
                said = self.flat(said)
                self.assertRegex(said, r"Nobody can tell whose claude is meant in these, so they stay with the one who has them: letter of bot: whose letter; T3 whose\n")
                self.assertRegex(said, r"Nobody can tell which project wrote these to builder, .*: letter of codex: to builder before\n")
                paste = r'Ask your user to paste this into its window in \S+/code/%s, or into a new one there: Run "\S*agent-bus join %s --here"'
                waits = "In shop nobody has the name claude yet, and these wait for it: letter of codex: shops letter; T1 shops; Q1 codex\n"
                self.assertEqual(waits in said, said_by == "codex", "where it is said by that window, it has the name now")
                self.assertRegex(said, "On the bus from before nobody has the name codex yet, and these wait for it: letter of claude: blogs reply; T5 reply\n"
                                 + paste % ("blog", "codex"))
                if said_by == "codex":
                    self.assertRegex(said, waits + paste % ("shop", "claude"))
                    self.assertRegex(self.by(w["codex"], "send", "--to", "claude", "shops letter"), "sent #.*nobody has the name claude yet. " + paste % ("shop", "claude"))
                self.assertIn("bot stays", said)
                self.assertLess(said.rindex("Ask your user"), said.index("Nobody can tell"))  # what is to be done stands above a list that may be long
                self.apart(w, old, ["shops letter"] * (2 if said_by == "codex" else 1))
                self.ok("join", "codex", cwd=self.blog)  # a script's name: it has no window, and wants none
                self.assertIn("no pane configured", w["claude"].run("send", "--to", "codex", "to a script")[0])

    def test_a_strange_line_does_not_stop_it(self):
        """A damaged one stays where it is, and a letter that another program wrote goes with its project like any other."""
        strange = {"ts": "soon", "from": "codex", "to": "claude", "text": "strange", "topic": ["a"]}
        for line, kept in ("[" * 100000,) * 2, ("{\"ts",) * 2, (json.dumps(strange), '"strange"'):
            with self.subTest(line[:40]):
                self.setUp()
                w, old = self.half_mixed()
                with open(self.bus / "claude/inbox.jsonl", "a") as f:
                    f.write(line + "\n")
                self.by(w["codex"], "join", "codex", "--here", "--bus", "own")
                self.assertNotIn("leaving", (self.bus / "config.json").read_text())
                self.assertIn(kept, "".join(path.read_text() for path in self.bus.rglob("claude/inbox.jsonl")))
                for folder in self.shop, self.blog:
                    self.ok("board", cwd=folder)

    def test_one_team_said_in_the_window_that_is_refused(self):
        """The word counts, though the name stays with the one who has it."""
        w, old = self.half_mixed()
        self.assertIn("claude is taken", old.run(*self.words(old.run("join", "claude", "--here")[1])["shared"])[1])
        self.by(w["codex"], "send", "--to", "claude", "one team")
        self.assertIn("one team", "".join(w["claude"].got))

    def test_stopped_after_each_step(self):
        """Whoever runs agent-bus next brings the move to its end."""
        for step in range(60):
            with self.subTest(step=step):
                self.setUp()
                w, old = self.half_mixed()
                steps, ended = [step], []

                def one(real):
                    def run(*args, **kw):
                        if steps[0] == 0 and not ended:
                            ended.append(1)
                            raise Killed
                        steps[0] -= 1
                        return real(*args, **kw)
                    return run

                with patch("os.replace", one(os.replace)), patch("os.rename", one(os.rename)):
                    try:
                        self.by(w["codex"], "join", "codex", "--here", "--bus", "own", may_fail=True)
                    except Killed:
                        pass
                if not ended:
                    break
                w["builder"].run("peek")
                if not [*self.bus.glob("@shop-*/config.json")]:  # not begun yet
                    self.by(w["codex"], "join", "codex", "--here", "--bus", "own")
                self.assertTrue(json.loads((self.bus / "config.json").read_text())["agents"]["codex"].get("no_window"))
                self.apart(w, old)
        self.assertGreater(step, 9)

    def test_a_name_that_a_version_before_gave(self):
        """That one did not note when. blog's windows are open since the morning, and in them a join got the names later: the log shows when it said
        so, also when the person allowed it hours later, or when the window has been cleared or opened again since. What the names had said until
        then stays with coder. Where the log shows no such join, nobody can tell, and that is said."""
        for how in "in the log", "allowed late", "for the second time", "cleared", "opened again", "given up", "a pane", "not in the log":
            with self.subTest(how):
                self.setUp()
                w = self.before(claude=self.blog, codex=self.blog, coder=self.shop, joined=how == "for the second time")
                rows, late = [], how == "allowed late"
                write = lambda text, *names: rows.extend({"ts": self.stamp(), "from": name, "to": "coder", "text": f"{text} of {name}"} for name in names)
                self.later()
                write("morning", "claude", "codex")
                self.later()
                for name in "claude", "codex":
                    self.ran(w[name], f"agent-bus join {name} --here | tail", f"{name} is taken: an open window of Claude Code has it")  # and the shell ends well
                    self.ran(w[name], "agent-bus join helper --here", "helper joined: no pane, so no bells")  # its name until then
                    if how != "not in the log":
                        self.ran(w[name], f"ME={name}; agent-bus join $ME --here", f"{name} is updated: no pane, so no bells", takes=3600 if late else 1,
                                 meanwhile=lambda: write("meanwhile", *["claude"] * (late and name == "claude")))
                self.later()
                write("noon", "claude", "codex")
                self.later()
                local = lambda: json.loads((self.home / ".config/agent-bus/local.json").read_text())[str(self.bus)]
                if how == "cleared":  # and that version had given the name to each new chat
                    w["claude"].clear(7)
                    w["claude"].clear(8)
                    self.noted(**{**local(), "here": {**local()["here"], "claude": sid(8)}, "process": {}, "back": {"claude": {"before": sid(7), "opened": self.stamp()}}})
                elif how == "opened again":
                    w["claude"].close()
                    self.later(60)
                    w["claude"] = Window(self, 7, str(self.blog))
                    w["claude"].says("hello")
                    self.assertIn("claude", w["claude"].run("read")[0])
                elif how in ("given up", "a pane"):  # the chat had taken another name, or never had one
                    w["claude"].run("read")
                    self.noted(**{**local(), "here": {name: chat for name, chat in local()["here"].items() if name != "claude"}})
                    if how == "a pane":
                        config = json.loads((self.bus / "config.json").read_text())
                        config["agents"]["claude"]["pane"] = "w1:p5"
                        (self.bus / "config.json").write_text(json.dumps(config))
                elif how == "not in the log":  # that says no more than that the name, whoever has it, is in a group now
                    for name in "claude", "codex":
                        self.ran(w[name], f"agent-bus join {name} --group web", f"{name} is updated: bells go to its session")
                    for row in rows[2:]:
                        row["ts"] = self.stamp()
                (self.bus / "coder").mkdir()
                (self.bus / "coder/inbox.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
                said = self.flat(w["coder"].run("join", "coder", "--here", "--bus", "own")[1])
                stay = [row["text"] for row in rows if "noon" not in row["text"] or how == "not in the log" or how in ("given up", "a pane") and row["from"] == "claude"]
                self.assertEqual(self.letters("coder", self.shop), stay)
                self.assertIn(f", so they stay with the one who has them: letter of claude: {stay[0]}", said)

    def test_a_name_that_goes_to_another_project(self):
        """Each task says in which project it was written, so it does not matter how the name moved, nor what a log shows of that."""
        for kind, then in itertools.product(("claude", "codex"), ("goes on", "gives it up", "it is the same window")):
            if (kind, then) == ("codex", "it is the same window"):  # there each folder has its own chats
                continue
            with self.subTest(kind, then=then):
                self.setUp()
                w = self.before(claude=self.shop, codex=self.shop, coder=self.shop, builder=self.blog)
                chat = Window(self, 7, str(self.blog)) if kind == "claude" else self.chat(7, str(self.blog))
                run = {w["claude"]: w["claude"].run, chat: chat.run if kind == "claude" else lambda *args: self.by(chat, *args), w["codex"]: lambda *args: self.by(w["codex"], *args)}
                task = lambda who, title: self.assertRegex("".join(run[who]("task", "add", "--owner", "coder", "--pri", "P1", title)), "added +T")
                task(w[kind], "shops")
                w["builder"].run("join", "builder", "--here", "--bus", "shared")
                if then == "it is the same window":
                    chat = w["claude"]
                    chat.folder = str(self.blog)
                    chat.clear(8)
                    chat.run("join", "claude", "--here")
                elif kind == "claude":
                    chat.says("hello")
                    self.assertIn("claude is taken", chat.run("join", "claude", "--here")[1])
                    w["claude"].close()
                    chat.run("join", "claude", "--here", "--bus", "shared")
                else:
                    self.ok("join", "codex", "--codex", chat, "--take", cwd=self.blog)
                task(chat, "blogs")
                if then == "gives it up":
                    run[chat]("join", "other", "--here")
                w["coder"].run("join", "coder", "--here", "--bus", "own")
                self.assertEqual((self.tasks(self.shop), self.tasks(self.blog)), ([("coder", "shops")], [("coder", "blogs")]))

    def test_each_thing_says_in_which_project_it_was_written(self):
        """A letter, a task and its notice, a question, from a worktree that is gone by then; and who is at a task keeps it. A chat that was opened at
        home stands in no project, a third project says nothing about these two, and a script that signs for one project in the folder of another
        says nothing sure: that is listed."""
        self.git(self.shop, "init")
        self.git(self.shop, "commit", "--allow-empty", "-m", "first")
        self.git(self.shop, "worktree", "add", "--detach", str(self.home / "elsewhere/login"))
        w = self.before(codex=self.home / "elsewhere/login", coder=self.shop, builder=self.blog, joined=False)
        home = self.chat(9, str(self.home))
        self.assertIn("boss joined", self.by(home, "join", "boss", "--here", "--bus", "blog"))
        self.ok("join", "robot", cwd=self.shop)
        w["builder"].run("join", "builder", "--here", "--bus", "shared")
        for args in ("send", "--to", "builder", "--no-bell", "a letter"), ("task", "add", "--owner", "builder", "--pri", "P1", "review"), ("ask", "--to", "builder", "well?"), (
                "task", "add", "--owner", "builder", "--pri", "P1", "begun"):
            self.by(w["codex"], *args)
        w["builder"].run("task", "update", "T2", "--status", "doing")
        self.by(home, "send", "--to", "builder", "--no-bell", "from home")
        self.ok("send", "--from", "robot", "--to", "builder", "--no-bell", "from a script", cwd=self.blog)
        shutil.rmtree(self.home / "elsewhere/login")
        for name in "coder", "builder":
            self.ok("send", "--from", "visitor", "--to", name, "--no-bell", "from a third", cwd=self.folder("code/lab"))
        said = self.flat(w["coder"].run("join", "coder", "--here", "--bus", "own")[1])
        self.assertEqual((self.tasks(self.shop), self.tasks(self.blog)), ([("builder", "review")], [("builder", "begun")]))
        self.assertRegex("; ".join(self.letters("builder", self.shop)), "a letter; new task T1 .*review; question Q1 ")
        self.assertEqual((self.letters("coder", self.shop), self.letters("builder", self.blog)[-3:]), (["from a third"], ["from home", "from a script", "from a third"]))
        self.assertRegex(self.ok("question", cwd=self.shop), "Q1 codex -> builder")
        self.assertRegex(said, "so they stay with the one who has them: .*letter of robot: from a script; letter of visitor: from a third; letter of boss: from home\n")

    def test_a_project_whose_folder_was_renamed(self):
        """What it wrote before does not count as blog's because one of its own agents was not opened again and is still noted in the old folder.
        That folder is gone, so it says nothing: a thing goes with who has it. Each one is named, however many they are, also what a person typed;
        what an agent has from its own side stands last."""
        for leaves in "coder", "builder":
            with self.subTest(leaves):
                self.setUp()
                w = self.before(codex=self.shop, coder=self.shop, builder=self.blog, joined=False)
                w["builder"].run("join", "builder", "--here", "--bus", "shared")
                for by, to in ("coder", "coder"), ("codex", "coder"), ("coder", "codex"), ("coder", "builder"):
                    args = "task", "add", "--owner", to, "--pri", "P1", f"{by}s"
                    self.by(w[by], *args) if by == "codex" else w[by].run(*args)
                for n in range(12):
                    w["coder"].run("task", "add", "--owner", "coder", "--pri", "P1", f"more{n}")
                self.by(w["codex"], "send", "--to", "coder", "--no-bell", "a letter")
                self.typed("send", "--to", "builder", "--no-bell", "by hand", cwd=self.shop)
                there = self.shop.rename(self.shop.with_name("shop2"))
                new = Window(self, 8, str(there))
                new.says("hello")
                new.run("join", "coder", "--here", "--take", "--bus", "shop")
                said = (new if leaves == "coder" else w["builder"]).run("join", leaves, "--here", "--bus", "own")[1]
                shops, others = [("coder", "coders"), ("coder", "codexs"), *[("coder", f"more{n}") for n in sorted(range(12), key=str)]], [("builder", "coders")]
                self.assertEqual((self.tasks(there), self.tasks(self.blog)), (shops, [*others, ("codex", "coders")]) if leaves == "coder" else ([*shops, ("codex", "coders")], others))
                self.assertIn("a letter", self.letters("coder", there))
                lists = dict(re.findall(r"Nobody can tell .*?(builder|codex|coder)\b.*:((?:\n  .*)+)", said))
                named = {name: re.findall(r"^  (?:T\d+ |letter of )(.*)$", its, re.M) for name, its in lists.items()}
                self.assertEqual((named["builder"], named["codex"]), (["you: by hand", "coders"], ["coder: new task T3 P1 for you: coders", "coders"]))
                self.assertEqual(sorted(named["coder"]), sorted(["codex: a letter", "coders", "codexs", *[f"more{n}" for n in range(12)]]))
                if leaves == "coder":
                    self.assertEqual(named["coder"][:3], ["codex: a letter", "codexs", "coders"])

    def test_a_link_where_the_project_was(self):
        """It says where the project is now. So who is still noted in the old folder goes along, and so does what was written there."""
        w = self.before(codex=self.shop, coder=self.shop, builder=self.blog, joined=False)
        w["builder"].run("join", "builder", "--here", "--bus", "shared")
        for by, to in ("codex", "codex"), ("codex", "builder"), ("builder", "codex"):
            args = "task", "add", "--owner", to, "--pri", "P1", f"{by}s"
            self.by(w[by], *args) if by == "codex" else w[by].run(*args)
        w["coder"].run("read")
        there = self.shop.rename(self.folder("work") / "shop")
        self.shop.symlink_to(there)
        new = Window(self, 8, str(there))
        new.says("hello")
        new.run("join", "coder", "--here", "--take")
        said = new.run("join", "coder", "--here", "--bus", "own")[1]
        self.assertRegex(said, "^shop has a bus of its own now, with coder, codex, ")
        self.assertEqual((self.tasks(there), self.tasks(self.blog)), ([("builder", "codexs"), ("codex", "codexs")], [("codex", "builders")]))

    def test_a_codex_chat_without_a_log_in_the_folder_of_the_other_project(self):
        """Nothing says where it was opened: what it writes there is not blog's for that. It stays with who has it, and is named."""
        w = self.before(codex=self.shop, coder=self.shop, builder=self.blog, joined=False)
        w["builder"].run("join", "builder", "--here", "--bus", "shared")
        self.by(w["codex"], "read")
        next(self.dir.glob(f"home/.codex/sessions/*/*/*/*{w['codex']}.jsonl")).unlink()
        self.by(w["codex"], "send", "--to", "coder", "--no-bell", "from there", cwd=self.blog)
        self.by(w["codex"], "send", "--to", "coder", "--no-bell", "from here", cwd=self.shop)
        rows = [json.loads(line) for line in (self.bus / "coder/inbox.jsonl").read_text().splitlines()]
        self.assertEqual([(r["text"], "project" in r) for r in rows if r["from"] == "codex"], [("from there", False), ("from here", True)])
        w["coder"].run("join", "coder", "--here", "--bus", "own")
        self.assertEqual(self.letters("coder", self.shop)[-2:], ["from there", "from here"])

    def test_a_letter_that_the_pinger_hands_over(self):
        """An agent does not answer, so its lead gets its mail: the letter still says in which project it was written."""
        w = self.before({"g": ["codexa"]}, codexa=self.shop, codexboss=self.shop, codexbuilder=self.blog)
        self.by(w["codexbuilder"], "join", "codexbuilder", "--here", "--bus", "shared")
        self.assertIn("leads", self.by(w["codexboss"], "join", "codexboss", "--here", "--leads", "g"))
        self.by(w["codexa"], "join", "codexa", "--here", "--pane", "w1:p1")
        self.state["agents"] = [agent("codexa", "w1:p1", agent="codex", cwd=str(self.shop), agent_session={"agent": "codex", "kind": "id", "value": w["codexa"]})]
        (self.dir / "state.json").write_text(json.dumps(self.state))
        self.by(w["codexbuilder"], "send", "--to", "codexa@shop", "--no-bell", "a letter")
        with open(next(self.dir.glob(f"home/.codex/sessions/*/*/*/*{w['codexa']}.jsonl")), "a") as log:
            for row in ({"type": "event_msg", "payload": {"type": "task_started", "turn_id": "5"}}, {"type": "response_item", "payload": {"type": "message", "role": "user"}},
                        {"type": "event_msg", "payload": {"type": "task_complete", "turn_id": "5", "error": {"message": "no", "codex_error_info": "x"}}}):
                log.write(json.dumps({"timestamp": self.stamp(), **row}) + "\n")
        for passed in 700, 60, 60:
            self.later(passed)
            self.ok("ping", "--to", "codexa", cwd=self.home)
        first, handed = ([row for row in map(json.loads, (self.bus / name / "inbox.jsonl").read_text().splitlines()) if "a letter" in row["text"]] for name in ("codexa", "codexboss"))
        self.assertEqual([len(first), len(handed)], [1, 1])
        self.assertEqual((handed[0]["from"], handed[0].get("project")), ("codexbuilder", first[0]["project"]))

    def test_a_name_of_whom_nobody_knows_the_project(self):
        """Its chat has taken another name. It stays, and the command names what lies there and what it wrote to those who went."""
        w = self.before(codex=self.blog, coder=self.shop, claude="")
        for to, by, text in ("claude", "coder", "for claude"), ("coder", "claude", "from claude"), ("codex", "claude", "to blog"):
            (self.bus / to).mkdir()
            (self.bus / to / "inbox.jsonl").write_text(json.dumps({"ts": self.stamp(), "from": by, "to": to, "text": text}) + "\n")
        (self.bus / "board.json").write_text(json.dumps({"next": 2, "tasks": {"T1": {
            "id": "T1", "pri": "P1", "owner": "claude", "title": "review", "status": "open", "pr": "", "by": "coder", "notes": [], "created": self.stamp(), "updated": self.stamp()}}}))
        said = self.flat(w["coder"].run("join", "coder", "--here", "--bus", "own")[1])
        self.assertIn("claude stays: nobody knows whose it is. There lie: letter of coder: for claude; T1 review\n", said)
        for name, text in ("coder", "from claude"), ("codex", "to blog"):
            self.assertIn(f"which project wrote these to {name}, so they stay with the one who has them: letter of claude: {text}\n", said)

    def test_what_a_name_did_before_it_came_to_this_project(self):
        """blog's claude has the name since noon. The one before was shop's and is at a task: a note that somebody adds later does not make it blog's.
        What it gave to builder stays there, and that is said."""
        w = self.before(coder=self.shop, builder=self.blog, claude=self.blog, joined=False)
        for name in "coder", "builder":
            self.ran(w[name], f"agent-bus join {name} --here", f"{name} joined: no pane, so no bells")
        morning = self.stamp()
        self.later()
        self.ran(w["claude"], "agent-bus join claude --here", "claude is updated: no pane, so no bells")
        self.later()
        task = {"pri": "P1", "pr": "", "created": morning, "updated": self.stamp()}
        (self.bus / "board.json").write_text(json.dumps({"next": 3, "tasks": {
            "T1": {**task, "id": "T1", "owner": "claude", "by": "coder", "title": "shops", "status": "doing", "notes": [
                {"ts": morning, "by": "claude", "text": "open -> doing"}, {"ts": self.stamp(), "by": "coder", "text": "hurry"}]},
            "T2": {**task, "id": "T2", "owner": "builder", "by": "claude", "title": "whose", "status": "open", "notes": []}}}))
        said = self.flat(w["coder"].run("join", "coder", "--here", "--bus", "own")[1])
        self.assertEqual((self.tasks(self.shop), self.tasks(self.blog)), ([("claude", "shops")], [("builder", "whose")]))
        self.assertIn("which project wrote these to builder, so they stay with the one who has them: T2 whose\n", said)

    def test_a_name_that_moves_on_to_a_pane_of_another_project(self):
        """It belongs there from then on, if Herdr says where the pane is. Who has a chat works where that was opened, whatever pane somebody notes."""
        self.state["agents"] = [agent("shell", "w1:p1", cwd=str(self.shop)), agent("shell2", "w1:p5", cwd=str(self.blog))]
        (self.dir / "state.json").write_text(json.dumps(self.state))
        w = self.before(coder=self.shop, builder=self.blog)
        w["builder"].run("join", "builder", "--here", "--bus", "shared")
        for name, pane, folder in ("tester", "w1:p1", self.shop), ("other", "w1:p5", self.blog):
            self.ok("join", name, "--pane", pane, cwd=folder)
            self.ok("join", name, "--pane", "none", cwd=folder)
        self.ok("join", "tester", "--pane", "w1:p5", cwd=self.shop)
        w["coder"].run("join", "builder", "--pane", "w1:p1")
        w["coder"].run("join", "other", "--pane", "w1:p9")  # Herdr does not know that one
        self.assertIn("shop has a bus of its own now, with coder, their mail", w["coder"].run("join", "coder", "--here", "--bus", "own")[1])

    def test_the_next_window_of_a_project(self):
        """In the morning a new window takes the name of the one that was closed, by a join. It is the same project's, so all that it said stays its own."""
        for program, first in itertools.product(("claude", "codex"), ("join", "read")):
            with self.subTest(program, first=first):
                self.setUp()
                w = self.before(**{program: self.shop, "builder": self.blog})
                w["builder"].run("join", "builder", "--here", "--bus", "shared")
                (w[program].run if program == "claude" else lambda *args: self.by(w[program], *args))("send", "--to", "builder", "--no-bell", "of yesterday")
                w[program].close() if program == "claude" else self.leave(w[program])
                self.later(3600)
                chat = Window(self, 7, str(self.shop)) if program == "claude" else self.chat(7, str(self.shop))
                run = chat.run if program == "claude" else lambda *args: self.by(chat, *args)
                if program == "claude":
                    chat.says("hello")
                if first == "read":
                    run("read")
                run("join", program, "--here")
                run("join", program, "--here", "--bus", "own")
                self.assertEqual((self.letters("builder", self.shop), self.letters("builder", self.blog)), (["of yesterday"], []))

    def test_a_broken_row(self):
        """Half of a row, as a full disk leaves it, and one that is cut within a letter. The move goes on, and both stay where they are. What
        cannot be read at all is said before anything has gone."""
        w, old = self.half_mixed()
        before = (self.bus / "config.json").read_text()
        (self.bus / "builder/cursor").write_text("\0")
        self.assertRegex(self.by(w["codex"], "join", "codex", "--here", "--bus", "own"), r"^Nothing was changed, for not all that lies open for builder can be read, in \S+/builder ")
        self.assertEqual((before, [*self.bus.glob("@*")]), ((self.bus / "config.json").read_text(), []))
        (self.bus / "builder/cursor").write_text("1")
        (self.bus / "bot").mkdir()
        (self.bus / "bot/inbox.jsonl").write_text("{}\n")
        (self.bus / "bot/cursor").write_text("\0")
        board = json.loads((self.bus / "board.json").read_text())
        board["tasks"].update(T8={"owner": "codex", "status": "open", "pri": "P1", "title": "of nobody", "notes": [], "updated": "x"}, T9=None)
        (self.bus / "board.json").write_text(json.dumps(board))
        (self.bus / "gone").mkdir()
        (self.bus / "gone/inbox.jsonl").write_text("\0")
        box = self.bus / "claude/inbox.jsonl"
        rows = box.read_bytes().splitlines(keepends=True)
        box.write_bytes(b'{"text": "caf\xc3\n' + b"".join(rows) + b'{"ts": "x\n')
        with open(self.bus / "codex/inbox.jsonl", "ab") as f:
            f.write(b'{"ts": "x\n')
        (self.bus / "claude/cursor").write_text("2")
        said = self.by(w["codex"], "join", "codex", "--here", "--bus", "own")
        self.assertIn("codex is updated", said)
        self.assertIn("bot stays: nobody knows whose it is. What lies there cannot be read.\n", said)
        new, = self.bus.glob("@shop-*")
        self.assertNotIn("leaving", json.loads((self.bus / "config.json").read_text()))
        self.assertIn("shops letter", (new / "claude/inbox.jsonl").read_text())
        self.assertEqual((box.read_bytes().count(b"caf\xc3\n"), box.read_bytes().count(b'{"ts": "x\n')), (1, 1))
        self.assertEqual({"T8", "T1"} - json.loads((new / "board.json").read_text())["tasks"].keys(), set())

    def test_the_person_and_their_questions(self):
        """What is meant for `you` goes along, and an answer never reaches an agent of the other project that asked under the same number."""
        w = self.before(lead=self.shop, claude=self.blog)
        (self.bus / "you").mkdir()
        (self.bus / "you/inbox.jsonl").write_text(json.dumps({"ts": self.stamp(), "from": "maria", "to": "you", "text": "whose?"}) + "\n")  # by a version before
        w["lead"].run("ask", "--to", "you", "which cart?")
        w["lead"].run("task", "add", "--owner", "you", "--pri", "P1", "try it")
        self.assertIn('which project wrote these to the bus name "you" (the person), so', w["lead"].run("join", "lead", "--here", "--bus", "own")[1])
        self.assertNotIn("into its window", "".join(w["lead"].run("send", "--to", "you", "I go on")))
        w["claude"].run("ask", "--to", "you", "which blog?")
        read = self.typed("read", cwd=self.home)
        for text in "which cart", "which blog", "for you: try it", "you            open    try it":
            self.assertEqual(read.count(text), 1, read)
        self.assertRegex(read, r"(?s)which blog.*\[shop\].*which cart.*try it")
        self.assertIn("is closed", self.typed("answer", "Q1", "the red one", cwd=self.blog, code=1))
        self.typed("answer", "Q1", "the red one", cwd=self.shop)
        self.assertEqual(("red one" in "".join(w["lead"].got), "red one" in "".join(w["claude"].got)), (True, False))

    def test_a_codex_window_that_only_reads(self):
        """It has never joined, and is rung all the same. Where it is another project's, the user hears what to paste into it."""
        w = self.before(coder=self.shop, builder=self.blog)
        self.ok("join", "helper", cwd=self.blog)
        chat = self.chat(7, str(self.blog))
        self.by(chat, "read", "--me", "helper", cwd=self.blog)
        self.ran(chat, "agent-bus read --me helper", "no unread for helper")
        w["builder"].run("join", "builder", "--here", "--bus", "shared")
        w["coder"].run("send", "--to", "helper", "from shop")
        self.assertRegex(w["coder"].run("join", "coder", "--here", "--bus", "own")[1], 'wait for it:\n  letter of coder: from shop\n.*Run "[^"]* join helper --here"')

    def test_a_word_that_has_nothing_to_say_here(self):
        """It is refused, and makes no bus. In a folder below, it is the word of the project above."""
        w = self.before(lead=self.shop, claude=self.blog)
        for folder, word in ((self.home, "own"), (self.folder("code/other"), "own"), (self.home, "shared")):
            self.assertRegex(self.typed("join", "lead", "--bus", word, cwd=folder, code=1), "Nothing was changed.*: blog, shop")
        self.assertEqual([*self.bus.glob("@*")], [])
        self.typed("join", "lead", "--bus", "own", cwd=self.folder("code/shop/docs"))
        self.assertEqual(len([*self.bus.glob("@shop-*")]), 1)
        self.assertIn("Nothing was changed", w["lead"].run("join", "lead", "--here", "--bus", "shared")[1])
        self.assertIn("lead is updated", w["lead"].run("join", "lead", "--here", "--bus", "own")[0])

    def test_a_letter_that_comes_while_a_move_hangs(self):
        """From a sandbox that cannot end the move. Its agent's folder has gone already."""
        w, old = self.half_mixed()
        real, count = os.rename, []
        with patch("os.rename", lambda *a, **kw: (count.append(1), real(*a, **kw), (_ for _ in ()).throw(Killed))):
            with contextlib.suppress(Killed):
                self.by(w["codex"], "join", "codex", "--here", "--bus", "own", may_fail=True)
        self.assertEqual(len(count), 1)
        (self.home / ".config/agent-bus/local.json.lock").chmod(0o400)
        self.run_bus("send", "--from", "bot", "--to", "codex", "meanwhile", cwd=self.shop)
        (self.home / ".config/agent-bus/local.json.lock").chmod(0o600)
        self.ok("who", cwd=self.blog)
        self.assertIn("meanwhile", self.letters("codex", self.shop))

    def test_a_project_in_a_folder_that_is_called_like_a_word(self):
        """It is shown with the folder above it, so the line that is offered means the project."""
        for word in ("own", "shared"):
            with self.subTest(word):
                self.setUp()
                self.claude(1, self.folder(f"code/{word}"), "lead")
                offered = re.search(r"join claude --here --bus \S+", Window(self, 2, str(self.shop)).run("join", "claude", "--here")[0])[0]
                third = Window(self, 3, str(self.blog))
                third.run(*shlex.split(offered))
                third.run("send", "--to", "lead", "hello")
                self.assertRegex(third.run("who")[0], r"(?s)claude .*\nlead ")

    def test_two_say_it_at_the_same_moment(self):
        """Two of one project, or of two projects: each project has one bus in the end, with all of its agents."""
        for second in ("shop", "blog"):
            with self.subTest(second):
                self.setUp()
                w = self.before(lead=self.shop, other=self.folder(f"code/{second}"), coder=self.shop, builder=self.blog, third=self.folder("code/third"))
                with open(self.bus / "config.lock", "w") as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    said = [self.begin("join", name, "--here", "--bus", "own", env={"CLAUDE_CODE_SESSION_ID": sid(w[name].chat)}) for name in ("lead", "other")]
                    self.later(1)
                for p in said:
                    p.communicate()
                    self.assertEqual(p.returncode, 0)
                found = {frozenset(json.loads(f.read_text())["agents"]) for f in self.bus.rglob("config.json")}
                self.assertEqual(found, {frozenset(("lead", "other", "coder")), frozenset(("builder", "third"))} if second == "shop"
                                 else {frozenset(("lead", "coder")), frozenset(("other", "builder")), frozenset(("third",))})

    def test_a_sandbox_that_may_not_move_them(self):
        """It says what to run outside. A move that stands open waits for the next one who is outside, and nothing has gone until then."""
        w, old = self.half_mixed()
        settings, before = self.home / ".config/agent-bus", (self.bus / "config.json").read_text()
        (settings / "local.json.lock").touch(0o400)
        said = self.by(w["codex"], "join", "codex", "--here", "--bus", "own")
        self.assertEqual((self.bus / "config.json").read_text(), before)
        (self.bus / "config.json").write_text(json.dumps({**json.loads(before), "leaving": {"to": "@shop-0123456789ab", "home": str(self.shop), "ours": ["codex"],
                                                                                            "theirs": ["claude", "builder"]}}))
        self.assertIn("to codex", self.by(w["codex"], "read", "--keep", "--me", "codex"))
        (self.bus / "config.json").write_text(before)
        (settings / "local.json.lock").chmod(0o600)
        self.ok(*shlex.split(re.search(r"join codex --codex .*", said)[0]), cwd=self.home)
        self.apart(w, old)

    def test_an_open_wait_and_a_late_bell(self):
        """They may be of the version before, so nothing is asked of them: the wait ends and has its agent start the next, the bell rings."""
        self.state["agents"] = [agent("tester", "w1:p1", cwd=str(self.shop))]
        (self.dir / "state.json").write_text(json.dumps(self.state))
        w = self.before(lead=self.shop, coder=self.shop, builder=self.blog)
        self.ok("join", "tester", "--pane", "w1:p1", cwd=self.shop)
        wait = lambda: self.begin("wait", "--me", "coder", env={"CLAUDE_CODE_SESSION_ID": sid(2)})
        first, screen = wait(), self.begin("now", "--watch", "30", cwd=self.shop)  # it only looks, and stops nobody
        for text in ("one", "two"):  # the second bell is a late one
            w["lead"].run("send", "--to", "tester", text)
        self.assertEqual(len(self.bells()), 1)
        move = self.begin("join", "lead", "--here", "--bus", "own", env={"CLAUDE_CODE_SESSION_ID": sid(1)})
        self.later()
        self.assertIsNotNone(move.poll(), "it waits for a command that only looks")
        self.assertIn("shop has a bus of its own now", move.communicate()[1])
        self.assertIsNotNone(first.poll())
        self.assertRegex(first.communicate()[0], "read --me coder , then start this wait again")
        self.assertIn("nobody waits for your mail now", w["coder"].run("read")[0])
        second = wait()
        self.later()
        self.assertIsNone(second.poll())
        w["coder"].about["messagingSocketPath"] = "/nowhere"
        w["coder"].save()
        w["lead"].run("send", "--to", "coder", "wake up")
        self.assertIn("1 unread for coder from lead", second.communicate()[0])
        self.later(700)
        self.assertEqual([call[3] for call in self.bells()], ["w1:p1"] * 2)

    def test_who_reads_the_letter_that_ends_a_wait(self):
        """Not the one who waited: they read on the new bus. shop's old window takes the name back here, and what it reads is true for it."""
        w = self.before(claude=self.blog, builder=self.blog, coder=self.shop)
        old = Window(self, 8, str(self.shop))
        old.says("hello")
        wait = self.begin("wait", "--me", "claude", env={"CLAUDE_CODE_SESSION_ID": sid(1)})
        self.later()
        w["claude"].run("join", "claude", "--here", "--bus", "own")
        self.later()
        self.assertIsNotNone(wait.poll())
        self.assertIn("no unread for claude", w["claude"].run("read")[0])
        old.run("join", "claude", "--here")
        self.assertRegex(old.run("read")[0], r"agent-bus: the claude of blog has gone to a bus of its own, .*If you are of another project, this is not for you\.")

    def test_a_group_with_nobody_of_that_project(self):
        """Somebody wrote into the old bus's settings whose it is. A letter to shop's part of the team still reaches nobody of blog."""
        w = self.before({"team": ["claude", "builder"]}, claude=self.blog, builder=self.blog, coder=self.shop)
        config = json.loads((self.bus / "config.json").read_text())
        (self.bus / "config.json").write_text(json.dumps({**config, "folder": str(self.shop)}))
        self.assertEqual(w["coder"].run("send", "--to", "team@shop", "for shops team"), ("", "nobody of shop is in team, so nothing was done\n"))
        self.assertEqual(w["claude"].got + w["builder"].got, [])

    def test_a_parked_task(self):
        """It goes along like an open one, and where nobody can tell whose it is, it is named."""
        w = self.before(coder=self.shop, builder=self.blog)
        task = {"pri": "P1", "status": "parked", "pr": "", "notes": [], "created": self.stamp(), "updated": self.stamp(), "parked": {"by": "coder", "until": "2030-01-01T00:00:00Z", "after": []}}
        (self.bus / "board.json").write_text(json.dumps({"next": 3, "tasks": {
            "T1": {**task, "id": "T1", "owner": "coder", "by": "coder", "title": "shops"}, "T2": {**task, "id": "T2", "owner": "builder", "by": "bot", "title": "whose"}}}))
        said = self.flat(w["coder"].run("join", "coder", "--here", "--bus", "own")[1])
        self.assertIn("which project wrote these to builder, so they stay with the one who has them: T2 whose", said)
        self.assertEqual([re.findall(r"^ *(T\d)", self.ok("task", "list", "--parked", cwd=folder), re.M) for folder in (self.shop, self.blog)], [["T1"], ["T2"]])

    def test_what_went_to_a_third_project(self):
        """The line that stays with whoever sent it goes with the project in which it was written, though one name wrote both."""
        w = self.before(coder=self.shop, builder=self.blog)
        Window(self, 9, str(self.folder("code/lab"))).join("other")
        for name in "coder", "builder":
            w[name].run("send", "--to", "other@lab", f"retry says {name}")
        (self.bus / "coder/sent.jsonl").write_text((self.bus / "coder/sent.jsonl").read_text() + (self.bus / "builder/sent.jsonl").read_text().replace('"from": "builder"', '"from": "coder"'))
        w["coder"].run("send", "--to", "builder@blog", "it lies on the same bus")
        self.assertIn("coder -> builder@blog: it lies", w["coder"].run("find", "lies")[0])
        self.ok("send", "--to", "other@lab", "--from", "deploy", "retry says a script", cwd=self.shop)
        w["coder"].run("join", "coder", "--here", "--bus", "own")
        self.assertEqual([sorted(re.findall(r"retry says \w+", self.typed("find", "says", cwd=folder))) for folder in (self.shop, self.blog)],
                         [["retry says a", "retry says coder"], ["retry says builder"] * 2])
        self.assertIn("coder -> builder@blog: it lies", self.typed("find", "lies", cwd=self.shop))

    def test_a_lead_who_moves_on_takes_the_name(self):
        """The window that had it hears that at once."""
        for before in ("claude", "codex"):
            with self.subTest(before):
                self.setUp()
                first = self.claude(1, self.shop, "lead") if before == "claude" else self.codex(1, self.shop, "lead")
                docs = Window(self, 2, str(self.folder("code/shop/docs") if before == "codex" else self.shop))
                said = docs.run("join", "lead", "--here")[1]
                take = next(line for line in said.splitlines() if line.endswith("--take"))
                self.assertIn("lead is updated", docs.run(*shlex.split(take)[1:])[0])
                told = first.got if before == "claude" else [call[-1] for call in self.queued()]
                self.assertIn("lead has moved on to another window", "".join(told))
                self.ok("send", "--from", "you", "--to", "lead", "hello", cwd=self.shop)
                self.later()
                self.assertEqual(len(docs.got), 1)

    def test_a_refused_join_changes_nothing(self):
        """Also where a sandbox hides who has the name, and where somebody took the agent out of the config by hand."""
        self.codex(1, self.shop)
        config, = self.bus.glob("@shop-*/config.json")
        docs, settings, noted = self.chat(2, str(self.folder("code/shop/docs"))), self.home / ".config/agent-bus", config.read_text()
        for file in ("local.json", "local.json.lock"):
            (settings / file).chmod(0)
        self.assertIn("Run this outside the sandbox", self.by(docs, "join", "codex", "--codex", docs))
        for file in ("local.json", "local.json.lock"):
            (settings / file).chmod(0o600)
        self.assertEqual(config.read_text(), noted)
        cut = json.loads(noted)
        cut["agents"] = {"other": cut["agents"]["codex"]}
        config.write_text(json.dumps(cut))
        self.assertIn("codex is taken", self.by(docs, "join", "codex", "--codex", docs))
        self.assertEqual(json.loads(config.read_text()), cut)

    def test_the_person_can_always_be_written_to(self):
        """A script may sign as them, and nobody has typed anything yet. The way to another project names who writes, where only the command says it."""
        shop = self.claude(1, self.shop)
        self.ok("send", "--from", "you", "--to", "claude", "say APPLE", cwd=self.shop)
        self.assertIn("sent #1 to you", shop.run("send", "--to", "you", "APPLE")[0])
        self.assertIn("APPLE", self.typed("read", cwd=self.shop))
        self.codex(2, self.blog)
        offered = self.run_bus("send", "--from", "maria", "--to", "codex", "hello", cwd=self.shop).stderr
        self.ok(*shlex.split(re.search(r"send --.*", offered)[0]), cwd=self.shop)

    def test_an_origin_that_comes_later(self):
        """git init today, GitHub tomorrow: a chat that has its name back notes it, and a clone made then is the same project."""
        self.git(self.shop, "init")
        first = self.claude(1, self.shop)
        self.git(self.shop, "remote", "add", "origin", "https://example.com/me/shop")
        first.close()
        again = Window(self, 2, str(self.shop))
        again.says("hello")
        again.run("peek")
        clone = self.folder("elsewhere/shop")
        self.git(clone, "init")
        self.git(clone, "remote", "add", "origin", "git@example.com:me/shop.git")
        self.claude(3, clone, "builder").run("send", "--to", "claude", "one project")
        self.assertIn("one project", "".join(again.got))
