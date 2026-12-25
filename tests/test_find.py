"""Somebody looks for what was said, perhaps long ago: in the letters that they may read, and in the tasks."""
import json
import os
import re
import shlex
from unittest.mock import patch

from test_name_back import Window, sid
from test_two_projects import Projects


class Find(Projects):
    def setUp(self):
        super().setUp()
        self.lead, self.coder, self.tester = (Window(self, n, str(self.shop)) for n in (1, 2, 3))
        self.coder.run("join", "coder", "--here", "--group", "team")
        self.tester.run("join", "tester", "--here", "--group", "team")
        self.lead.run("join", "lead", "--here", "--leads", "team")
        self.root, = self.bus.glob("@shop-*")

    def hits(self, window, *args):
        out, err = window.run("find", *args)
        self.assertEqual(err, "")
        return [line for line in out.splitlines() if re.match(r"\S+#\d+ |T\d+ ", line)]

    def test_letters_of_long_ago_and_tasks(self):
        """Read and archived two months ago; and in a note of a task that is done. Each word has to be there."""
        self.lead.run("send", "--to", "coder", "--topic", "login", "Retry the login three times, then give up")
        self.coder.run("read")
        self.coder.run("send", "--to", "lead", "I will change the RETRY of the login")  # a promise that it sent
        self.coder.run("task", "add", "--owner", "coder", "--pri", "P1", "login page")
        self.coder.run("task", "update", "T1", "--status", "done", "--note", "the retry stands in auth.py")
        self.later(60 * 86400)
        self.lead.run("send", "--to", "coder", "--no-bell", "good morning")
        self.coder.run("read")
        self.assertTrue([*(self.root / "coder").glob("inbox-*.jsonl")])
        found = self.hits(self.coder, "retry", "login")
        self.assertEqual([re.sub(r"\S+Z", "<time>", hit) for hit in found], [
            "T1 <time> coder: open -> done; the retry stands in auth.py", "lead#1 <time> coder -> lead: I will change the RETRY of the login",
            "coder#1 <time> lead -> coder [login]: Retry the login three times, then give up"])
        self.assertEqual(self.hits(self.coder, "retry logout"), [])
        self.assertIn("nothing found in", self.coder.run("find", "retry logout")[0])

    def test_who_may_find_what(self):
        self.coder.run("send", "--to", "tester", "--no-bell", "the secret plan")
        Window(self, 5, str(self.blog)).join("other").run("send", "--to", "you", "--no-bell", "their secret plan")
        third = Window(self, 4, str(self.shop))
        third.run("join", "third", "--here")
        self.assertEqual([len(self.hits(w, "secret")) for w in (self.coder, self.tester, self.lead, third)], [1, 1, 1, 0])
        for name in {"AGENT_BUS_NAME": "you"}, {}:  # only without a chat around it is a person who asks
            r = self.run_bus("find", *([] if name else ["--me", "you"]), "secret", env={"CLAUDE_CODE_SESSION_ID": sid(4), **name})
            self.assertIn("nothing found", r.stdout)
        at_a_terminal = self.typed("find", "secret", cwd=self.shop)
        self.assertRegex(at_a_terminal, r"^tester#1 \S+ coder -> tester: the secret plan\n")
        self.assertNotIn("their", at_a_terminal)
        self.assertRegex(self.tester.run("read")[0], "the secret plan")  # it is still unread

    def test_one_letter_whole(self):
        """The hit shows the place in a long letter. What was agreed stands in the next one."""
        self.lead.run("send", "--to", "coder", "--no-bell", "first")
        self.lead.run("send", "--to", "coder", "--no-bell", "x " * 600 + "the retry goes out " + "y " * 100)
        self.coder.run("send", "--to", "tester", "--no-bell", "between")
        self.coder.run("send", "--to", "lead", "--no-bell", "agreed, do it")
        hit, = self.hits(self.coder, "retry")
        self.assertIn("x the retry goes out y", hit)
        self.assertLess(len(hit), 300)
        command, = re.findall(r"find --letter '(coder#2)'$", self.coder.run("find", "retry")[0], re.M)  # some shells read a bare # otherwise
        said = self.coder.run("find", "--letter", command)[0].splitlines()
        self.assertEqual([line[0] for line in said], [" ", ">", " "])
        self.assertRegex(said[0] + said[2], "first.*agreed, do it$")
        self.assertIn("x " * 600 + "the retry goes out", said[1])
        self.assertRegex(self.coder.run("read")[0], "(?s)first.*the retry goes out")  # nothing was marked
        self.assertEqual(self.tester.run("find", "--letter", command), ("", f"no letter {command} that you can read\n"))

    def test_ten_at_once(self):
        for n in range(23):
            self.lead.run("send", "--to", "coder", "--no-bell", f"plan {n}")
        out, seen = self.coder.run("find", "plan")[0], []
        for _ in range(3):
            seen += re.findall(r"plan (\d+)$", out, re.M)
            more = re.search(r"^(\d+) older: \S+ (find --skip \d+ plan)$", out, re.M)
            out = self.coder.run(*more[2].split())[0] if more else ""
        self.assertEqual((seen, more), ([str(n) for n in reversed(range(23))], None))
        self.assertIn("23 found, no more after these", self.coder.run("find", "--skip", "50", "plan")[0])
        self.assertIn("give a number from 0 on", self.coder.run("find", "--skip", "-3", "plan")[1])

    def test_the_commands_that_are_shown_run_as_they_stand(self):
        """Also for whoever says a name by hand, and with a word that looks like an option."""
        for n in range(12):
            self.lead.run("send", "--to", "coder", "--no-bell", f"use --no-bell {n}")
        out = self.ok("find", "--me", "coder", "--", "--no-bell", cwd=self.shop)
        shown = [shlex.split(line.split(": ", 1)[1])[1:] for line in out.splitlines() if re.search(r": \S*agent-bus find ", line)]
        self.assertEqual([command[:3] for command in shown], [["find", "--me", "coder"]] * 2)
        self.assertRegex(self.ok(*shown[0], cwd=self.shop), "(?m)^> .*use --no-bell 11$")
        self.assertEqual(len(re.findall("use --no-bell", self.ok(*shown[1], cwd=self.shop))), 2)

    def test_what_went_to_another_project(self):
        """The letter lies there. A line stays here with whoever sent it, and it is theirs whatever the projects are called later."""
        other = Window(self, 5, str(self.blog)).join("other")
        self.coder.run("send", "--to", "other@blog", "how do you retry?")
        other.run("send", "--to", "coder@shop", "three times")
        other.run("send", "--to", "other", "--no-bell", "retry is a secret of blog")
        self.assertRegex("".join(self.hits(self.coder, "retry")), r"^coder/sent#1 \S+ coder -> other@blog: how do you retry\?$")
        self.assertRegex(self.coder.run("find", "--letter", "coder/sent#1")[0], r"^> .*how do you retry\?\n  .*other@blog -> coder: three times\n$")
        self.assertRegex(self.typed("find", "retry", cwd=self.shop), r"^coder/sent#1 .*how do you retry\?\none letter whole")
        self.assertEqual(self.hits(self.tester, "retry"), [])
        store = self.shop.rename(self.shop.parent / "store")
        writer, namesake = Window(self, 6, str(store)), Window(self, 7, str(self.folder("work/shop")))
        self.assertIn("coder is updated", writer.run("join", "coder", "--here", "--take", "--bus", "shop")[0])
        namesake.join("coder")
        self.assertEqual([len(self.hits(window, "retry")) for window in (writer, namesake)], [1, 0])

    def test_the_answers_to_a_letter_to_two(self):
        """Of whoever answers first. A line that was written by half, for the disk was full, hides no other."""
        one, two = (Window(self, n, str(self.blog)).join(name) for n, name in enumerate(("one", "two"), 5))
        self.coder.run("send", "--to", "one@blog,two@blog", "who can review?")
        two.run("send", "--to", "coder@shop", "two can")
        one.run("send", "--to", "coder@shop", "one can")
        self.assertRegex(self.coder.run("find", "--letter", "coder/sent#1")[0], r"^> .*who can review\?\n  .*two@blog -> coder: two can\n$")
        with open(self.root / "coder/sent.jsonl", "a") as f:
            f.write('{"ts": "2026-12-')
        self.coder.run("send", "--to", "one@blog", "a later review")
        out, err = self.coder.run("find", "review")
        self.assertEqual((re.findall(r"^coder/sent#(\d)", out, re.M), err), (["4", "1"], "left out: letters that coder sent to other projects, sent.jsonl is damaged\n"))

    def test_each_letter_that_arrived_is_noted(self):
        """Also when another one of the same command did not arrive. What happens over there later changes nothing here."""
        for n, name in enumerate(("one", "two"), 5):
            Window(self, n, str(self.blog)).run("join", name, "--here", "--group", "crew")
        Window(self, 7, str(self.folder("code/lab"))).run("join", "three", "--here", "--group", "crew", "--bus", "blog")  # each is called as it can be answered
        blog, = self.bus.glob("@blog-*")
        self.coder.run("send", "--to", "two@blog", "we retry once")
        (blog / "two/inbox.jsonl").unlink()  # its letters begin with number 1 again
        self.coder.run("send", "--to", "one@blog,two@blog", "hello")
        self.assertRegex("".join(self.hits(self.coder, "hello")), r"^coder/sent#2 \S+ coder -> one@blog, two@blog: hello$")
        (blog / "one/inbox.jsonl").chmod(0)
        self.assertIn("FAILED for one", self.coder.run("send", "--to", "crew@blog", "we retry twice")[1])
        self.assertEqual([re.sub(r"\S+Z", "<time>", hit) for hit in self.hits(self.coder, "retry")],
                         ["coder/sent#4 <time> coder -> three@lab, two@blog: we retry twice", "coder/sent#1 <time> coder -> two@blog: we retry once"])
        self.assertRegex(self.coder.run("find", "--letter", "coder/sent#1")[0], "(?m)^> .*we retry once$")
        (self.root / "coder/sent.jsonl").chmod(0)
        out, err = self.coder.run("send", "--to", "two@blog", "again")
        self.assertRegex(out, "^sent #3 to two;")
        self.assertRegex(err, r"^`find` will not show this letter: .*sent.jsonl.*/@shop-.*\n$")  # the folder that has to be opened

    def test_letters_of_one_second(self):
        """They come in the order in which they were written, also when one of them went to a group."""
        self.lead.run("send", "--to", "tester", "--no-bell", "hello")
        for n in range(11):
            self.run_bus("send", "--to", "coder,tester" if n == 9 else "coder", "--no-bell", f"step {n}", env={"CLAUDE_CODE_SESSION_ID": sid(1)})
        self.assertEqual([hit.split()[-1] for hit in self.hits(self.coder, "step")], [str(n) for n in range(10, 0, -1)])
        self.assertEqual([line.split()[-1] for line in self.coder.run("find", "--letter", "coder#10")[0].splitlines()], ["8", "9", "10"])

    def test_words_of_any_form_and_what_is_damaged(self):
        self.lead.run("send", "--to", "coder", "--no-bell", "die Größe der U\u0308bersicht (a+b)*")
        for words in "GRÖSSE", "übersicht", "(a+b)*":
            self.assertEqual(len(self.hits(self.coder, words)), 1, words)
        self.lead.run("send", "--to", "coder", "--no-bell", "ß" * 200 + " a street")  # each of them counts as two letters when case does not
        self.assertIn(" a street", self.hits(self.coder, "street")[0])
        self.lead.run("task", "add", "--owner", "coder", "--pri", "P1", "a page")
        self.assertRegex(self.hits(self.coder, "T1 page")[0], "^T1 ")
        self.assertEqual(self.coder.run("find", "--letter", "coder#None")[1], "no letter coder#None that you can read\n")
        board = json.loads((self.root / "board.json").read_text())
        for tasks, said in ({"T1": None, "T2": board["tasks"]["T1"]}, "T1 is damaged"), ([], "the tasks on the board are damaged"):
            (self.root / "board.json").write_text(json.dumps({**board, "tasks": tasks}))
            out, err = self.coder.run("find", "die größe")
            self.assertIn("Größe", out)
            self.assertEqual(err, f"left out: {said}\n")

    def test_a_damaged_line_hides_no_letter(self):
        """A command was stopped while it wrote, or somebody changed the file by hand. The letters round it keep their numbers."""
        box = self.root / "coder/inbox.jsonl"
        self.lead.run("send", "--to", "coder", "--no-bell", "retry once")
        for n, line in enumerate(('{"ts": "2026-12-', "[]", "5", "{}", "[" * 100000), 1):
            with self.subTest(line[:20]):
                with open(box, "a") as f:
                    f.write(line + "\n")
                self.lead.run("send", "--to", "coder", "--no-bell", f"retry {n + 1} times")
                out, err = self.coder.run("find", "retry")
                self.assertEqual(re.findall(r"^coder#(\d+)", out, re.M), [str(i) for i in range(2 * n + 1, 0, -2)])
                self.assertEqual(err, f"left out: {n} damaged line{'s' if n > 1 else ''} in the inbox of coder\n")
        self.assertRegex(self.coder.run("find", "--letter", "coder#3")[0], r"^  .* retry once\n> .* retry 2 times\n  .* retry 3 times\n$")

    def test_a_change_of_a_task_is_found_once(self):
        """Its notice says the same as the task."""
        self.lead.run("task", "add", "--owner", "coder", "--pri", "P1", "retry login")
        self.lead.run("task", "update", "T1", "--owner", "tester", "--note", "retry is hers now")
        self.assertEqual(len(self.hits(self.lead, "retry")), 1)

    def test_many_letters_open_each_file_once(self):
        """20,000 letters: what takes time is to read them, so nothing is read twice."""
        for name in "coder", "tester":
            rows = [{"n": n, "ts": "2026-10-01T00:00:00Z", "from": "lead", "to": name, "topic": "", "urgent": False, "text": f"letter {n} of {name}"} for n in range(1, 10001)]
            (self.root / name).mkdir(exist_ok=True)
            (self.root / name / "inbox-2026-10.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
            (self.root / name / "inbox.jsonl").write_text("# the first 10000 messages are in inbox-YEAR-MONTH.jsonl; an older agent-bus cannot read this file\n" + "\n" * 9999)
        opened, real = [], os.open

        def count(path, *args, **kw):
            opened.append(os.path.basename(path))
            return real(path, *args, **kw)

        with patch("os.open", count):
            hit, = self.hits(self.lead, "letter 9999 of tester")
        self.assertTrue(hit.startswith("tester#9999 "))
        self.assertEqual(opened.count("inbox-2026-10.jsonl"), 2)


class FindAfterAMove(Projects):
    """An agent went to the bus of another project. What was said before lies on its old bus, where nobody is any more."""

    def setUp(self):
        super().setUp()
        self.lead = self.claude(2, self.blog, "lead")
        self.lead.run("join", "lead", "--here", "--leads", "all")
        self.mover = self.claude(1, self.shop, "mover")
        self.typed("send", "--to", "mover", "--no-bell", "the harbour shall be blue", cwd=self.shop)
        self.mover.run("send", "--to", "you", "the harbour is blue then")
        self.mover.run("send", "--to", "lead@blog", "our harbour is blue")
        self.mover.run("task", "add", "--owner", "mover", "--pri", "P1", "paint it")
        self.mover.run("task", "update", "T1", "--status", "done", "--note", "agreed, a blue harbour")
        self.typed("read", cwd=self.shop)
        self.mover.run("read")
        self.old, = self.bus.glob("@shop-*")

    def move(self, place, *gone):
        """`gone`: those whom somebody took out of the config by hand, for only the last agent of a project may go."""
        for name in gone:
            for path in self.bus.glob("@*/config.json"):
                cfg = json.loads(path.read_text())
                cfg["agents"].pop(name, None)
                path.write_text(json.dumps(cfg))
        out, err = self.mover.run("join", "mover", "--here", "--bus", place)
        self.assertIn("mover joined", out, err)

    @staticmethod
    def found(out):
        return sorted(re.sub(r" \S+Z", "", line, count=1) for line in out.splitlines() if re.match(r"\S+#\d+ |T\d+\S* ", line))

    def test_the_same_as_before(self):
        """The letters that it got and wrote, and the tasks, called so that nothing of the new project is meant. Not whoever leads it now."""
        self.assertEqual(self.found(self.mover.run("find", "harbour")[0]), [
            "T1 mover: open -> done; agreed, a blue harbour", "mover#1 you -> mover: the harbour shall be blue", "mover/sent#1 mover -> lead@blog: our harbour is blue",
            "you#1 mover -> you: the harbour is blue then"])
        self.lead.run("task", "add", "--owner", "lead", "--pri", "P1", "a harbour for blog")
        self.move("blog")
        old = ["T1@shop mover@shop: open -> done; agreed, a blue harbour", "mover@shop#1 you@shop -> mover@shop: the harbour shall be blue",
               "you@shop#1 mover@shop -> you@shop: the harbour is blue then"]
        sent, new, got = "mover@shop/sent#1 mover@shop -> lead@blog: our harbour is blue", "T1 lead: a harbour for blog", "lead#1 mover@shop -> lead: our harbour is blue"
        for _ in range(2):
            self.assertEqual(self.found(self.mover.run("find", "harbour")[0]), sorted([*old, sent, new]))
            self.mover.run("join", "mover", "--here")
        self.assertRegex(self.mover.run("find", "--letter", "mover@shop#1")[0],
                         r"^> \S+ you@shop -> mover@shop: the harbour shall be blue\n  \S+ mover@shop -> you@shop: the harbour is blue then\n$")
        self.assertIn("mover@shop/sent#1", self.mover.run("find", "our")[0].splitlines()[-1])
        self.assertEqual(self.found(self.lead.run("find", "harbour")[0]), sorted([new, got]))
        self.lead.run("join", "lead", "--here", "--group", "team")
        self.mover.run("join", "mover", "--here", "--group", "team")
        self.lead.run("send", "--to", "mover", "--no-bell", "welcome")
        self.mover.run("send", "--to", "you", "their colour is green")
        said = self.lead.run("read", "--group", "team", "--since", "48")[0]
        self.assertEqual(re.findall(r"^\S+Z (.* -> .*)$", said, re.M), ["mover -> you: their colour is green"], said)
        self.assertEqual(self.found(self.lead.run("find", "--me", "mover", "harbour")[0]), [new])
        for folder in self.shop, self.blog:
            self.assertEqual(self.found(self.typed("find", "harbour", cwd=folder)), sorted([*old, new, got]))  # each letter once

    def test_the_whole_task(self):
        """The hit shows a piece of one note. All of them can be read, by the same ones."""
        for note in "the first word", "x " * 300 + "the retry goes out", "and the last":
            self.mover.run("task", "update", "T1", "--note", note)
        self.move("blog")
        self.assertEqual([hit.split(":")[0] for hit in self.found(self.mover.run("find", "T1@shop")[0])], ["T1@shop mover@shop"])
        self.assertIn("nothing found", self.mover.run("find", "shop")[0])  # that is no word of the task
        for said in (self.mover.run("task", "show", "T1@shop")[0], self.ok("task", "show", "T1@shop", "--me", "mover", cwd=self.blog), *(self.typed("task", "show", "T1@shop", cwd=folder) for folder in (self.shop, self.blog))):
            self.assertRegex(said, "(?s)^T1@shop P1 .*paint it.*blue harbour\n.*the first word\n.*" + "x " * 300 + "the retry goes out\n.*and the last\n")
        self.assertEqual([window.run("task", "show", tid) for window, tid in ((self.lead, "T1@shop"), (self.mover, "T1@lab"), (self.mover, "T9@shop"))],
                         [("", f"no task {tid}; see agent-bus task list --all\n") for tid in ("T1@shop", "T1@lab", "T9@shop")])

    def test_whose_names_stand_in_an_old_task(self):
        """Another kim is in the new project: who reads the old task must not write to that one."""
        kim = self.claude(4, self.shop, "kim")
        kim.run("task", "add", "--owner", "kim", "--pri", "P1", "the door")
        self.mover.run("task", "update", "T1", "--status", "open")
        kim.run("task", "update", "T1", "--with", "T2", "--note", "kim has looked")
        self.mover.run("task", "update", "T2", "--note", "mover has looked")
        for tid in "T1", "T2":
            self.mover.run("task", "update", tid, "--status", "done")
        self.mover.run("read")
        self.move("blog", "kim")
        self.claude(5, self.blog, "kim")
        for file, change in ("board.json", lambda board: board["tasks"]["T2"].update(status="open")), ("config.json", lambda cfg: cfg["agents"].update(kim={"pane": None})):
            there = json.loads((self.old / file).read_text())
            change(there)  # somebody goes on there
            (self.old / file).write_text(json.dumps(there))
        for tid, other, owner, its in ("T1", "T2", "mover", "kim"), ("T2", "T1", "kim", "mover"):
            said, err = self.mover.run("task", "show", f"{tid}@shop")
            self.assertEqual((re.findall(r"\b(?:kim|mover)\b(?!@shop| has looked)", said), err), ([], ""), said)
            self.assertRegex(said, rf"(?s)^{tid}@shop P1 +{owner}@shop .*\nadded by {owner}@shop at .* {its}@shop: (with T2; )?{its} has looked\n")
        self.assertIn("one problem with:\n  kim@shop: T2@shop open the door\n", self.mover.run("task", "show", "T1@shop")[0])
        self.assertRegex(self.ok("task", "add", "--owner", "kim", "--pri", "P1", "--from", "kim", "here", cwd=self.blog)
                         + self.ok("task", "show", "T1", cwd=self.blog), r"(?s)T1 P1 +kim .*\nadded by kim at ")

    def test_two_that_have_the_same_name(self):
        """The project had two buses one after the other; and a project can be called like the file of what was sent."""
        self.move("blog")
        self.mover.run("join", "mover", "--here", "--bus", "own")
        self.lead.run("send", "--to", "mover@shop", "--no-bell", "a second harbour")
        self.mover.run("read")
        self.mover.run("task", "add", "--owner", "mover", "--pri", "P1", "the second harbour")
        self.mover.run("task", "update", "T1", "--status", "done")
        self.move("blog")
        found = self.found(self.mover.run("find", "harbour")[0])
        self.assertEqual([hit.split()[0] for hit in found], ["T1@shop", "T1@shop+2", "mover@shop#1", "mover@shop+2#1", "mover@shop/sent#1", "you@shop#1"])
        for name, text in ("mover@shop#1", "the harbour shall be blue"), ("mover@shop+2#1", "a second harbour"):
            self.assertRegex(self.mover.run("find", "--letter", name)[0], f"(?m)^> .*{text}$")
        for tid, text in ("T1@shop", "paint it"), ("T1@shop+2", "the second harbour"):
            self.assertIn(text, self.mover.run("task", "show", tid)[0])
        bob, _ = self.claude(5, self.folder("code/work/sent"), "bob"), self.claude(6, self.folder("code/oss/sent"), "tim")
        self.lead.run("send", "--to", "bob@work/sent", "--no-bell", "a third one")
        bob.run("read")
        bob.run("join", "bob", "--here", "--bus", "blog")
        self.assertEqual(self.found(self.typed("find", "third", cwd=self.blog)), ["bob@work/sent#1 lead@blog -> bob@work/sent: a third one"])
        self.claude(3, self.folder("code/lab"), "rob")
        self.move("lab", "lead", "bob")
        self.assertEqual(self.found(self.mover.run("find", "harbour")[0]), found)  # somebody may have written the names down

    def test_a_board_that_is_damaged_there(self):
        self.move("blog")
        for damage in "{", "[]", "null", "[" * 100000:
            (self.old / "board.json").write_text(damage)
            out, err = self.mover.run("find", "harbour")
            self.assertEqual(len(self.found(out)), 3)
            self.assertRegex(err, "^left out: the tasks o.*\n$")
        note, = self.bus.glob("@blog-*/mover/before.json")
        for damage in "{", "[" * 100000, "[5]":
            note.write_text(damage)
            self.assertEqual(self.mover.run("find", "harbour")[1], "left out: what mover wrote and got before it came here, its before.json is damaged\n")

    def test_nothing_of_whoever_has_that_name_there_later(self):
        self.move("blog")
        self.later(60)
        late = self.world.time.strftime("%Y-%m-%dT%H:%M:%SZ", self.world.time.gmtime(self.now))
        with open(self.old / "mover/inbox.jsonl", "a") as f:
            f.write(json.dumps({"ts": late, "from": "kim", "to": "mover", "topic": "", "text": "a purple harbour"}) + "\n")
        board = json.loads((self.old / "board.json").read_text())
        board["tasks"]["T1"]["notes"].append({"ts": late, "by": "kim", "text": "now the harbour is purple"})
        board["tasks"]["T2"] = {**board["tasks"]["T1"], "id": "T2", "title": "a harbour", "created": late, "notes": []}
        (self.old / "board.json").write_text(json.dumps(board))
        self.assertEqual(len(self.found(self.mover.run("find", "blue", "harbour")[0])), 4)
        for word in "purple", "T2":
            self.assertIn("nothing found", self.mover.run("find", word)[0])
            self.assertIn("nothing found", self.typed("find", word, cwd=self.blog))
        self.assertNotIn("purple", self.mover.run("task", "show", "T1@shop")[0])
        self.assertIn("no task T2@shop", self.mover.run("task", "show", "T2@shop")[1])

    def test_on_to_a_third_project_and_back(self):
        self.move("blog")
        self.lead.run("send", "--to", "mover", "--no-bell", "their harbour is green")
        self.mover.run("read")
        self.claude(3, self.folder("code/lab"), "rob")
        old = ["T1@shop mover@shop: open -> done; agreed, a blue harbour", "mover@shop#1 you@shop -> mover@shop: the harbour shall be blue",
               "mover@shop/sent#1 mover@shop -> lead@blog: our harbour is blue", "you@shop#1 mover@shop -> you@shop: the harbour is blue then"]
        green = "mover@blog#1 lead@blog -> mover@blog: their harbour is green"
        self.move("lab", "lead")
        self.assertEqual(self.found(self.mover.run("find", "harbour")[0]), sorted([*old, green]))
        self.assertEqual([*self.bus.glob("@blog-*/*/before.json")], [])  # whoever has the name in blog now has not come from shop
        self.lead.run("join", "lead", "--here")
        self.move("blog", "rob")
        self.assertEqual(self.found(self.mover.run("find", "harbour")[0]), sorted([*old, green.replace("@blog", "")]))


del Projects
