"""The inbox stays a plain file, but old read mail leaves it for an archive beside it, and a look starts at the first new row."""
import json
import os
import re
import subprocess
import sys
import time

from harness import Bus

DAY = 86400


def stamp(days_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days_ago * DAY))


class Tidy(Bus):
    def fill(self, ages, read=None, name="boss"):
        """An inbox with one message per age in days, of which the first `read` were read."""
        d = self.root / name
        d.mkdir(exist_ok=True)
        rows = [{"ts": stamp(age), "from": "a", "to": name, "topic": "", "urgent": False, "text": f"m{i}"} for i, age in enumerate(ages, 1)]
        (d / "inbox.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        (d / "cursor").write_text(str(len(ages) if read is None else read))

    def texts(self, name="boss"):
        return [r["text"] for r in self.inbox(name)]

    def archived(self, name="boss"):
        rows = [x for p in sorted((self.root / name).glob("inbox-*.jsonl")) for x in p.read_text().splitlines()]
        for x in rows:
            self.assertNotIn("{", x[1:], "two rows in one")
        return [json.loads(x) for x in rows]

    def module(self, line, *args):
        """Run one line of Python on the tool itself."""
        code = ("import importlib.machinery, importlib.util, sys\n"
                f"l = importlib.machinery.SourceFileLoader('bus', {str(self.tool)!r})\n"
                "m = importlib.util.module_from_spec(importlib.util.spec_from_loader('bus', l))\nl.exec_module(m)\n" + line)
        return subprocess.Popen([sys.executable, "-B", "-c", code, *args], env=self.env)

    def shown(self, *args):
        return re.findall(r"^#(\d+) .*: (\S+)$", self.ok("read", "--me", "boss", *args), re.MULTILINE)

    def test_old_read_mail_leaves_by_month_and_numbers_stay(self):
        self.fill([70, 40, 9, 2])
        self.ok("read", "--me", "boss")
        self.assertEqual(self.texts(), ["m4"])
        self.assertEqual([(r["n"], r["text"]) for r in self.archived()], [(1, "m1"), (2, "m2"), (3, "m3")])
        self.assertEqual({p.name for p in (self.root / "boss").glob("inbox-*")}, {f"inbox-{stamp(d)[:7]}.jsonl" for d in (70, 40, 9)})
        self.assertIn("sent #5 to boss", self.ok("send", "--to", "boss", "--from", "a", "m5"))
        self.assertEqual(self.shown(), [("5", "m5")])
        self.assertEqual(self.shown(), [])

    def test_unread_mail_never_moves(self):
        self.fill([70, 40, 30, 20], read=2)
        self.ok("read", "--me", "boss", "--keep")
        self.assertEqual(self.texts(), ["m1", "m2", "m3", "m4"])
        self.assertEqual(self.shown(), [("3", "m3"), ("4", "m4")])
        self.assertEqual(self.texts(), [], "read just now, and old")

    def test_mail_that_came_just_before_the_tidying_stays(self):
        self.fill([70, 40, 30], read=2)
        self.assertEqual(self.module("m.tidy('boss')").wait(), 0)
        self.assertEqual(self.texts(), ["m3"])

    def test_nothing_moves_while_all_is_young(self):
        self.fill([7.5, 3, 1])
        self.ok("read", "--me", "boss")
        self.assertEqual((self.texts(), self.archived()), (["m1", "m2", "m3"], []))

    def test_read_all_shows_everything_in_order(self):
        self.fill([70, 40, 9, 2])
        self.ok("read", "--me", "boss")
        self.assertEqual(self.shown("--all"), [("1", "m1"), ("2", "m2"), ("3", "m3"), ("4", "m4")])

    def test_graph_since_reaches_into_the_archive(self):
        self.fill([70, 40, 9, 2])
        self.ok("read", "--me", "boss")
        self.assertRegex(self.ok("graph", "--since", str(24 * 50)), r"a ─+3─+▶ boss")

    def test_the_group_view_misses_nothing_and_repeats_nothing(self):
        self.cfg["groups"]["g"] = ["a", "b"]
        self.cfg["agents"]["lead"] = {"pane": None}
        self.save()
        self.fill([40, 9, 2], name="b")
        self.assertIn("m2", self.ok("read", "--group", "g", "--me", "lead", "--since", str(24 * 20)))
        self.ok("read", "--group", "g", "--me", "lead")  # its place: 3 messages seen
        self.ok("send", "--to", "b", "--from", "a", "--no-bell", "new")
        self.ok("read", "--me", "b")
        self.assertEqual(self.texts("b"), ["m3", "new"])
        out = self.ok("read", "--group", "g", "--me", "lead")
        self.assertIn("1 messages", out)
        self.assertRegex(out, "a -> b: new")

    def test_the_group_view_finds_what_left_before_it_looked(self):
        self.cfg["agents"]["lead"] = {"pane": None}
        self.save()
        self.fill([40, 9, 2], name="b")
        (self.root / "lead").mkdir()
        (self.root / "lead/looked.json").write_text(json.dumps({"g": {"seen": {"mail b": 1}, "commits": {}}}))
        self.ok("read", "--me", "b")
        out = self.ok("read", "--group", "g", "--me", "lead")
        self.assertEqual(re.findall(r"a -> b: (\S+)", out), ["m2", "m3"])

    def test_stopped_at_any_moment_nothing_is_lost_or_doubled(self):
        """Stopped after the archive was written, in full or in part, and before the inbox was replaced."""
        for part in ("all", "one", "half a row"):
            with self.subTest(part):
                for p in (self.root / "boss").glob("*") if (self.root / "boss").exists() else ():
                    p.unlink()
                self.fill([12, 11, 10, 2])
                before = (self.root / "boss/inbox.jsonl").read_text()
                self.ok("read", "--me", "boss")
                files = sorted((self.root / "boss").glob("inbox-*.jsonl"))
                whole = files[0].read_text()
                (self.root / "boss/inbox.jsonl").write_text(before)
                if part != "all":
                    first = whole.splitlines(keepends=True)[0]
                    files[0].write_text(first + (whole.splitlines()[1][:20] if part == "half a row" and len(whole.splitlines()) > 1 else ""))
                    for p in files[1:]:
                        p.unlink()
                self.ok("read", "--me", "boss")
                self.assertEqual([(r["n"], r["text"]) for r in self.archived()], [(1, "m1"), (2, "m2"), (3, "m3")])
                self.assertEqual(self.shown("--all"), [("1", "m1"), ("2", "m2"), ("3", "m3"), ("4", "m4")])

    def test_stopped_halfway_every_view_is_right(self):
        """The archive is written, in full or to the middle of a letter, and the inbox still has the same messages: at the first
        tidying, and at one after that."""
        self.ok("join", "boss", "--group", "g")
        inbox = self.root / "boss/inbox.jsonl"
        self.fill([12, 11, 11, 2])
        rows = inbox.read_text().replace("m3", "é").splitlines(keepends=True)
        for tidied in (0, 1):
            for p in (self.root / "boss").glob("*"):
                p.unlink()
            inbox.write_text("".join(rows[:tidied]), encoding="utf-8")
            (self.root / "boss/cursor").write_text(str(tidied))
            self.ok("read", "--me", "boss")
            with inbox.open("a", encoding="utf-8") as f:
                f.write("".join(rows[tidied:]))
            (self.root / "boss/cursor").write_text("4")
            self.halfway(inbox, tidied)

    def halfway(self, inbox, tidied):
        before = inbox.read_bytes()
        self.ok("read", "--me", "boss")
        archive = sorted((self.root / "boss").glob("inbox-*.jsonl"))[-1]
        whole = archive.read_bytes()
        for cut in (len(whole), whole.index("é".encode()) + 1):
            with self.subTest(tidied=tidied, cut=cut):
                inbox.write_bytes(before)
                archive.write_bytes(whole[:cut])
                (self.root / "looked.json").unlink(missing_ok=True)
                out = self.ok("read", "--group", "g", "--me", "b", "--since", "720")
                self.assertEqual([out.count(t) for t in ("m1", "m2", "é", "m4")], [1, 1, 1, 1], out)
                self.assertIn("boss", self.ok("graph", "--since", "720"))
                self.assertEqual([t for _, t in self.shown("--all")], ["m1", "m2", "é", "m4"])
                self.ok("read", "--me", "boss")
                self.assertEqual([r["n"] for r in self.archived()], [1, 2, 3])

    def test_an_inbox_deleted_after_a_tidying_does_not_bring_back_the_archive(self):
        self.ok("join", "boss", "--group", "g")
        inbox = self.root / "boss/inbox.jsonl"
        for left in ("nothing", "the first line"):
            with self.subTest(left):
                for p in (self.root / "boss").glob("*"):
                    p.unlink()
                self.fill([20] * 10 + [1] * 3)
                self.ok("read", "--me", "boss")
                self.ok("read", "--group", "g", "--me", "b")
                kept = inbox.read_text().rpartition("\n\n")[0] + "\n\n"
                inbox.unlink() if left == "nothing" else inbox.write_text(kept)
                self.ok("send", "--to", "boss", "--from", "a", "anew")
                out = self.ok("read", "--group", "g", "--me", "b")
                self.assertIn("anew", out)
                self.assertNotRegex(out, r"\bm\d")

    def test_a_line_separator_inside_a_message_is_no_new_row(self):
        self.ok("join", "boss", "--group", "g")
        self.fill([20, 2])
        inbox = self.root / "boss/inbox.jsonl"
        inbox.write_text("".join(json.dumps({**json.loads(x), "topic": "x\u2028y\u0085z"}, ensure_ascii=False) + "\n"
                                 for x in inbox.read_text().splitlines()), encoding="utf-8")
        self.ok("read", "--me", "boss")
        self.assertEqual(self.ok("read", "--me", "boss", "--all").count("m1"), 1)
        self.assertIn("m1", self.ok("read", "--group", "g", "--me", "b", "--since", "720"))
        self.ok("graph", "--since", "720")

    def test_mail_sent_while_it_is_tidied_arrives(self):
        """A sender that waits for the lock of the old file must not write into it when a new one took its place."""
        self.fill([20] * 300)
        line = ("for i in range(60):\n    m.append_message('boss', {'ts': m.utc(m.time.time() - 9e6), 'from': 'a', 'to': 'boss', 'topic': '', "
                "'urgent': False, 'text': sys.argv[1] + str(i)})\n")
        senders = [self.module(line, s) for s in "xyz"]
        got = []
        while any(p.poll() is None for p in senders):
            got += self.shown()
        got += self.shown()
        self.assertEqual([p.returncode for p in senders], [0, 0, 0])
        self.assertEqual(sorted(t for _, t in got), sorted(f"{s}{i}" for s in "xyz" for i in range(60)))
        self.assertEqual([int(n) for n, _ in got], list(range(301, 481)))
        self.assertEqual(sorted(r["n"] for r in self.archived()), list(range(1, 481)))

    def test_a_look_does_not_read_the_old_rows(self):
        self.fill([1] * 5000)
        self.ok("peek", "--me", "boss")
        text = (self.root / "boss/inbox.jsonl").read_text().replace("\n", " ", 9)  # a look that counts these again is wrong by nine
        with open(self.root / "boss/inbox.jsonl", "r+") as f:
            f.write(text)
        self.ok("send", "--to", "boss", "--from", "a", "news")
        self.assertIn("1 unread", self.ok("peek", "--me", "boss"))
        self.assertEqual(self.shown(), [("5001", "news")])

    def test_a_wrong_place_is_not_believed(self):
        self.fill([1] * 50, read=49)
        self.ok("peek", "--me", "boss")
        place = self.root / "boss/place.json"
        good, row = json.loads(place.read_text()), len(json.dumps(self.inbox("boss")[-1])) + 1
        for wrong in ("{", "[]", json.dumps({**good, "at": good["at"] + 3}), json.dumps({**good, "at": 10**9}), json.dumps({**good, "file": 1, "at": good["at"] - row}),
                      json.dumps({**good, "n": -5}), json.dumps({**good, "n": "x"})):
            place.write_text(wrong)
            self.assertEqual(self.shown("--keep"), [("50", "m50")], wrong)

    def test_an_inbox_deleted_by_hand_starts_again(self):
        self.fill([40, 9, 2])
        self.ok("read", "--me", "boss")
        (self.root / "boss/inbox.jsonl").unlink()
        self.ok("send", "--to", "boss", "--from", "a", "again")
        self.assertEqual(self.shown(), [("1", "again")])
        self.assertEqual([t for _, t in self.shown("--all")], ["again"], "numbers begin anew, so the old ones are left in their file")

    def test_an_older_agent_bus_fails_loudly_and_numbers_rightly(self):
        """It counts the lines, and reads every line that is not empty as JSON."""
        self.fill([40, 30, 9, 2])
        self.ok("read", "--me", "boss")
        lines = (self.root / "boss/inbox.jsonl").read_text().splitlines()
        self.assertEqual(len(lines), 4)
        self.assertRaises(ValueError, json.loads, next(x for x in lines if x.strip()))
        self.assertEqual((self.root / "boss/cursor").read_text(), "4")

    def test_a_link_in_place_of_the_archive_is_refused(self):
        self.fill([40, 2])
        target = self.dir / "outside"
        target.write_text("")
        os.symlink(target, self.root / f"boss/inbox-{stamp(40)[:7]}.jsonl")
        self.run_bus("read", "--me", "boss")
        self.assertEqual(target.read_text(), "")
        self.assertEqual(self.texts(), ["m1", "m2"], "what could not be archived stays")
