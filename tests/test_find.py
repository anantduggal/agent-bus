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


del Projects
