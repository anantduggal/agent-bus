"""Two projects got onto one bus before each had its own. Who works together, only their user knows."""
import fcntl
import json
import os
import re
import shlex
from unittest.mock import patch

from harness import agent
from test_name_back import STARTED, Window, sid
from test_two_projects import Projects

ASKED = r"(?s)blog and shop share this bus from before.*Ask your user"


class Killed(BaseException):
    """The command ends here, whatever it was doing."""


class MixedProjects(Projects):
    def before(self, groups=None, **where):
        """The one bus of the version before: every agent with its open window and nothing noted of its project."""
        windows, chats = {}, {}
        for n, (name, folder) in enumerate(where.items(), 1):
            if name.startswith("codex"):
                chats[name] = windows[name] = self.chat(n, str(folder))
            elif folder:
                windows[name] = Window(self, n, str(folder))
                windows[name].says("hello")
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

    def letters(self, name, folder):
        return re.findall(r"^#\d+ .*?: (.*)$", self.ok("read", "--keep", "--me", name, cwd=folder), re.M)

    def tasks(self, folder):
        return sorted(re.findall(r"^ *T\d+ P\d +(\w+) +\w+ +(\w+)", self.ok("task", "list", cwd=folder), re.M))

    def test_it_is_asked_wherever_the_projects_meet(self):
        """Nobody ever has to write across for it. Nothing goes across, however often it is tried, until the user has said the word."""
        w = self.before({"team": ["coder", "builder"]}, lead=self.shop, coder=self.shop, builder=self.blog)
        w["builder"].run("task", "add", "--owner", "builder", "--pri", "P1", "blogs")
        lead = w["lead"]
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
        """claude is blog's by now, codex still shop's, and shop's claude window has no name."""
        w = self.before({"team": ["claude", "codex"]}, claude=self.blog, codex=self.shop, builder=self.blog, bot="")
        old = Window(self, 8, str(self.shop))
        old.says("hello")
        self.assertEqual(self.run_bus("who", cwd=self.home).returncode, 0)
        rows = {"claude": [("codex", "shops letter"), ("builder", "blogs letter"), ("bot", "whose letter")], "codex": [("claude", "blogs reply"), ("bot", "to codex")]}
        for name, letters in rows.items():
            (self.bus / name).mkdir()
            seen = {"ts": "2026-12-24T10:00:00Z", "from": "codex", "to": name, "text": "an old one"}
            (self.bus / name / "inbox.jsonl").write_text("".join(json.dumps(r) + "\n" for r in [seen, *({**seen, "from": a, "text": t} for a, t in letters)]))
            (self.bus / name / "cursor").write_text("1")
        made = [("claude", "codex", "shops"), ("claude", "builder", "blogs"), ("claude", "bot", "whose"), ("codex", "codex", "own"), ("codex", "claude", "reply")]
        tasks = {f"T{n}": {"id": f"T{n}", "pri": "P1", "owner": owner, "title": title, "status": "open", "pr": "", "by": by, "notes": [],
                           "created": "2026-12-24T10:00:00Z", "updated": "2026-12-24T10:00:00Z"} for n, (owner, by, title) in enumerate(made, 1)}
        tasks["T4"].update(status="blocked", waiting=True, after=["T2"])  # behind one that stays
        (self.bus / "board.json").write_text(json.dumps({"next": 6, "tasks": tasks, "subs": {"topic:x": {"who": ["claude", "codex"]}}}))
        questions = {f"Q{n}": {"id": f"Q{n}", "from": by, "to": to, "text": by, "short": "", "pane": None, "dialog": None, "state": "raised", "answer": "",
                               "created": "2026-12-24T10:00:00Z", "updated": "2026-12-24T10:00:00Z", "told": self.now, "times": 1}
                     for n, (by, to) in enumerate((("codex", "claude"), ("builder", "claude")), 1)}
        (self.home / ".config/agent-bus/questions.json").write_text(json.dumps({str(self.bus): questions}))
        return w, old

    def apart(self, w, old):
        """Each has what is its own, once; shop's old window has its name back with the next plain join."""
        self.assertRegex(old.run("join", "claude", "--here")[0], "claude (joined|is updated)")
        self.assertEqual((self.letters("claude", self.shop), self.letters("codex", self.shop)), (["shops letter"], ["to codex"]))
        self.assertEqual((self.letters("claude", self.blog), self.letters("codex", self.blog)), (["blogs letter", "whose letter"], ["blogs reply"]))
        self.assertEqual(self.tasks(self.shop), [("claude", "shops"), ("codex", "own")])
        self.assertEqual(self.tasks(self.blog), [("claude", "blogs"), ("claude", "whose"), ("codex", "reply")])
        self.assertRegex(self.ok("task", "show", "T4", cwd=self.shop), r"codex +open ")
        for folder, asker in ((self.shop, "codex"), (self.blog, "builder")):
            self.assertEqual(re.findall(r"Q\d (\w+) -> claude", self.ok("question", cwd=folder)), [asker])
            self.assertNotRegex(self.ok("board", cwd=folder), ASKED)
            self.assertIn("topic:x", (next(self.bus.glob("@shop-*")) if folder == self.shop else self.bus).joinpath("board.json").read_text())
        self.by(w["codex"], "send", "--to", "claude,team", "ours")
        self.assertEqual((len(old.got), w["claude"].got), (1, []))
        w["claude"].run("send", "--to", "codex", "theirs")
        self.assertNotIn("theirs", self.letters("codex", self.shop))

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
                self.assertRegex(said, r"(?s)Nobody can tell whose .*whose letter.*T3 whose")
                self.assertIn("bot stays", said)
                self.apart(w, old)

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
                        self.by(w["codex"], "join", "codex", "--here", "--bus", "own")
                    except Killed:
                        pass
                if not ended:
                    break
                w["builder"].run("peek")
                if not [*self.bus.glob("@shop-*/config.json")]:  # not begun yet
                    self.by(w["codex"], "join", "codex", "--here", "--bus", "own")
                self.apart(w, old)
        self.assertGreater(step, 9)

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
        first = wait()
        for text in ("one", "two"):  # the second bell is a late one
            w["lead"].run("send", "--to", "tester", text)
        self.assertEqual(len(self.bells()), 1)
        self.assertIn("shop has a bus of its own now", w["lead"].run("join", "lead", "--here", "--bus", "own")[1])
        self.later()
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
