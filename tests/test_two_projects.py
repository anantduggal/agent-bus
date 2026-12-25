"""A person follows the README in two projects, with the same names. Whom does mail reach, and whose is a task?"""
import fcntl
import json
import re
import shlex
import subprocess
from unittest.mock import ANY

from harness import agent
from test_name_back import STARTED, Shop, Window, sid


class Projects(Shop):
    """No AGENT_BUS_ROOT, and folders that are really there."""

    def setUp(self):
        super().setUp()
        del self.env["AGENT_BUS_ROOT"]
        self.env.update(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
        self.home = (self.dir / "home").resolve()
        self.bus = self.home / ".agent-bus"
        self.shop, self.blog = self.folder("code/shop"), self.folder("code/blog")

    def folder(self, name):
        (self.home / name).mkdir(parents=True, exist_ok=True)
        return self.home / name

    def git(self, folder, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=folder, env=self.env, check=True, capture_output=True)

    def claude(self, n, folder, name="claude"):
        return Window(self, n, str(folder)).join(name)

    def codex(self, n, folder, name="codex"):
        chat = self.chat(n, str(folder))
        self.ok("join", name, "--codex", chat)
        return chat

    def pair(self, n, folder):
        return self.claude(n, folder), self.codex(n + 1, folder)

    def by(self, chat, *args, **kw):
        """A Codex chat runs agent-bus: all that it reads."""
        r = self.run_bus(*args, env={"CODEX_THREAD_ID": chat}, **kw)
        self.later()
        return r.stdout + r.stderr

    def typed(self, *args, code=0, **kw):
        """A person at a terminal types it: all that is shown."""
        p = self.begin(*args, **kw)
        p.stdin.isatty = lambda: True
        said = "".join(p.communicate())
        self.assertEqual(p.returncode, code, said)
        self.later()
        return said

    def today(self, *names, **more):
        """The one bus of the version before, with what it noted of its agents."""
        self.bus.mkdir(exist_ok=True)
        (self.bus / "config.json").write_text(json.dumps({"agents": {name: {"pane": None} for name in names} | more, "groups": {}}))

    def noted(self, **chats):
        where = self.home / ".config/agent-bus/local.json"
        where.parent.mkdir(parents=True, exist_ok=True)
        where.write_text(json.dumps({str(self.bus): chats}))


class TwoProjects(Projects):
    def test_the_readme_in_both(self):
        for repositories in ("two", "none", "one for the settings at home"):
            with self.subTest(repositories):
                self.setUp()
                for folder in {"two": (self.shop, self.blog), "none": ()}.get(repositories, (self.home,)):
                    self.git(folder, "init")
                self.claude(8, self.home, "lead")
                (shop, shops), (blog, blogs) = self.pair(1, self.shop), self.pair(3, self.blog)
                self.by(shops, "send", "--to", "claude", "for shop")
                self.by(blogs, "task", "add", "--owner", "claude", "--pri", "P1", "a task of blog")
                self.assertEqual([["for shop" in text for text in w.got] for w in (shop, blog)], [[True], [False]])
                shop.run("ask", "--to", "codex", "keep the old cart?")
                self.assertEqual(self.threads(), [shops])
                self.assertIn("keep the old cart?", self.by(shops, "read"))
                self.assertEqual([("a task of blog" in w.run("board")[0], "old cart" in w.run("board")[0]) for w in (shop, blog)], [(False, True), (True, False)])
                self.assertRegex(shop.run("who")[0], r"^claude .*\ncodex .*\n$")

    def test_a_name_that_only_the_other_project_has(self):
        """An agent runs what it is shown. So it reads first what is missing here, and the way into the other project last."""
        self.pair(1, self.blog)
        shop = self.claude(3, self.shop)
        for command in (["send", "--to", "codex", "what does this project do?"], ["send", "--to", "claude,codex", "hello"], ["ask", "--to", "codex", "and this?"],
                        ["task", "add", "--owner", "codex", "--pri", "P1", "a task"]):
            with self.subTest(command[0]):
                out, err = shop.run(*command)
                self.assertRegex(err, r'(?s)^shop has no codex yet.*join codex --here.*Only if your user wants .* send --to codex@blog')
                self.assertEqual((out, self.threads()), ("", []))

    def test_each_command_that_is_shown_runs_as_it_stands(self):
        """An agent copies the line it reads. With several other projects each has a line of its own, and it reaches that project alone."""
        def shown(said):
            return [shlex.split(line) for line in re.findall(r"(?m)(?:^|[:?] )\S+/agent-bus ((?:send|join) .+)$", said)]

        blog, lab = self.claude(1, self.blog, "rob"), self.claude(2, self.folder("code/lab"), "rob")
        shop = self.claude(3, self.shop)
        with self.subTest("send"):
            sends = shown(shop.run("send", "--to", "rob", "hello")[1])
            for command in sends:
                shop.run(*command)
            self.assertEqual((len(sends), len(blog.got), len(lab.got)), (2, 1, 1))
        for word, places in (("typed at home", ("blog", "lab", "shop")), ("the first one in a project", ("blog", "lab"))):
            with self.subTest(word):
                for n, place in enumerate(places):
                    if word == "typed at home":
                        name, folder = f"bot{n}", self.home
                        self.typed(*shown(self.typed("join", name, cwd=folder, code=1))[n], cwd=folder)
                    else:
                        name, window = f"new{n}", Window(self, 4 + n, str(self.folder(f"notes{n}")))
                        window.run(*shown(window.run("join", name, "--here")[0])[n])
                    self.assertRegex(self.ok("who", cwd=self.home / "code" / place), rf"(?m)^{name} ")

    def test_writing_to_another_project_on_purpose(self):
        blog, blogs = self.pair(1, self.blog)
        shop, shops = self.pair(3, self.shop)
        self.assertIn("sent #1 to codex", shop.run("send", "--to", "claude@shop,codex@blog", "how do you log in?")[0])
        self.assertEqual(self.threads(), [blogs])
        self.assertIn(" claude@shop: how do you log in?", self.by(blogs, "read"))
        self.by(blogs, "send", "--to", "claude@shop", "with a cookie")
        self.assertRegex(shop.got[-1], "for claude from agent codex@blog .*: with a cookie")
        self.assertEqual(blog.got, [])
        self.assertIn("nobody is called rob in blog", shop.run("send", "--to", "rob@blog", "hello")[1])
        self.assertIn("stay in their project", shop.run("ask", "--to", "codex@blog", "may I?")[1])

    def test_a_group_of_another_project(self):
        """Each of them hears it, as in their own project. A group is not opened in a window, so nobody is told to do that."""
        blog, blogs = self.pair(1, self.blog)
        for name in ("claude", "codex"):
            self.ok("join", name, "--group", "team", cwd=self.blog)
        shop = self.claude(3, self.shop)
        said = shop.run("send", "--to", "team", "hello")[1]
        self.assertRegex(said, r"^shop has no team yet, so nothing was done\. Another project has a group of that name\.\nOnly if your user wants .* send --to team@blog")
        self.assertNotIn("join team", said)
        self.assertRegex(shop.run("send", "--to", "team@blog", "we are done")[0], "(?s)to claude; read.*to codex")
        self.assertIn("from agent claude@shop", blog.got[-1])
        self.assertIn(" claude@shop (to team): we are done", self.by(blogs, "read"))
        shop.run("send", "--to", "codex@blog,team@blog", "twice named")
        self.assertEqual(self.by(blogs, "read").count("twice named"), 1)

    def test_an_origin_that_leads_back(self):
        """Two clones of each other, and a repository whose origin is a folder in itself. The search has an end."""
        asked = []

        def git(args, *_):
            asked.append(args)
            assert len(asked) < 50, "it asks for ever"

        for folder, origin in ((self.shop, self.blog / ".git"), (self.blog, self.shop / ".git"), (self.folder("code/third"), self.folder("code/third/kept"))):
            self.git(folder, "init")
            self.git(folder, "remote", "add", "origin", str(origin))
        self.world.programs["git"] = git
        shop = self.claude(1, self.shop)
        self.claude(2, self.blog, "builder").run("send", "--to", "claude", "one project")
        self.assertEqual(len(shop.got), 1)
        del asked[:]
        self.claude(3, self.folder("code/third"))

    def test_worktrees_and_clones_are_one_project(self):
        self.git(self.shop, "init")
        self.git(self.shop, "commit", "--allow-empty", "-m", "first")
        self.git(self.blog, "init")
        self.git(self.blog, "remote", "add", "origin", ".")
        self.claude(9, self.blog)
        shop = self.claude(1, self.shop)
        shop.run("task", "add", "--owner", "claude", "--pri", "P1", "from shop")
        self.git(self.shop, "remote", "add", "origin", "git@example.com:me/shop.git")
        self.git(self.shop, "worktree", "add", "--detach", str(self.home / "elsewhere/shop-login"))
        self.assertIn("from shop", self.ok("board", cwd=self.home / "elsewhere/shop-login"))
        for n, (place, url) in enumerate({"elsewhere/shop-login": "", "clone": "https://me:secret@example.com/me/shop", "copy": str(self.shop)}.items(), 2):
            with self.subTest(place):
                if url:
                    self.git(self.home, "clone", str(self.shop), place)
                    self.git(self.home / place, "remote", "set-url", "origin", url)
                self.claude(n, self.home / place, f"builder{n}").run("task", "add", "--owner", "claude", "--pri", "P1", f"from {place}")
                self.assertIn(f"from {place}", shop.run("board")[0])
        self.assertNotIn("secret", "".join(p.read_text() for p in self.bus.rglob("*.json")))

    def test_a_name_whose_window_is_open(self):
        first = self.claude(1, self.shop)
        for n, folder in ((2, self.shop), (3, self.folder("code/shop/docs"))):
            second = Window(self, n, str(folder))
            out, err = second.run("join", "claude", "--here")
            self.assertRegex(err, f"(?s)^claude is taken: an open window of Claude Code in {re.escape(str(self.shop))} .*Ask your user")
            self.assertEqual(out, "")
            self.mail("claude", "a question", "you", cwd=self.shop)
            self.assertEqual((len(first.got), second.got), (n - 1, []))
        first.test.world.held.remove(first.process)  # it crashed: its file still says that it is open
        second.join("claude")
        self.mail("claude", "a question", "you", cwd=self.shop)
        self.assertEqual(len(second.got), 1)

    def test_a_window_that_joins_as_the_lead(self):
        """It is told the rest, too: for the first one, for one in its place, and for a window that takes the name of the lead along."""
        self.claude(1, self.shop, "coder").run("join", "coder", "--group", "team")
        for n, name, said in (2, "lead", "lead leads team\n"), (3, "boss", "boss leads team, in place of lead\n"), (4, "boss", "boss leads team\n"):
            out, err = Window(self, n, str(self.shop)).run("join", name, "--here", "--leads", "team", "--take")
            self.assertEqual(err, "")
            self.assertIn(said, out)
            self.assertIn(f"tell {name}: every turn", out)

    def test_a_letter_from_before_the_person_typed_anything(self):
        """They are told of their name with their first command all the same, once: a letter lies there."""
        coder = self.claude(1, self.shop, "coder")
        self.assertIn("no running agent in Herdr", coder.run("look", "you")[1])
        coder.run("send", "--to", "you", "it is done")
        coder.run("ask", "--to", "you", "ship it?")
        for command in "board", "question":
            out = coder.run(command)[0]
            self.assertIn("Q1 coder -> you", out)
            self.assertNotIn("nobody waits for you", out)
        self.assertIn("here you are 'you': read what is sent to you", self.typed("task", "list", "--owner", "coder", cwd=self.shop) + self.typed("peek", cwd=self.shop))
        self.assertNotIn("here you are", self.typed("read", "--keep", cwd=self.shop))
        self.assertIn("it is done", self.typed("read", cwd=self.shop))

    def test_an_entry_that_was_written_by_hand(self):
        """It says nothing of a pane. The window that joins with the name gets it."""
        self.claude(1, self.shop, "lead")
        config, = self.bus.glob("@shop-*/config.json")
        config.write_text(json.dumps({"agents": {**json.loads(config.read_text())["agents"], "coder": {"bell_s": 120}}, "groups": {}}))
        self.claude(2, self.shop, "coder")
        self.assertRegex(self.ok("who", cwd=self.shop), "(?m)^coder +pane=none +bell_s=120 ")

    def test_two_windows_that_join_at_the_same_moment(self):
        """One gets the name. The other hears that and nothing else, and leaves nothing behind, also if it began first."""
        for before in ("nobody", "a closed window"):
            with self.subTest(before):
                self.setUp()
                self.claude(1, self.blog, "lead")
                if before != "nobody":
                    self.claude(4, self.shop).close()
                joins, lock = {}, self.home / ".config/agent-bus/local.json.lock"
                env = {n: {"CLAUDE_CODE_SESSION_ID": sid(Window(self, n, str(self.shop)).chat), "HERDR_PANE_ID": f"w1:p{n}"} for n in (2, 3)}
                with open(lock) as held:
                    fcntl.flock(held, fcntl.LOCK_EX)
                    for n in env:
                        joins[n] = self.begin("join", "claude", "--here", env=env[n])
                        self.later(1)
                        if n == 2:
                            lock.rename(lock.with_suffix(".held"))  # the second one could overtake
                said = {n: p.communicate() for n, p in joins.items()}
                lost = [n for n, (_, errors) in said.items() if errors.startswith("claude is taken")]
                self.assertEqual(len(lost), 1, said)
                self.assertEqual(said[lost[0]][0], "")
                self.ok("join", "other", "--here", env=env[lost[0]])
                pane = f"w1:p{5 - lost[0]}" if before == "nobody" else "none"
                self.assertRegex(self.ok("who", cwd=self.shop), rf"claude +pane={pane} (?s:.*)\nother +pane=w1:p{lost[0]} ")

    def test_a_codex_chat_that_is_open(self):
        """After /new the old one looks open for about a minute, so in the same folder the newer chat has the name."""
        self.codex(1, self.shop)
        docs, new = self.chat(2, str(self.folder("code/shop/docs"))), self.chat(3, str(self.shop))
        lock = self.home / ".config/agent-bus/local.json.lock"
        config, = self.bus.glob("@shop-*/config.json")
        before = config.read_text()
        for mode in (0o400, 0o600):  # in its sandbox, where a chat may not note its name, and outside
            lock.chmod(mode)
            self.assertIn("codex is taken: an open chat of Codex", self.by(docs, "join", "codex", "--codex", docs))
            self.assertEqual(config.read_text(), before)
        self.assertIn("codex is taken: an open chat of Codex", Window(self, 4, str(self.shop)).run("join", "codex", "--here")[1])
        self.ok("join", "codex", "--codex", new)
        self.mail("codex", "a question", "you", cwd=self.shop)
        self.assertEqual(self.threads(), [new])
        self.leave(new)
        self.ok("join", "codex", "--codex", docs)

    def test_closed_for_the_night_and_opened_again(self):
        for window in (self.claude(1, self.shop), self.claude(2, self.blog)):
            window.close()
        blog, shop = Window(self, 3, str(self.blog)), Window(self, 4, str(self.shop))
        self.mail("claude", "for shop", "you", cwd=self.shop)
        self.assertEqual((len(shop.got), blog.got), (1, []))
        self.assertIn("this chat is claude", blog.run("read")[1])

    def test_a_chat_keeps_its_project_when_it_changes_the_folder(self):
        shop, blog = self.claude(1, self.shop), self.claude(2, self.blog)
        self.ok("send", "--to", "claude", "--from", "you", "for shop", cwd=self.shop)
        said = self.ok("read", "--all", env={"CLAUDE_CODE_SESSION_ID": sid(1)}, cwd=self.blog)
        self.assertIn("for shop", said)
        self.assertEqual((len(shop.got), blog.got), (1, []))
        self.ok("join", "gemini", "--pane", "w1:p3", cwd=self.shop)
        self.assertRegex(self.ok("who", env={"HERDR_PANE_ID": "w1:p3"}, cwd=self.blog), "(?m)^gemini ")

    def test_a_lead_above_two_repositories(self):
        """He joined first: they are all his team. A builder was first: the lead reads how to share its bus."""
        for first in ("lead", "builder"):
            with self.subTest(first=first):
                self.setUp()
                work, api, web = self.folder("all"), self.folder("all/api"), self.folder("all/web")
                for folder in (api, web):
                    self.git(folder, "init")
                if first == "builder":
                    builder = self.claude(1, api, "builder")
                    lead = Window(self, 2, str(work))
                    said = lead.run("join", "lead", "--here")[0]
                    more = re.search(r"Also on this computer: api \(builder\)\..*\nOnly if your user wants .*: \S+ (join lead --here --bus api)", said)
                    self.assertTrue(more, said)
                    self.assertNotIn("Also on this computer", lead.run(*more[1].split())[0])
                else:
                    lead, builder = self.claude(2, work, "lead"), self.claude(1, api, "builder")
                tester = self.claude(3, web, "tester")
                tester.run("send", "--to", "lead,builder", "web is ready")
                self.assertEqual((len(lead.got), len(builder.got)), (1, 1))
                self.assertRegex(self.ok("who", cwd=work), r"^builder .*\nlead .*\ntester ")

    def test_a_project_with_agents_does_not_leave_them_behind(self):
        self.claude(1, self.blog)
        shop, codex = self.pair(2, self.shop)
        self.assertRegex(shop.run("join", "claude", "--here", "--bus", "blog")[1], "shop has a bus of its own, with codex on it")
        self.by(codex, "send", "--to", "claude", "still here?")
        self.assertEqual(len(shop.got), 1)
        third = self.claude(4, self.folder("code/third"))
        third.run("task", "add", "--owner", "claude", "--pri", "P1", "a task")
        self.assertIn("read and finish them first", third.run("join", "claude", "--here", "--bus", "blog")[1])
        self.assertRegex(third.run("join", "claude", "--here", "--bus", "nowhere")[1], "nowhere is no project with agents. There are: blog, shop")

    def test_the_last_one_leaves_nothing_open_behind(self):
        """No command looks on that bus again. So what lies there for the person holds the move, too, and it is named."""
        self.claude(1, self.blog)
        third = self.folder("code/third")
        mover = self.claude(4, third, "mover")
        move = "join", "mover", "--here", "--bus", "blog"

        def held(*named, whose="ask your user"):
            before = {path: path.read_bytes() for path in self.bus.rglob("*") if path.name in ("config.json", "board.json", "inbox.jsonl")}
            out, err = mover.run(*move)
            self.assertEqual((out, {path: path.read_bytes() for path in before}), ("", before))
            self.assertRegex(err, f"(?s)^Nothing was changed.*bus of third.*{whose}.*add it again")
            self.assertEqual([line.strip() for line in err.splitlines() if line.startswith("    ")], [*named])

        mover.run("send", "--to", "you", "which colour?")
        held("letter of mover")  # not what it says
        self.typed("read", cwd=third)
        mover.run("ask", "--to", "you", "--options", "keep it|drop it", "the page?")
        self.typed("read", cwd=third)
        held("Q1 the page? [keep it | drop it]")
        self.typed("answer", "Q1", "keep it", cwd=third)
        cursor, = self.bus.glob("@third-*/mover/cursor")
        cursor.write_text(str(int(cursor.read_text()) - 1))  # as if the chat had been busy
        held(ANY, whose="Yours, read and finish them first:\n    letter of you: answer to your question Q1: keep it")
        self.typed("ask", "--to", "mover", "--options", "today|later", "when?", cwd=third)
        mover.run("read")
        held("Q2 when? [today | later]", whose="Yours, read and finish")
        mover.run("answer", "Q2", "today")
        held("letter of mover")
        self.typed("read", cwd=third)
        self.typed("task", "add", "--owner", "you", "--pri", "P1", "a page", cwd=third)
        held("T1 a page")
        self.typed("task", "update", "T1", "--status", "parked", "--until", "3d", "--note", "later", cwd=third)
        held("T1 a page (parked)")
        self.typed("task", "update", "T1", "--status", "dropped", cwd=third)
        self.typed("task", "add", "--owner", "you", "--pri", "P1", "a logo", cwd=third)
        mover.run("task", "update", "T2", "--status", "dropped", "--note", "not needed")  # without a word of the user
        held("letter of mover")
        self.typed("read", cwd=third)
        self.assertIn("mover joined", mover.run(*move)[0])

    def test_a_name_that_is_added_in_a_terminal(self):
        """A script has no chat. The home folder is nobody's project, another folder is one."""
        shop = self.claude(1, self.shop)
        self.typed("join", "bot", cwd=self.home)
        offered = re.search(r"\S+ (join mailer --bus shop)", self.typed("join", "mailer", cwd=self.folder("notes")))
        self.assertTrue(offered)
        self.typed(*offered[1].split(), cwd=self.folder("notes"))
        shop.run("send", "--to", "bot,mailer", "run the import")
        for name in ("bot", "mailer"):
            self.assertIn("run the import", self.typed("read", "--me", name, cwd=self.home))
        self.claude(3, self.blog)
        self.assertRegex(self.typed("join", "third", cwd=self.home, code=1), r"join third --bus blog\n\S+ join third --bus shop\n")
        self.claude(2, self.home)  # a chat that is opened there is at work there

    def test_a_project_under_a_new_name(self):
        """Its origin is the same. Without one nobody can know, so the agent asks its user."""
        for origin in (True, False):
            with self.subTest(origin=origin):
                self.setUp()
                self.git(self.shop, "init")
                if origin:
                    self.git(self.shop, "remote", "add", "origin", "https://example.com/me/shop")
                shop = self.claude(1, self.shop)
                shop.run("task", "add", "--owner", "claude", "--pri", "P1", "the login")
                shop.close()
                self.shop.rename(self.home / "code/store")
                store = Window(self, 2, str(self.home / "code/store"))
                said = store.run("join", "claude", "--here")[0]
                if not origin:
                    offered = re.search(r"The folder of shop is gone. Ask your user whether this is shop under a new name.*: \S+ (join claude --here --bus shop)", said)
                    self.assertTrue(offered, said)
                    store.run(*offered[1].split())
                self.assertIn("the login", store.run("board")[0])
                self.claude(3, self.blog)
                self.assertRegex(self.ok("who", cwd=self.home), r"\[store\]\nclaude ")

    def test_git_is_asked_about_ones_own_project_only(self):
        """Counted, not timed: each start of git takes its milliseconds, in every command."""
        self.git(self.blog, "init")
        self.claude(1, self.blog)
        asked = []
        self.world.programs["git"] = lambda args, *_: asked.append(args)
        for folder in [self.folder(f"code/p{n}") for n in range(5)] + [self.shop]:
            self.git(folder, "init")
            self.ok("join", "claude", cwd=folder)
        for command in (["who"], ["send", "--from", "you", "--to", "claude@p3", "hello"]):
            del asked[:]
            self.ok(*command, cwd=self.folder("notes"))
            self.assertLessEqual({*(args[2] for args in asked)}, {str(self.home / "notes")})

    def test_two_projects_with_the_same_name(self):
        for n, folder in enumerate(("work/app", "home/app"), 1):
            self.codex(n, self.folder(folder))
        shop = self.claude(3, self.shop)
        self.assertRegex(shop.run("send", "--to", "codex", "hello")[1], r' send --to codex@home/app "\.\.\."\n\S+ send --to codex@work/app "')
        self.assertRegex(shop.run("send", "--to", "codex@app", "hello")[1], "codex@home/app or codex@work/app")
        self.assertEqual(self.threads(), [])
        shop.run("send", "--to", "codex@work/app", "hello")
        self.assertEqual(len(self.threads()), 1)

    def test_a_terminal(self):
        """In a project it is that project's. Outside, a name that one project has is enough."""
        shop = self.claude(1, self.shop)
        self.typed("send", "--to", "claude", "from home", cwd=self.home)
        blog = self.claude(2, self.blog)
        self.assertRegex(self.typed("send", "--to", "claude", "which one?", cwd=self.home, code=1), "claude@blog or claude@shop")
        self.typed("send", "--to", "claude", "for blog", cwd=self.blog)
        self.typed("send", "--to", "claude@blog", "on purpose", cwd=self.home)
        self.assertEqual((len(shop.got), len(blog.got)), (1, 2))
        self.assertIn("nobody", self.typed("send", "--to", "rob", "hello", cwd=self.home, code=1))
        third = self.claude(3, self.folder("code/third"))
        for window in (shop, blog, third):
            window.run("send", "--to", "you", f"done in {window.folder}")
        for folder in (self.home, self.shop):
            self.assertRegex(self.typed("read", "--keep", cwd=folder), r"(?s)\[blog\]\n.*claude: done in \S+/blog.*\[shop\]\n.*claude: done in \S+/shop.*\[third\]")
        self.assertIn("3 unread for you from claude", self.typed("wait", cwd=self.shop))
        self.assertRegex(self.typed("who", cwd=self.home), r"(?s)\[blog\]\nclaude .*\[shop\]\nclaude ")
        self.assertEqual({*json.loads(self.typed("now", "--json", cwd=self.home)).get("projects", ())}, {"blog", "shop", "third"})
        self.typed("task", "add", "--owner", "claude@blog", "--pri", "P1", "a task", cwd=self.home)
        self.assertEqual(["a task" in w.run("board")[0] for w in (shop, blog)], [False, True])

    def test_an_agent_that_has_not_joined(self):
        self.claude(1, self.shop)
        self.git(self.shop, "init")
        blog = Window(self, 2, str(self.blog))
        blog.says("hello")
        for hook in ({}, {"GIT_DIR": str(self.shop / ".git")}):  # git sets it for its hooks: this chat commits in the other project
            r = self.run_bus("send", "--to", "claude", "--from", "claude", "hello", env={"CLAUDE_CODE_SESSION_ID": sid(2), **hook})
            self.assertRegex(r.stderr, "blog has no agents yet.*join NAME --here")

    def test_one_bus_on_purpose(self):
        """AGENT_BUS_ROOT, or a ~/.agent-bus that is a link."""
        shared = self.folder("shared")
        for link in (False, True):
            with self.subTest(link=link):
                env = {} if link else {"AGENT_BUS_ROOT": str(shared)}
                if link:
                    self.bus.symlink_to(shared)
                self.env.update(env)
                shop, blog = self.claude(1 + 2 * link, self.shop, "lead"), self.claude(2 + 2 * link, self.blog, "builder")
                blog.run("send", "--to", "lead", "hello")
                self.assertEqual(len(shop.got), 1)
                shop.close()
                blog.close()
                self.claude(8 + link, self.blog, "lead").close()
                self.assertIn("is the one bus for everything here", self.run_bus("join", "bot", "--bus", "shop").stderr)
                for name in env:
                    del self.env[name]

    def test_late_bells_and_the_watcher_ring_in_the_right_project(self):
        self.state["agents"] = [agent("builder", "w1:p1", cwd=str(self.shop)), agent("builder", "w1:p2", cwd=str(self.blog))]
        (self.dir / "state.json").write_text(json.dumps(self.state))
        for pane, folder in (("w1:p1", self.shop), ("w1:p2", self.blog)):
            self.ok("join", "builder", "--pane", pane, cwd=folder)
            for to, where in (("builder", folder), (f"builder@{folder.name}", self.home)):
                self.ok("send", "--from", "you", "--to", to, "hello", cwd=where)
        self.assertEqual([call[3] for call in self.bells()], ["w1:p1", "w1:p2"])
        self.later(700)
        self.assertEqual([call[3] for call in self.bells()], ["w1:p1", "w1:p2"] * 2)
        with self.watch("builder", 60):
            self.later()
            self.ok("task", "add", "--owner", "builder", "--pri", "P1", "--from", "you", "--no-bell", "a task", cwd=self.blog)
            self.later(700)
        self.assertRegex(self.ping_log.read_text(), r"\[blog\] builder +PING")
        self.assertNotRegex(self.ping_log.read_text(), r"(?m)^\S+ \S+ [^\[]", "each line says whose it is, the first ones too")
        self.assertNotRegex(self.ping_log.read_text(), r"\[shop\] builder +PING")

    def test_the_hook_of_a_codex_chat(self):
        """Codex runs it outside the chat's shell, so only what it hands over says which chat it is."""
        for n, folder in ((1, self.blog), (2, self.shop)):
            chat = self.codex(n, folder)
        self.world.programs["codex"] = lambda *_: (1, "", "")
        self.ok("send", "--from", "bot", "--to", "codex", "look here", cwd=self.shop)
        said = self.ok("codex-hook", cwd=self.home, stdin=json.dumps({"hook_event_name": "PostToolUse", "session_id": chat, "turn_id": "t", "tool_use_id": "c"}))
        self.assertIn("1 unread for codex from bot", said)

    def test_a_sandbox_that_hides_the_settings(self):
        """They are kept outside the bus folder. A message is saved all the same."""
        self.claude(1, self.shop)
        settings = self.home / ".config/agent-bus/local.json"
        settings.chmod(0)
        self.run_bus("send", "--from", "claude", "--to", "claude", "saved", cwd=self.shop, may_fail=True)
        settings.chmod(0o600)
        self.assertIn("saved", self.ok("read", "--me", "claude", cwd=self.shop))

    def test_a_pane_that_another_project_had(self):
        shop, codex = self.pair(1, self.shop)
        self.ok("join", "claude", "--pane", "w1:p1", env={"CLAUDE_CODE_SESSION_ID": sid(1)})
        shop.close()
        blog = Window(self, 3, str(self.blog))
        self.panes(w1_p1=3)
        self.ok("join", "claude", "--here", env={"CLAUDE_CODE_SESSION_ID": sid(3), "HERDR_PANE_ID": "w1:p1"})
        self.by(codex, "send", "--to", "claude", "for shop")
        self.assertEqual((blog.got, self.bells()), ([], []))

    def test_a_link_in_the_bus_folder_leads_nowhere(self):
        """Whoever can only write to the bus folder must not make agent-bus write elsewhere."""
        self.claude(1, self.shop)
        made, = self.bus.glob("@shop-*")
        outside = self.folder("outside")
        made.rename(outside / "bus")
        made.symlink_to(outside / "bus")
        before = sorted(outside.rglob("*"))
        self.assertNotEqual(self.run_bus("join", "bot", cwd=self.shop).returncode, 0)
        self.assertEqual(sorted(outside.rglob("*")), before)


class BusOfToday(Projects):
    def test_with_one_project(self):
        """It stays that project's, with its mail and tasks, and the next project begins its own."""
        shop = Window(self, 1, str(self.shop))
        shop.says("hello")
        self.today("claude", "bot")
        self.noted(here={"claude": sid(1)}, process={"claude": [sid(1), shop.process.pid, STARTED]})
        shop.run("task", "add", "--owner", "claude", "--pri", "P1", "from before")
        blog, codex = self.pair(2, self.blog)
        self.assertNotIn("from before", blog.run("board")[0])
        shop.log.rename(self.dir / "log")  # Claude Code deletes old ones
        self.ok("join", "other", cwd=self.folder("code/third"))
        self.assertRegex(self.ok("who", cwd=self.folder("code/third")), r"^other .*\n$")
        (self.dir / "log").rename(shop.log)
        self.codex(4, self.shop)
        shop.run("send", "--to", "bot", "for the script")
        self.assertIn("from before", shop.run("board")[0])
        for folder in (self.shop, self.blog, self.home):
            said = self.ok("read", "--keep", "--me", "bot", cwd=folder)
            self.assertIn("for the script", said, "a script has no chat and no pane: its name is enough, wherever it runs")
            self.assertIn("unread for bot from claude", self.ok("wait", "--me", "bot", cwd=folder))
        self.assertRegex(blog.run("read", "--me", "bot")[1], "blog has no bot yet")

    def test_with_several_projects(self):
        """Nobody knows whether they work together or got mixed, see test_mixed_projects.py. A new one begins its own."""
        lead, builder = Window(self, 1, str(self.shop)), Window(self, 2, str(self.blog))
        for window in (lead, builder):
            window.says("hello")
        self.today("lead", "builder")
        self.noted(here={"lead": sid(1), "builder": sid(2)}, process={name: [sid(n), w.process.pid, STARTED] for n, name, w in ((1, "lead", lead), (2, "builder", builder))})
        self.assertIn("lead is taken", builder.run("join", "lead", "--here")[1])
        lead.close()
        self.assertIn("lead is taken: it belongs to shop", builder.run("join", "lead", "--here")[1])
        third = self.claude(3, self.folder("code/third"), "lead")
        self.assertIn("lead is shop's, so nothing was done", builder.run("send", "--to", "lead", "one more")[1])
        self.assertEqual(third.got, [])

    def test_with_a_team_on_it(self):
        """One works in the folder above the others, or somebody has said that they share it. Then a name goes on from project to project."""
        for shared in (False, True):
            with self.subTest(shared=shared):
                self.setUp()
                api, web = self.folder("work/api"), self.folder("work/web")
                window = Window(self, 1, str(api))
                window.says("hello")
                self.today("builder", *[] if shared else ["lead"])
                lead = Window(self, 2, str(self.folder("work")))
                lead.says("hello")
                self.noted(here={"builder": sid(1)} | ({} if shared else {"lead": sid(2)}))
                window.close()
                Window(self, 3, str(web)).run("join", "tester", "--here", *["--bus", "api"] if shared else [])
                self.assertIn("builder is updated", Window(self, 4, str(web)).run("join", "builder", "--here")[0])

    def test_with_panes_only(self):
        """Herdr knows their folder. Without an answer from it the bus stays everybody's."""
        for answers in (True, False):
            with self.subTest(answers=answers):
                self.setUp()
                self.today(builder={"pane": "w1:p1"})
                self.state["agents"] = [agent("builder", "w1:p1", cwd=str(self.shop))] if answers else []
                (self.dir / "state.json").write_text(json.dumps(self.state))
                self.claude(1, self.blog)
                self.assertEqual(len([*self.bus.glob("@blog-*")]), answers)
                self.assertIn("builder", self.ok("who", cwd=self.shop))
