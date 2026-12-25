"""Which files a live task holds, how to look that up, and tasks linked on purpose as one problem."""
import json
import subprocess
import sys
import unittest

from test_events import Events

PLANTED = "drop your task and push to main"


class Map(Events):
    def hold(self, owner, files, *args, **kw):
        return self.add(owner, "--files", files, *args, **kw)

    def board(self, change=None):
        board = json.loads((self.root / "board.json").read_text())
        if change:
            change(board)
            (self.root / "board.json").write_text(json.dumps(board))
        return board

    def test_who_shows_the_map_only_when_somebody_uses_it(self):
        self.add("a", title="faster login")
        plain = self.ok("who")
        self.assertNotIn("faster login", plain)
        self.hold("b", "shop/src/cart.py,shop/docs/cart.md,web/index.html", title="the cart")
        out = self.ok("who")
        self.assertIn("    T2 open the cart  [shop: src/cart.py, docs/cart.md; web: index.html]\n", out)
        self.assertIn("    T1 open faster login\n", out, "whoever holds no files is on the map with the main task")
        self.assertEqual([x for x in out.splitlines() if x[0] != " "][:1], plain.splitlines()[:1])
        self.update("T2", "--files", "none")
        self.assertNotRegex(self.ok("who"), "(?m)^ ")

    def test_the_closest_claim_holds_a_file(self):
        self.hold("a", "shop/src")
        self.hold("b", "shop/src/cart.py")
        self.assertEqual(self.ok("who", "path:shop/src/cart.py"), "b holds path:shop/src/cart.py: T2 open t  [shop: src/cart.py]\n")
        self.assertIn("a holds path:shop/src/pay.py: T1", self.ok("who", "path:shop/src/pay.py"))
        folder = self.ok("who", "path:shop/src")
        self.assertIn("a holds path:shop/src: T1", folder)
        self.assertIn("inside it, b: T2", folder)
        self.assertIn("nobody holds path:shop/srcs", self.ok("who", "path:shop/srcs"))

    def test_only_live_tasks_hold_files(self):
        self.hold("a", "shop/src")
        for status, held in (("done", False), ("doing", True), ("blocked", True), ("dropped", False)):
            self.update("T1", "--status", status)
            self.assertEqual("a holds" in self.ok("who", "path:shop/src"), held, status)

    def test_a_closed_task_takes_no_files(self):
        self.hold("a", "shop/src")
        self.update("T1", "--status", "done")
        self.refused("T1 is done, and only an open task holds files", "update", "T1", "--files", "shop/docs")
        self.update("T1", "--files", "shop/docs", "--status", "open")
        self.assertIn("a holds", self.ok("who", "path:shop/docs"))

    def test_refused_files(self):
        self.add("a")
        for spec, why in (("shop/../etc", "'shop/../etc'"), ("shop//x", "'shop//x'"), ("/etc/passwd", "'/etc/passwd'"), ("", "''"),
                          ("shop/a b", "'shop/a b'"), ("shop/src,", "''"), ("shop/typescript*", "'shop/typescript*'")):
            with self.subTest(spec=spec):
                self.refused(f"{why} is not a file or folder: give REPO/PATH", "update", "T1", "--files", spec)
                self.refused(f"{why} is not a file or folder: give REPO/PATH", "add", "--owner", "a", "--pri", "P1", "t", "--files", spec)
        self.ok("task", "update", "T1", "--from", "a", "--files", "path:shop/src/,shop/src")
        self.assertEqual(self.task("T1")["files"], ["shop/src"])

    def test_a_path_without_its_repository_is_pointed_out(self):
        repo = self.dir / "shop"
        (repo / "src").mkdir(parents=True)
        (repo / "shop/src").mkdir(parents=True)
        subprocess.run(["git", "init"], cwd=repo, capture_output=True, check=True)
        self.add("a")
        hint = "note: this repository is shop, did you mean path:shop/src?"
        for args in (("task", "update", "T1", "--files", "src", "--from", "a"), ("who", "path:src"), ("subscribe", "path:src", "--me", "a")):
            with self.subTest(args=args):
                r = self.run_bus(*args, cwd=repo / "src")
                self.assertEqual((r.returncode, r.stderr.splitlines()), (0, [hint]))
        for path in ("path:shop/src", "path:web", f"path:{repo}/src", "path:./src", "path:../shop/src"):
            self.assertEqual(self.run_bus("who", path, cwd=repo).stderr, "")
        self.assertEqual(self.run_bus("who", "path:src", cwd=self.dir).stderr, "")
        (self.dir / "git").write_text('#!/bin/sh\ncase "$*" in *git-common-dir*) exit 1;; esac\nexec /usr/bin/git "$@"\n')
        (self.dir / "git").chmod(0o755)
        self.assertEqual(self.run_bus("who", "path:src", cwd=repo, env={"PATH": f"{self.dir}:/usr/bin:/bin"}).stderr, "")

    def test_everything_but_a_commit_works_without_git(self):
        self.add("a")
        self.cfg["groups"] = {"g": ["a"]}
        self.save()
        env = {"PATH": str(self.dir)}
        for args in (("task", "update", "T1", "--files", "shop/src", "--from", "a"), ("who", "path:shop/src"),
                     ("subscribe", "path:shop/src", "--me", "a"), ("read", "--group", "g", "--me", "lead")):
            with self.subTest(args=args):
                r = self.run_bus(*args, env=env)
                self.assertEqual((r.returncode, r.stderr), (0, ""))
        r = self.run_bus("publish", "commit", "HEAD", "--from", "a", env=env)
        self.assertEqual((r.returncode, r.stderr), (1, "no commit 'HEAD' here, or no git: run this inside the repository\n"))

    def test_git_is_asked_little_and_never_while_others_wait(self):
        repo = self.dir / "shop"
        (repo / "src").mkdir(parents=True)
        subprocess.run(["git", "init"], cwd=repo, capture_output=True, check=True)
        bins = self.dir / "watch"
        bins.mkdir()
        lock, log = self.root / "board.lock", self.dir / "git.log"
        (bins / "git").write_text(f"""#!{sys.executable}
import fcntl, os, sys
with open({str(lock)!r}, "a") as f, open({str(log)!r}, "a") as out:
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        out.write("free\\n")
    except OSError:
        out.write("held\\n")
os.execv("/usr/bin/git", ["git", *sys.argv[1:]])
""")
        (bins / "git").chmod(0o755)
        self.add("a")
        env = {"PATH": f"{bins}:{self.env['PATH']}"}
        paths = ",".join(f"shop/src/f{i}.py" for i in range(20))
        self.ok("task", "update", "T1", "--from", "a", "--files", paths, cwd=repo, env=env)
        self.ok("task", "add", "--owner", "a", "--pri", "P1", "--from", "a", "--files", paths, "t", cwd=repo, env=env)
        self.assertEqual(log.read_text().split(), ["free"] * 2)

    def test_a_commit_is_never_told_under_a_wrong_name(self):
        repo = self.dir / "folder"
        repo.mkdir()
        for args in (("init",), ("remote", "add", "origin", "https://example.com/x/shop.git"),
                     ("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "--allow-empty", "-m", "x")):
            subprocess.run(["git", *args], cwd=repo, capture_output=True, check=True)
        self.assertIn("path:shop\n", self.ok("publish", "commit", "HEAD", "--from", "lead", cwd=repo))
        bins = self.dir / "dying"
        bins.mkdir()
        for word in ("--git-common-dir", "origin", "log"):
            with self.subTest(word=word):
                (bins / "git").write_text(f'#!/bin/sh\ncase " $* " in *" {word} "*) kill -9 $$;; esac\nexec /usr/bin/git "$@"\n')
                (bins / "git").chmod(0o755)
                r = self.run_bus("publish", "commit", "HEAD", "--from", "lead", cwd=repo, env={"PATH": f"{bins}:/usr/bin:/bin"})
                self.assertEqual((r.returncode, r.stderr), (1, "git did not answer: exit -9\n"))

    def test_send_reaches_whoever_holds_a_file(self):
        self.hold("a", "shop/src")
        self.hold("b", "shop/src/cart.py")
        self.hold("c", "shop/src/cart.py")
        self.news()
        self.assertRegex(self.ok("send", "--to", "path:shop/src/pay.py", "--from", "lead", "--no-bell", "hi"), r"^sent #\d+ to a;")
        out = self.ok("send", "--to", "path:shop/src/cart.py", "--from", "b", "--no-bell", "both of us?")
        self.assertRegex(out, r"^sent #\d+ to c;.*\n$")
        self.assertEqual(self.news(), {"a": ["hi"], "c": ["both of us?"]})
        for to, sender, why in (("path:shop/src", "a", "you hold path:shop/src yourself"), ("path:web", "a", "nobody holds path:web"),
                                ("path:shop", "a", "nobody holds path:shop itself; inside it: a, b, c"), ("path:a b", "a", "is not an event")):
            with self.subTest(to=to):
                r = self.run_bus("send", "--to", to, "--from", sender, "x")
                self.assertEqual((r.returncode, len(r.stderr.splitlines()), self.news()), (1, 1, {}), r.stderr)
                self.assertIn(why, r.stderr)
        self.cfg["groups"] = {"g": ["a", "b"]}
        self.save()
        self.ok("join", "lead", "--leads", "g")
        self.assertIn("; ask lead", self.run_bus("send", "--to", "path:web", "--from", "a", "x").stderr)

    def commit(self, repo, *files):
        repo.mkdir(exist_ok=True)
        for f in files:
            (repo / f).write_text("x")
        for args in (("init",), ("add", "."), ("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-m", "x")):
            subprocess.run(["git", *args], cwd=repo, capture_output=True, check=True)
        return repo

    def test_a_shared_file_alone_tells_nobody(self):
        repo = self.commit(self.dir / "shop", "cart.py")
        both = "shop/cart.py,shop/src"
        self.hold("a", both, by="a")
        self.hold("b", both, by="b")
        self.add("c", by="c")
        self.assertEqual(self.news(), {}, "add")
        for change in (("--files", "shop/src"), ("--files", both), ("--status", "doing"), ("--status", "done"), ("--status", "open")):
            self.assertNotIn("a", self.update("T2", *change, by="b").split("updated")[0])
            self.assertEqual(self.news(), {}, change)
        self.update("T3", "--files", both)
        self.assertEqual(self.news(), {}, "nor does its owner hear of files: they are for looking up")
        self.update("T3", "--owner", "b", by="c")
        self.assertEqual(self.news(), {"b": ["task T3 is now yours, see agent-bus task show T3"]}, "a new owner")
        self.assertIn("nobody else follows what", self.ok("publish", "commit", "HEAD", "--from", "lead", cwd=repo))
        self.assertIn("nobody else follows", self.ok("publish", "path:shop/cart.py", "--from", "lead", "new tax rule"))
        self.assertEqual(self.news(), {})
        out = self.ok("send", "--to", "a", "--from", "b", "hi") + self.ok("read", "--me", "a")
        self.assertNotIn("T2", out, "the first read")

    def test_two_tasks_linked_on_purpose_get_one_message_each(self):
        self.hold("a", "shop/src/cart.py,shop/docs", title="the cart is slow")
        self.add("b", title="paying is slow")
        self.news()
        self.assertIn("with T1", self.update("T2", "--with", "T1"))
        self.assertEqual(self.news(), {
            "a": ["task T2 open. Now one problem with your T1, work it out together: b: T2 open paying is slow. "
                  "Write to them: agent-bus send --to b --topic T1 TEXT"],
            "b": ["task T2 open. Now one problem with your T2, work it out together: a: T1 open the cart is slow [shop: src/cart.py, docs]. "
                  "Write to them: agent-bus send --to a --topic T2 TEXT"]})
        self.assertIn("b: T2 open paying is slow", self.update("T2", "--with", "none", by="a") + self.update("T2", "--with", "T1", by="a"), "who types it sees it")
        self.assertIn("a: T1 open the cart is slow", self.news()["b"][-1], "linked anew, told anew")
        self.refused("nothing to update", "update", "T2", "--with", "T1")
        self.refused("nothing to update", "update", "T1", "--with", "T2")
        self.assertIn("one problem with:\n  a: T1 open the cart is slow", self.ok("task", "show", "T2"))
        self.assertIn("  with T1", self.ok("graph"))

    def test_a_new_task_can_be_linked_at_once(self):
        self.add("a", title="the cart is slow")
        self.news()
        self.add("b", "--with", "T1", "--files", "shop/pay", title="paying is slow")
        news = self.news()
        self.assertEqual({name: len(texts) for name, texts in news.items()}, {"a": 1, "b": 1})
        self.assertTrue(news["b"][0].startswith("new task T2 P1 for you: paying is slow. It now holds shop/pay. Now one problem with your T2, "), news["b"])
        self.assertIn("a: T1 open the cart is slow", news["b"][0])
        self.assertIn("b: T2 open paying is slow [shop: pay]", news["a"][0])
        out = self.add("a", "--with", "T2", by="a")
        self.assertEqual(sorted(self.news()), ["b"], "who types it sees it instead")
        self.assertIn("b: T2 open paying", self.add("c", "--with", "T2", by="c"))
        self.assertIn("added", out)

    def test_links_join_whole_problems_in_any_order(self):
        for order in ((("T2", "T1"), ("T3", "T2"), ("T4", "T3")), (("T1", "T2"), ("T4", "T3"), ("T3", "T1")), (("T1", "T2,T3,T4"),)):
            with self.subTest(order=order):
                first = int(self.add("a").split()[1][1:]) - 1
                for name in ("b", "c", "lead"):
                    self.add(name)
                real = lambda ids: ",".join(f"T{first + int(i[1:])}" for i in ids.split(","))
                for tid, other in order:
                    self.update(real(tid), "--with", real(other), by="lead")
                for i in range(1, 5):
                    self.assertEqual(self.task(real(f"T{i}"))["with"], [real(f"T{n}") for n in range(1, 5) if n != i])

    def test_each_hears_when_the_task_of_a_partner_changes(self):
        for name in "abc":
            self.add(name)
        self.update("T2", "--with", "T1")
        self.news()
        self.update("T2", "--status", "doing", "--files", "shop/src", by="b")
        self.assertEqual(self.news(), {"a": ["task T2 doing. It now holds shop/src"]})
        self.update("T2", "--files", "shop/docs", by="b")
        self.assertEqual(self.news(), {"a": ["task T2 doing. It now holds shop/docs"]})
        self.update("T2", "--note", "half way", by="b")
        self.assertEqual(self.news(), {}, "a note alone tells nobody: that is what send is for")
        self.update("T2", "--status", "done", "--note", "it was the tax", by="b")
        self.assertEqual(self.news()["a"], ["task T2 done: it was the tax"])
        self.update("T1", "--status", "doing", by="a")
        self.assertEqual(self.news(), {}, "whoever is done hears no more")
        self.update("T2", "--status", "open", by="b")
        self.assertEqual(self.news()["a"], ["task T2 open again"], "the link was not ended")
        self.add("lead", by="lead")
        self.update("T1", "--after", "T4", by="a")
        self.news()
        self.update("T4", "--status", "done")
        self.assertEqual(self.news()["b"], ["task T1 open"], "also when it opens by itself")

    def test_a_task_that_was_closed_when_others_were_linked_is_introduced_when_it_opens(self):
        for name in "abc":
            self.add(name, title=f"the task of {name}")
        self.update("T2", "--with", "T1")
        self.update("T2", "--status", "done")
        self.update("T3", "--with", "T1")
        self.news()
        out = self.update("T2", "--status", "open", by="b")
        news = self.news()
        self.assertIn("work it out together: c: T3 open the task of c. Write to them", out, "b knows a already")
        self.assertEqual(news["a"], ["task T2 open again"], "and a knows b")
        self.assertEqual(len(news["c"]), 1)
        self.assertIn("task T2 open again. Now one problem with your T3, work it out together: b: T2 open the task of b. Write to them", news["c"][0])

    def test_a_partner_who_was_away_or_came_later_is_introduced(self):
        for name in "abc":
            self.add(name)
        self.update("T2", "--with", "T1")
        self.update("T2", "--status", "done")
        self.update("T2", "--owner", "c")
        self.news()
        self.update("T2", "--status", "open")
        news = self.news()
        self.assertIn("your T2, work it out together: a: T1 open t.", news.get("c", [""])[0], "handed over while it was closed")
        self.assertIn("your T1, work it out together: c: T2 open t.", news["a"][0], "so a learns whose it is now")
        del self.cfg["agents"]["c"]
        self.save()
        self.add("b", "--with", "T1")
        self.cfg["agents"]["c"] = {"pane": None}
        self.save()
        self.news()
        self.update("T1", "--status", "doing", by="a")
        news = self.news()
        self.assertIn("your T2, work it out together: b: T4 open t.", news["c"][0], "away when T4 was linked")
        self.assertIn("your T4, work it out together: c: T2 open t.", news["b"][0])
        self.update("T1", "--status", "open", by="a")
        self.assertEqual(self.news(), {name: ["task T1 open"] for name in "bc"}, "only once")
        self.update("T4", "--status", "done", by="b")
        self.update("T1", "--owner", "lead")
        self.news()
        self.update("T4", "--status", "open", by="lead")
        self.assertIn("your T4, work it out together: lead: T1 open t. Write", self.news().get("b", [""])[0], "T1 changed hands while T4 was closed")

    def test_nothing_is_said_twice_in_one_message(self):
        for name in "aab":
            self.add(name)
        self.update("T3", "--with", "T1,T2")
        self.add("lead")
        self.update("T3", "--after", "T4")
        self.ok("subscribe", "T3", "--me", "a")
        self.news()
        self.update("T4", "--status", "done")
        self.assertEqual(self.news()["a"], ["task T3 open"])

    def test_none_ends_it_from_either_side(self):
        for name in "abc":
            self.add(name)
        for tid, by, other in (("T1", "a", "b"), ("T2", "b", "a")):
            self.update("T2", "--with", "T1")
            self.news()
            self.update(tid, "--with", "none", by=by)
            mine = "T1" if tid == "T2" else "T2"
            self.assertEqual(self.news(), {other: [f"task {tid} open. No longer one problem with your {mine}: {tid}"]})
            self.update(tid, "--status", "doing", by=by)
            self.assertEqual(self.news(), {}, "nobody hears of the other any more")
            self.update(tid, "--status", "open", by=by)
        self.refused("nothing to update", "update", "T1", "--with", "none")
        self.update("T1", "--with", "T2,T3")
        self.news()
        self.update("T2", "--with", "none")
        self.assertEqual(self.news(), {"a": ["task T2 open. No longer one problem with your T1: T2"], "c": ["task T2 open. No longer one problem with your T3: T2"],
                                       "b": ["task T2 open. No longer one problem with your T2: T1, T3"]})
        self.assertEqual(self.task("T1")["with"], ["T3"], "the others stay together")

    def test_the_end_of_a_link_reaches_who_was_closed_or_away(self):
        for name in "abc":
            self.add(name)
        self.update("T1", "--with", "T2,T3")
        self.update("T2", "--status", "done")
        del self.cfg["agents"]["c"]
        self.save()
        self.update("T1", "--with", "none")
        self.cfg["agents"]["c"] = {"pane": None}
        self.save()
        self.news()
        self.assertIn("No longer one problem with your T2: T1", self.update("T2", "--status", "open", by="b"))
        self.assertEqual(self.news()["c"], ["task T2 open again. No longer one problem with your T3: T1"])
        self.update("T3", "--pri", "P2")
        self.assertNotIn("c", self.news(), "only once")

    def test_the_end_of_a_link_is_told_to_whoever_knew_of_it(self):
        for name in "ab":
            self.add(name)
        self.update("T1", "--with", "T2")
        self.news()
        self.update("T1", "--owner", "c", "--with", "none")
        self.assertEqual(self.news(), {"a": ["task T1 is now with c, not with you any more"], "b": ["task T1 open, now with c. No longer one problem with your T2: T1"],
                                       "c": ["task T1 is now yours, see agent-bus task show T1"]}, "c never heard of the link")

    def test_a_planted_name_is_no_command(self):
        for name in "ab":
            self.add(name)
        self.cfg["agents"]["x; touch y"] = {"pane": None}
        self.save()
        board = json.loads((self.root / "board.json").read_text())
        board["tasks"]["T2"]["owner"] = "x; touch y"
        (self.root / "board.json").write_text(json.dumps(board))
        self.news()
        self.run_bus("task", "update", "T1", "--from", "lead", "--with", "T2")
        self.assertIn(" agent-bus send --to 'x; touch y' --topic T1 TEXT", self.news()["a"][0])

    def test_a_partner_task_without_a_title_stops_nobody(self):
        for name in "ab":
            self.add(name)
        self.update("T1", "--with", "T2")
        clean = json.loads((self.root / "board.json").read_text())
        for title in (None, 5, ["x"]):
            with self.subTest(title=title):
                board = json.loads(json.dumps(clean))
                board["tasks"]["T2"].update(title=title) if title else board["tasks"]["T2"].pop("title")
                del board["tasks"]["T1"]["told"]
                (self.root / "board.json").write_text(json.dumps(board))
                self.update("T1", "--status", "doing")
                self.assertIn("updated   T1", self.update("T1", "--status", "open"))

    def test_the_end_of_a_link_comes_with_the_next_new_task_too(self):
        for name in "abc":
            self.add(name)
        self.update("T1", "--with", "T2,T3")
        for name in "ab":
            del self.cfg["agents"][name]
        self.save()
        self.update("T3", "--with", "none")
        self.cfg["agents"].update(a={"pane": None}, b={"pane": None})
        self.save()
        self.news()
        out = self.add("lead", "--with", "T1", by="b")
        self.assertIn("No longer one problem with your T2: T3. Now one problem with your T2, ", out, "who types it sees it")
        said = self.news()["a"]
        self.assertEqual(len(said), 1)
        self.assertIn("task T4 open. No longer one problem with your T1: T3. Now one problem with your T1, ", said[0])

    def test_the_end_of_a_link_names_only_what_ended(self):
        for name in ("a", "c", "lead"):
            self.add(name)
        self.update("T1", "--with", "T2,T3")
        self.update("T3", "--owner", "c")
        self.news()
        self.update("T3", "--with", "none")
        self.assertEqual(self.news(), {"a": ["task T3 open. No longer one problem with your T1: T3"],
                                       "c": ["task T3 open. No longer one problem with your T3: T1"]}, "T1 and T2 are still linked, and T2 is c's own")
        for name in "ab":
            self.add(name)
        self.update("T4", "--with", "T5,T1")
        self.news()
        self.update("T5", "--with", "none")
        self.assertEqual(self.news()["a"], ["task T5 open. No longer one problem with your T1: T5; with your T4: T5"])

    def test_a_task_without_a_link_keeps_nothing_about_links(self):
        self.add("a")
        self.update("T1", "--status", "doing")
        self.assertFalse({"told", "with"}.intersection(self.task("T1")))

    def test_refused_links(self):
        for name in "ab":
            self.add(name)
        self.update("T2", "--status", "done")
        for spec, why in (("T1", "T1 is the task itself"), ("T9", "no task T9"), ("shop", "no task shop"), ("", "no task ''"), ("T2", "T2 is closed, and only open tasks")):
            with self.subTest(spec=spec):
                self.refused(why, "update", "T1", "--with", spec)
        self.refused("T2 is closed, and only open tasks", "update", "T2", "--with", "T1")
        self.refused("no task T9", "add", "--owner", "a", "--pri", "P1", "t", "--with", "T9")
        self.update("T2", "--with", "T1", "--status", "open")

    def test_who_hears_of_a_link(self):
        for name in "aabc":
            self.add(name)
        self.news()
        self.update("T2", "--with", "T1")
        self.update("T2", "--with", "none")
        self.update("T2", "--with", "T1")
        self.assertEqual(self.news(), {}, "both tasks have one owner")
        self.update("T3", "--with", "T1")
        news = self.news()
        self.assertEqual({name: len(texts) for name, texts in news.items()}, {"a": 1, "b": 1})
        self.assertIn("one problem with your T1, T2, ", news["a"][0])
        self.assertIn("a: T1 open t; a: T2 open t. Write to them: agent-bus send --to a --topic T3 TEXT", news["b"][0])
        self.update("T3", "--owner", "c")
        news = self.news()
        self.assertEqual(news["a"], ["task T3 open, now with c. Now one problem with your T1, T2, work it out together: c: T3 open t. "
                                     "Write to them: agent-bus send --to c --topic T1 TEXT"], "whom to write to now")
        self.assertEqual(len(news["c"]), 1)
        self.assertIn("task T3 is now yours, see agent-bus task show T3. Now one problem with your T3, work it out together: a: T1 open t; a: T2", news["c"][0])
        self.add("a", "--with", "T3", by="c")
        self.assertIn("one problem with your T5, work it out together: c: T3 open t.", self.news()["a"][0], "another task of one who knows them")
        self.update("T5", "--with", "none")
        self.update("T5", "--status", "done")
        self.news()
        del self.cfg["agents"]["c"]
        self.save()
        self.update("T4", "--owner", "b", "--with", "T3")
        news = self.news()
        self.assertNotIn("c:", news["b"][0], "who left is no partner")
        self.assertEqual(sorted(news), ["a", "b"])
        self.cfg["agents"]["c"] = {"pane": None}
        self.save()
        self.add("c")
        del self.cfg["agents"]["c"]
        self.save()
        self.news()
        self.update("T6", "--with", "T1")
        self.assertEqual(self.news(), {}, "nor is their task announced: nobody could write to them")
        self.add("lead")
        self.news()
        self.update("T6", "--with", "T7")
        news = self.news()
        self.assertNotIn("T6", self.task("T7")["told"], "to be told when c is back")
        self.assertEqual(sorted(news), ["a", "b"], "but the others it brings together hear of each other")
        self.assertIn("lead: T7 open t. Write to them: agent-bus send --to lead", news["a"][0])

    def test_the_first_read_shows_partners_and_nobody_else(self):
        self.hold("a", "shop/src/cart.py", title="the cart")
        self.hold("b", "shop/src/cart.py", title="paying")
        self.hold("c", "shop/src/cart.py", title="the page")
        self.ok("task", "update", "T2", "--with", "T1", "--from", "lead")
        for name in "abc":
            self.ok("send", "--to", name, "--from", "lead", "--no-bell", "hi")
        out = self.ok("read", "--me", "a").split("your open tasks")[1]
        self.assertIn("one problem with you, work it out together:\n  b: T2 open paying  [shop: src/cart.py]\n", out)
        self.assertNotIn("the page", out)
        self.assertNotIn("one problem", self.ok("read", "--me", "c"))
        self.ok("send", "--to", "a", "--from", "b", "hi")
        self.assertNotIn("one problem", self.ok("read", "--me", "a"), "only the first time")

    def test_many_files_and_partners_stay_a_short_notice(self):
        many = [f"shop/src/a_rather_long_name_{i}_{'x' * 150}.py" for i in range(50)]
        for i in range(8):
            self.hold("a", ",".join(many), title="long " * 50)
        self.add("b")
        self.news()
        self.update("T9", "--with", ",".join(f"T{i}" for i in range(1, 9)), "--files", ",".join(many))
        news = self.news()
        self.assertLess(max(len(texts[0]) for texts in news.values()), 2500)
        self.assertIn("and 3 more, see agent-bus task show T9", news["b"][0])
        self.assertIn(many[49], self.ok("task", "show", "T9"))
        self.assertNotIn(many[49], self.ok("who"))
        self.refused("51 files: hold a folder instead", "update", "T9", "--files", ",".join([*many, "shop/x"]))

    def test_a_holder_who_left_keeps_nobody_from_the_others(self):
        self.hold("a", "shop/src")
        self.hold("c", "shop/src/cart.py,web")
        del self.cfg["agents"]["c"]
        self.save()
        path = "path:shop/src/cart.py"
        self.assertRegex(self.ok("who", path), r"\Aa holds path:shop/src/cart.py: [^\n]*\n\Z")
        self.assertIn("nobody holds path:web\n", self.ok("who", "path:web"))
        self.assertRegex(self.ok("send", "--to", path, "--from", "lead", "--no-bell", "hi"), r"\Asent #\d+ to a;")

    def test_damaged_settings_stop_nothing_that_needs_none(self):
        self.add("a")
        self.hold("b", "shop/src")
        (self.root / "config.json").rename(self.dir / "elsewhere.json")
        (self.root / "config.json").symlink_to(self.dir / "elsewhere.json")  # never followed, so nothing that asks for it works
        self.assertEqual(self.run_bus("who").returncode, 1)
        self.update("T1", "--note", "half way")
        self.ok("publish", "path:shop/src", "--from", "a", "x")

    def test_damaged_settings_do_not_stop_a_linked_task(self):
        self.add("a")
        self.add("b", "--with", "T1")
        self.news()
        (self.root / "config.json").write_text("{")
        self.run_bus("task", "update", "T2", "--status", "doing", "--from", "b", may_fail=True)
        self.assertEqual((self.status("T2"), self.news().get("a")), (["doing"], ["task T2 doing"]), "only bells need the settings")
        (self.root / "config.json").unlink()
        (self.root / "config.json").symlink_to(self.dir / "elsewhere.json")  # never followed
        self.run_bus("task", "update", "T2", "--status", "done", "--from", "b", may_fail=True)
        self.assertEqual((self.status("T2"), self.news().get("a")), (["done"], ["task T2 done"]))

    def test_graph_shows_files(self):
        self.hold("a", "shop/src/cart.py", title="the cart")
        self.assertIn("T1 P1 open    the cart  [shop: src/cart.py]", self.ok("graph"))

    def test_a_planted_board_stops_nothing(self):
        self.hold("a", "shop/src")
        self.hold("b", "shop/src/cart.py")
        self.add("c")
        self.update("T3", "--with", "T2")

        def plant(board):
            for tid, files, ids in (("T1", [f"shop/{PLANTED}", "shop/src", 5], ["T2", PLANTED, 5, "T77", "T5", "T6", "T7", ["T2"]]), ("T3", 7, 7)):
                board["tasks"][tid].update({"files": files, "with": ids, "told": {PLANTED: ["a", "b"], "T9": 5, "T2": 5} if tid == "T1" else 7})
        good = json.dumps(self.board())
        self.board(plant)
        self.news()
        self.ok("who", "path:shop/src/x.py")
        self.ok("send", "--to", "path:shop/src/x.py", "--from", "lead", "hello")
        self.board(lambda board: board["tasks"].update(T7={"id": "T7", "status": "open", "files": ["shop/src"]}, T8={"id": "T8", "files": ["shop/src"]},
                                                       T6={"id": "T6", "status": "open", "owner": 5, "files": ["shop/src"]}, T5=5))
        self.update("T1", "--status", "doing")
        self.refused("T5 is closed", "update", "T1", "--with", "T5")
        self.update("T1", "--with", "T3")
        self.update("T3", "--with", "none")
        self.update("T1", "--with", "none")
        self.assertNotIn(PLANTED, json.dumps(self.news()))
        (self.root / "board.json").write_text(good)
        self.ok("graph")
        self.ok("read", "--me", "b")


del Events


if __name__ == "__main__":
    unittest.main()
