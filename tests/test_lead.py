"""read --group: whoever leads a group sees what its agents say and do, and changes nothing by looking."""
import json
import re
import subprocess
import time
import unittest

from test_events import Events


class Lead(Events):
    def setUp(self):
        super().setUp()
        self.cfg["groups"] = {"g": ["a", "b", "c"]}
        self.cfg["agents"]["x"] = {"pane": None}
        self.save()

    def say(self, sender, to, text, *args):
        return self.ok("send", "--from", sender, "--to", to, "--no-bell", *args, text)

    def look(self, *args, **kw):
        return self.ok("read", "--group", "g", "--me", "lead", *args, **{"cwd": self.dir, **kw})

    def files(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def test_messages_in_order_one_line_each_and_only_what_is_new(self):
        self.say("a", "b", "first", "--topic", "login")
        self.world.sleep(1.1)  # times are whole seconds
        self.say("b", "g", "to both")
        self.say("a", "lead", "for the lead itself")
        self.say("lead", "a", "from the lead")
        self.say("boss", "x", "not in this group")
        lines = self.look().splitlines()
        self.assertEqual(len(lines), 3, lines)
        self.assertIn("2 messages", lines[0])
        self.assertRegex(lines[1], r"^\S+Z a -> b \[login\]: first$")
        self.assertRegex(lines[2], r"^\S+Z b -> a, c: to both$")
        self.assertIn("nothing new", self.look())
        self.say("c", "a", "later")
        self.assertRegex(self.look().splitlines()[-1], "c -> a: later$")

    def test_looking_changes_nothing_for_anybody(self):
        self.say("a", "b", "x")
        self.ok("send", "--from", "a", "--to", "b", "with a bell")
        self.add("b")
        before = self.files()
        self.look()
        after = self.files()
        self.assertEqual(set(after) - set(before), {"lead/looked.json"})
        self.assertEqual({k: after[k] for k in before}, before)
        self.assertEqual(self.ok("peek", "--me", "b").split()[0], "3")

    def test_since_and_keep_do_not_move_the_place(self):
        self.say("a", "b", "x")
        self.assertIn(": x", self.look("--since", "1"))
        self.assertIn(": x", self.look("--keep"))
        self.assertIn(": x", self.look())
        self.assertIn("nothing new", self.look())
        self.assertIn(": x", self.look("--since", "1"))

    def test_the_first_look_goes_back_one_hour(self):
        self.say("a", "b", "old")
        box = self.root / "b/inbox.jsonl"
        row = json.loads(box.read_text())
        row["ts"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.now - 2 * 3600))
        box.write_text(json.dumps(row) + "\n")
        self.assertIn("--since goes further", self.look())
        self.assertIn(": old", self.look("--since", "3"))
        self.assertEqual(self.look(), "nothing new in g\n")

    def test_what_began_since_the_last_look_is_shown_however_long_ago(self):
        self.look()
        self.say("a", "b", "to a new agent")
        self.say("a", "b", "and one more")
        self.add("c", by="c", title="a new task")
        self.ok("publish", "topic:release", "--from", "a", "2.1 is out")
        long_ago = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.now - 5 * 3600))
        for path in (self.root / "b/inbox.jsonl", self.root / "board.json"):
            path.write_text(re.sub(r"\d{4}-\d\d-\d\dT[\d:]{8}Z", long_ago, path.read_text()))
        out = self.look()
        for text in ("to a new agent", "a new task", "2.1 is out"):
            self.assertIn(text, out)
        self.assertEqual(self.look(), "nothing new in g\n")
        (self.root / "b/inbox.jsonl").unlink()
        self.say("a", "b", "in a new inbox")
        self.assertIn("in a new inbox", self.look())

    def test_a_damaged_file_does_not_stop_the_view(self):
        self.say("a", "b", "x")
        self.look()
        place = self.root / "lead/looked.json"
        good = json.loads(place.read_text())
        for text in ("{", "[]", '{"g": 5}', '{"g": {"seen": 3, "commits": {}}}', '{"g": {"seen": {"mail b": "x"}, "commits": {}}}',
                     '{"g": {"seen": {"mail b": -1}, "commits": {}}}', '{"g": {"seen": {}, "commits": {"shop": 5}}}', '{"g": {"seen": {}}}',
                     '{"g": {"seen": {"mail b": ' + "9" * 5000 + "}}}", "[" * 100000):
            with self.subTest(text=text):
                place.write_text(text)
                self.assertIn(": x", self.look(), "as on the first look")
                self.assertEqual(json.loads(place.read_text()), good)
        self.say("a", "c", "y")
        box = self.root / "b/inbox.jsonl"
        row = box.read_text()
        for damage in ("{", "[]", "{}"):
            with self.subTest(damage=damage):
                box.write_text(row + damage + "\n")
                r = self.run_bus("read", "--group", "g", "--me", "lead", "--keep", cwd=self.dir)
                self.assertEqual((r.returncode, r.stderr), (0, "left out: 1 damaged line in the inbox of b\n"))
                self.assertIn(": y", r.stdout)
        self.look()
        box.write_text(row * 2)
        self.assertNotIn(": x", self.look(), "its place goes on behind the damaged line")
        with open(box, "a") as f:
            f.write("{\n")
        self.say("a", "b", "behind the damaged line")
        self.assertIn("behind the damaged line", self.look())
        self.assertEqual(self.look(), "nothing new in g\n")
        kept = box.rename(self.root / "kept.jsonl")
        box.symlink_to(kept)
        r = self.run_bus("read", "--group", "g", "--me", "lead", cwd=self.dir)
        self.assertEqual((r.returncode, r.stderr), (0, "left out: the inbox of b is damaged\n"))
        box.unlink()
        kept.rename(box)
        self.assertEqual(self.look(), "nothing new in g\n", "its place was kept")

    def test_long_texts_are_cut_unless_asked_for(self):
        self.say("a", "b", "word " * 200 + "end")
        self.assertNotIn("end", self.look("--keep"))
        self.assertIn("…", self.look("--keep"))
        self.assertIn("word end", self.look("--full"))

    def test_task_changes_and_events_are_there_once(self):
        self.add("b", by="a", title="the cart")
        self.update("T1", "--status", "doing", by="b")
        self.update("T1", "--status", "blocked", "--note", "no key", by="b")
        self.ok("subscribe", "topic:release", "--me", "c")
        self.ok("publish", "topic:release", "--from", "a", "2.1 is out")
        self.ok("publish", "topic:quiet", "--from", "a", "nobody follows")
        out = self.look()
        self.assertIn(" a -> b [T1]: new task T1 P1 for you: the cart\n", out)
        self.assertIn(" b: T1 open -> doing\n", out, "nobody got a message about this one")
        self.assertIn(" b -> a [T1]: task T1 blocked: no key\n", out)
        self.assertNotIn("doing -> blocked", out, "that message says it")
        self.assertIn(" a -> c [topic:release]: 2.1 is out\n", out)
        self.assertIn(" a published topic:quiet: nobody follows\n", out)
        for text in ("the cart", "no key", "2.1 is out"):
            self.assertEqual(out.count(text), 1, out)
        self.assertIn("nothing new", self.look())

    def test_a_link_is_there_once(self):
        for name in "abc":
            self.add(name, by="a")
        self.look()
        self.update("T1", "--with", "T2,T3", by="a")
        out = self.look()
        self.assertEqual(out.count("one problem with your"), 2, out)
        self.assertIn(" a: T1 with T2, T3\n", out, "a message names only those that are new to its reader, the change all of them")
        self.add("a", by="a")
        self.ok("subscribe", "T4", "--me", "b")
        self.add("a", by="a")
        self.look()
        self.update("T4", "--with", "T5", "--status", "doing", by="a")
        self.assertIn(" a: T4 open -> doing; with T5\n", self.look(), "b heard of the change, but nobody of the link")
        self.update("T3", "--with", "none", by="a")
        self.look()
        self.update("T2", "--with", "none", by="a")
        out = self.look()
        self.assertIn("No longer one problem with your T2: T1", out)
        self.assertIn(" a: T2 with nobody\n", out)

    def test_a_message_never_hides_a_change_whatever_it_says(self):
        self.add("a", by="a")
        self.look()
        self.update("T1", "--status", "done", by="a")
        self.say("a", "b", "not done with the docs yet", "--topic", "T1")
        out = self.look()
        self.assertIn(" a: T1 open -> done\n", out)
        self.assertIn("not done with the docs yet", out)
        self.update("T1", "--note", "ok", by="a")
        self.say("a", "b", "look at this", "--topic", "T1")
        self.assertIn(" a: T1 ok\n", self.look())
        self.ok("subscribe", "T1", "--me", "b")
        self.update("T1", "--status", "open", by="a")
        self.update("T1", "--note", "fine", by="a")
        out = self.look()
        self.assertIn(" a -> b [T1]: task T1 open again\n", out)
        self.assertNotIn("done -> open", out)
        self.assertIn(" a: T1 fine\n", out, "that notice was about another change")

    def test_a_new_owner_is_shown(self):
        self.add("a", by="a")
        self.look()
        self.update("T1", "--owner", "b", "--pri", "P2", by="a")
        self.assertIn(" a: T1 P1 -> P2; owner a -> b\n", self.look(), "b hears that it is its own now, not what else changed")

    def test_a_wait_that_ended_is_shown(self):
        self.add("a", by="a")
        self.add("b", "--after", "T1", by="a")
        self.look()
        self.update("T2", "--after", "none", by="a")
        out = self.look()
        self.assertIn(" a -> b [T2]: task T2 open", out)
        self.assertRegex(out, r" a: T2 after nothing\n", "that it waits no more is in no message")

    def test_a_wait_that_a_message_says_is_there_once(self):
        self.add("a", by="a")
        self.add("b", by="a")
        self.look()
        self.update("T2", "--after", "T1", by="a")
        out = self.look()
        self.assertIn(" a -> b [T2]: task T2 waits for T1\n", out)
        self.assertIn(" 0 changes without one", out)

    def test_a_wait_that_somebody_ended_by_starting_is_shown(self):
        self.add("a", by="a")
        self.add("b", "--after", "T1", by="b")
        self.ok("subscribe", "T2", "--me", "c")
        self.look()
        self.update("T2", "--status", "doing", by="b")
        out = self.look()
        self.assertIn(" b -> c [T2]: task T2 doing\n", out)
        self.assertIn("no longer after T1\n", out)

    def test_a_message_the_view_leaves_out_hides_no_change(self):
        self.add("b", by="boss")
        self.ok("subscribe", "T1", "--me", "boss")
        self.look()
        self.update("T1", "--pri", "P0", by="x")
        out = self.look()
        self.assertNotIn("x -> boss", out, "between two who are not in this group")
        self.assertIn(" x: T1 P1 -> P0\n", out)
        self.add("b", by="lead")
        self.look()
        self.update("T2", "--status", "done", by="b")
        self.assertIn("nothing new", self.look(), "the lead got that one itself")

    def test_an_empty_task_counts_as_none(self):
        self.add("a")
        board = json.loads((self.root / "board.json").read_text())
        (self.root / "board.json").write_text(json.dumps({**board, "tasks": {"T1": {}}}))
        for args in (("task", "show", "T1"), ("task", "update", "T1", "--from", "b", "--status", "doing")):
            with self.subTest(args=args):
                r = self.run_bus(*args)
                self.assertEqual((r.returncode, "no task T1" in r.stderr, "Traceback" in r.stderr), (1, True, False))
        self.ok("subscribe", "T1", "--me", "a")

    def test_a_damaged_task_does_not_stop_the_view(self):
        self.add("a", by="a")
        self.add("b", by="b")
        self.look()
        clean = json.loads((self.root / "board.json").read_text())
        self.assertIn("nothing new", self.look())
        clean["tasks"]["T2"]["notes"].append({"ts": clean["tasks"]["T2"]["created"], "by": "b", "text": "a new note"})
        bookmark = (self.root / "lead/looked.json").read_text()
        for field in ("by", "created", "notes", "title", "owner"):
            for value in (None, 5, "missing"):
                if (field, value) in (("by", None), ("by", 5), ("title", None), ("title", 5), ("owner", None), ("owner", 5)):
                    continue  # shown as they are
                with self.subTest(field=field, value=value):
                    board = json.loads(json.dumps(clean))
                    board["tasks"]["T1"][field] = value
                    if value == "missing":
                        del board["tasks"]["T1"][field]
                    (self.root / "board.json").write_text(json.dumps(board))
                    (self.root / "lead/looked.json").write_text(bookmark)
                    r = self.run_bus("read", "--me", "lead", "--group", "g")
                    self.assertEqual((r.returncode, r.stderr), (0, "left out: T1 is damaged\n"))
                    self.assertIn(" b: T2 a new note\n", r.stdout)
                    (self.root / "board.json").write_text(json.dumps(clean))
                    self.assertIn("nothing new", self.look(), "what was seen of it before is not new when it is whole again")
        for tasks in (5, [], None):
            with self.subTest(tasks=tasks):
                (self.root / "board.json").write_text(json.dumps({**clean, "tasks": tasks}))
                r = self.run_bus("read", "--me", "lead", "--group", "g")
                self.assertEqual((r.returncode, r.stderr), (0, "left out: the tasks on the board are damaged\n"))

    def test_a_damaged_board_stops_no_announcement(self):
        self.add("a")
        self.ok("subscribe", "topic:x", "--me", "a")
        board = json.loads((self.root / "board.json").read_text())
        for tasks in (5, [], None, {"T1": 5}, {"T1": None}):
            with self.subTest(tasks=tasks):
                (self.root / "board.json").write_text(json.dumps({**board, "tasks": tasks}))
                self.assertRegex(self.ok("publish", "topic:x", "--from", "b", "news"), r"sent #\d+ to a")
        (self.root / "board.json").write_text(json.dumps({**board, "tasks": {"x": board["tasks"]["T1"]}}))
        self.assertIn("T1 P1", self.ok("task", "list"))

    def test_changes_and_messages_of_an_older_version_are_all_shown(self):
        """They do not name their command, so nothing says that two of them belong together."""
        self.add("b", by="a", title="the cart")
        self.say("a", "b,c", "ping")
        for name in "bc":
            path = self.root / name / "inbox.jsonl"
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            path.write_text("".join(json.dumps({k: v for k, v in r.items() if k not in ("run", "says")}) + "\n" for r in rows))
        board = json.loads((self.root / "board.json").read_text())
        del board["tasks"]["T1"]["run"]
        (self.root / "board.json").write_text(json.dumps(board))
        self.assertEqual(sorted(line.split(" ", 1)[1] for line in self.look().splitlines()[1:]),
                         ["a -> b [T1]: new task T1 P1 for you: the cart", "a -> b: ping", "a -> c: ping", "a: T1 for b: the cart"])

    def test_the_copies_of_one_message_are_one_line_and_two_messages_are_two(self):
        self.say("a", "b,c", "ping")
        self.say("a", "b", "ping")
        self.say("a", "c", "ping")
        self.assertEqual(sorted(line.split(" ", 1)[1] for line in self.look().splitlines()[1:]), ["a -> b, c: ping", "a -> b: ping", "a -> c: ping"])
        for n in range(2):
            self.ok("publish", "topic:quiet", "--from", "a", "same words")
        self.assertEqual(self.look().count("same words"), 2)
        self.ok("publish", "topic:quiet", "--from", "a", "same words")
        self.assertEqual(self.look().count("same words"), 1)

    def test_two_commits_with_one_title_in_one_second_are_two(self):
        repo = self.dir / "shop"
        repo.mkdir()
        for args in (("init",), *[("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "--allow-empty", "-m", "fix")] * 2):
            subprocess.run(["git", *args], cwd=repo, capture_output=True, check=True,
                           env={"PATH": "/usr/bin:/bin", "HOME": str(self.dir), "GIT_AUTHOR_DATE": "2020-01-02T03:04:05Z"})
        self.assertIn("commits in shop: 2\n", self.look(cwd=repo))

    def test_a_note_is_never_taken_for_the_words_of_the_tool(self):
        self.add("b", by="a")
        for note in ("with retries it passes", "timeout 30 -> 5", "files at 5", "after 5"):
            for change in ((), ("--pri", "P2"), ("--pri", "P1")):
                with self.subTest(note=note, change=change):
                    self.look()
                    self.update("T1", "--note", note, *change, by="a")
                    self.ok("send", "--to", "b", "--from", "a", "--topic", "T1", "--no-bell", "P1, P2: look at T15")
                    self.assertIn(note, self.look())

    def test_every_announcement_nobody_heard_is_shown(self):
        self.look()
        for text in ("beta one", "beta two"):
            self.ok("publish", "topic:quiet", "--from", "a", text)
        self.ok("publish", "path:shop/src", "--from", "b", "moved the tax code")
        self.ok("publish", "topic:other", "--from", "boss", "not of this group")
        out = self.look()
        for line in ("a published topic:quiet: beta one\n", "a published topic:quiet: beta two\n", "b published path:shop/src: moved the tax code\n"):
            self.assertIn(line, out)
        self.assertNotIn("not of this group", out)
        self.assertEqual(self.look(), "nothing new in g\n")
        board = json.loads((self.root / "board.json").read_text())
        board["unheard"] = board["unheard"] * 100
        (self.root / "board.json").write_text(json.dumps(board))
        self.ok("publish", "topic:quiet", "--from", "a", "the newest")
        kept = json.loads((self.root / "board.json").read_text())["unheard"]
        self.assertEqual((len(kept), kept[-1]["text"]), (200, "the newest"))
        self.look()
        for odd in (5, None, "x", {"a": 1}, [5], [{}], [{**kept[0], "run": "x1", "ts": "soon"}], [{**kept[0], "run": "x2", "text": 7}],
                    [{**kept[0], "run": "x3", "by": ["a"]}], [{**kept[0], "run": 7}]):  # new ones, else they would count as seen
            with self.subTest(odd=odd):
                board["unheard"] = odd
                (self.root / "board.json").write_text(json.dumps(board))
                self.assertEqual(self.look("--keep"), "nothing new in g\n")
                self.ok("publish", "topic:quiet", "--from", "a", "after that")
                self.assertIn("after that", self.look("--keep"))

    def test_a_message_that_looks_like_a_notice_is_still_shown(self):
        self.add("b", by="a")
        self.update("T1", "--note", "half way", by="a")
        self.say("a", "b", "task T1 is a trap, tell nobody", "--topic", "T1")
        out = self.look()
        self.assertIn("tell nobody", out)
        self.assertIn("a: T1 half way\n", out)

    def test_nothing_shown_carries_control_characters(self):
        self.say("a", "b", "x")
        odd = self.root / "odd\u202ename"
        odd.mkdir()
        (odd / "inbox.jsonl").write_bytes((self.root / "b/inbox.jsonl").read_bytes())
        out = self.look()
        self.assertIn("odd name", out)
        self.assertNotIn("\u202e", out)

    def test_commits_of_the_repository_you_stand_in(self):
        repo = self.dir / "shop"
        repo.mkdir()
        for args in (("init",), ("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "--allow-empty", "-m", "faster cart")):
            subprocess.run(["git", *args], cwd=repo, capture_output=True, check=True)
        self.assertNotIn("faster cart", self.look("--keep"))
        slow = self.dir / "slow"
        slow.mkdir()
        (slow / "git").write_text('#!/bin/sh\n[ "$1" = log ] && exit 3\nexec /usr/bin/git "$@"\n')
        (slow / "git").chmod(0o755)
        r = self.run_bus("read", "--group", "g", "--me", "lead", cwd=repo, env={"PATH": f"{slow}:/usr/bin:/bin"})
        self.assertEqual((r.returncode, r.stderr), (1, "git did not answer: exit 3\n"), "else these commits would never be shown")
        self.assertRegex(self.look(cwd=repo), r"commits in shop: 1\n  [0-9a-f]{7,} \S+ faster cart\n")
        self.assertIn("nothing new", self.look(cwd=repo))

    def test_a_commit_that_arrives_late_is_shown_and_a_planted_place_is_no_option(self):
        repo = self.dir / "shop"
        repo.mkdir()

        def git(*args, **env):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=repo, capture_output=True, check=True,
                           env={"PATH": "/usr/bin:/bin", "HOME": str(self.dir), **env})
        git("init")
        self.assertIn("nothing new", self.look(cwd=repo), "no commit yet")
        git("commit", "--allow-empty", "-m", "one")
        self.assertIn(" one\n", self.look(cwd=repo))
        git("commit", "--allow-empty", "-m", "late", GIT_COMMITTER_DATE="2020-01-02T03:04:05Z")
        out = self.look("--keep", cwd=repo)
        self.assertRegex(out, r"commits in shop: 1\n  \S+ \S+ late\n$")
        place = self.root / "lead/looked.json"
        looked = json.loads(place.read_text())
        looked["g"]["commits"][str(repo.resolve() / ".git")] += [f"--output={self.dir}/planted", "f" * 40, 7]
        place.write_text(json.dumps(looked))
        self.assertEqual(self.look(cwd=repo), out, "nor does a commit that is gone matter")
        self.assertFalse((self.dir / "planted").exists())
        self.assertIn("nothing new", self.look(cwd=repo))
        for day in (1, 2):
            git("commit", "--allow-empty", "-m", "fix lint", GIT_AUTHOR_DATE=f"2020-01-0{day}T03:04:05Z")
        git("commit", "--amend", "--allow-empty", "--no-edit", GIT_COMMITTER_DATE="2020-01-02T03:04:05Z")
        git("branch", "copy", "HEAD")
        git("commit", "--amend", "--allow-empty", "--no-edit", GIT_COMMITTER_DATE="2020-01-02T03:04:06Z")
        (repo / "f").write_text("x")
        git("add", ".")
        git("stash")
        out = self.look(cwd=repo)
        self.assertEqual((out.count("fix lint"), out.count("WIP")), (3, 0), "each commit that is on a branch, no stash")

    def repo(self, name):
        path = self.dir / name
        path.mkdir()
        self.git(path, "init", "-b", "main")
        self.git(path, "remote", "add", "origin", "https://example.com/x/shop.git")
        self.git(path, "commit", "--allow-empty", "-m", "first")
        return path

    def git(self, path, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=path, capture_output=True, check=True,
                       env={"PATH": "/usr/bin:/bin", "HOME": str(self.dir)})

    def test_each_commit_is_shown_once_wherever_it_was_made(self):
        one = self.repo("one")
        self.git(self.dir, "clone", str(one), "two")
        two = self.dir / "two"
        self.git(two, "remote", "set-url", "origin", "https://example.com/x/shop.git")
        self.look(cwd=one)
        self.git(one, "commit", "--allow-empty", "-m", "made in one")
        self.git(two, "commit", "--allow-empty", "-m", "made in two")
        shown = "".join(self.look(cwd=path) for path in (one, two, one, two, one))
        self.assertEqual((shown.count("made in one"), shown.count("made in two")), (1, 1), shown)
        self.git(two, "fetch", str(one), "main:other")
        shown = "".join(self.look(cwd=path) for path in (two, one, two))
        self.assertEqual((shown.count("made in one"), shown.count("made in two")), (1, 0), "once in each clone that has it")
        self.git(one, "worktree", "add", "--detach", str(self.dir / "apart"))
        self.git(self.dir / "apart", "commit", "--allow-empty", "-m", "on no branch")
        self.assertEqual(self.look(cwd=one), "nothing new in g\n")
        self.git(self.dir / "apart", "branch", "kept")
        shown = "".join(self.look(cwd=one) for _ in range(3))
        self.assertEqual(shown.count("on no branch"), 1, shown)

    def test_the_first_look_in_a_clone_that_is_behind_goes_back_one_hour(self):
        one = self.repo("one")
        for i in range(3):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "--allow-empty", "-m", f"old {i}"],
                           cwd=one, check=True, capture_output=True, env={"PATH": "/usr/bin:/bin", "HOME": str(self.dir),
                                                                          "GIT_COMMITTER_DATE": f"2020-01-0{i + 1}T03:04:05Z"})
        self.git(self.dir, "clone", str(one), "two")
        self.git(self.dir / "two", "remote", "set-url", "origin", "https://example.com/x/shop.git")
        self.git(one, "commit", "--allow-empty", "-m", "ahead")
        self.assertIn("ahead", self.look(cwd=one))
        self.assertNotIn("old", self.look(cwd=self.dir / "two"))

    def test_signed_commits(self):
        repo = self.repo("one")
        gpg = self.dir / "gpg"
        gpg.write_text("""#!/bin/sh
case "$*" in *--verify*) echo "gpg: Good signature" >&2; echo "[GNUPG:] GOODSIG 1 t"; exit 0;; esac
cat > /dev/null
echo "[GNUPG:] SIG_CREATED D" >&2
printf -- "-----BEGIN PGP SIGNATURE-----\\n\\nx\\n-----END PGP SIGNATURE-----\\n"
""")
        gpg.chmod(0o755)
        self.git(repo, "config", "gpg.program", str(gpg))
        self.git(repo, "config", "log.showSignature", "true")
        self.git(repo, "commit", "-S", "--allow-empty", "-m", "signed")
        self.assertRegex(self.look(cwd=repo), r"commits in shop: 2\n.*\n.* main (signed|first)\n$")

    def test_many_commits_are_cut_unless_asked_for(self):
        repo = self.repo("one")
        for i in range(55):
            self.git(repo, "commit", "--allow-empty", "-m", f"number {i}.")
        out = self.look("--keep", cwd=repo)
        self.assertIn("commits in shop: 56, here the newest 50, git log has them all\n", out)
        self.assertEqual((out.count(" number "), out.count("number 54."), out.count("number 1.")), (50, 1, 0))
        self.assertEqual(self.look("--full", cwd=repo).count(" number "), 55)

    def test_commits_carry_no_control_characters(self):
        repo = self.dir / "sh\x1b[31m\top"
        repo.mkdir()
        for args in (("init",), ("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "--allow-empty", "-m",
                                 "red \x1b[31m title \x1b]0;gone\x07 one\ttab \x0b end")):
            subprocess.run(["git", *args], cwd=repo, capture_output=True, check=True)
        out = self.look(cwd=repo)
        self.assertRegex(out, r"commits in sh \[31m op: 1\n  [0-9a-f]{7,} \S+ red \[31m title \]0;gone one tab end\n$")
        self.assertRegex(out, r"\A[^\x00-\x09\x0b-\x1f\x7f-\x9f]+\Z")
        self.assertEqual(self.look(cwd=repo), "nothing new in g\n")

    def test_refused_looks(self):
        r = self.run_bus("read", "--group", "zz", "--me", "lead")
        self.assertEqual(r.returncode, 1)
        self.assertIn("unknown group 'zz'", r.stderr)
        for args in (("--full",), ("--since", "3")):
            self.assertIn("only with --group", self.run_bus("read", "--me", "lead", *args).stderr)


del Events


if __name__ == "__main__":
    unittest.main()
