"""One line of an inbox cannot be read: a command was stopped while it wrote, the disk was full, or somebody changed the file by hand."""
import json
import re

from test_name_back import Window
from test_two_projects import Projects

DAMAGED = "this letter is damaged, so it cannot be read"


class DamagedLine(Projects):
    def setUp(self):
        super().setUp()
        self.lead, self.coder = (Window(self, n, str(self.shop)) for n in (1, 2))
        self.coder.run("join", "coder", "--here", "--group", "team")
        self.lead.run("join", "lead", "--here", "--leads", "team")
        self.root, = self.bus.glob("@shop-*")
        self.box = self.root / "coder/inbox.jsonl"

    def letter(self, text):
        self.lead.run("send", "--to", "coder", "--no-bell", text)

    def test_every_command_goes_on(self):
        """The agent hears of it once, and gets the letters before and behind it. The next letter begins a line of its own."""
        for damage in '{"ts": "2026-12-', "5\n", "[]\n", '["went"]\n', "[" * 100000 + "\n", json.dumps({"ts": "2026-12-01T00:00:00Z", "from": "lead"}) + "\n":
            with self.subTest(damage[:60]):
                self.setUp()
                self.letter("retry once")
                with open(self.box, "a") as f:
                    f.write(damage)
                self.letter("retry twice")
                for command, shown in ((("peek",), "3 unread for coder: agent-bus 1, lead 2"), (("who",), "coder"), (("graph",), "lead"),
                                       (("wait",), "3 unread for coder"), (("read", "--all"), DAMAGED)):
                    self.assertEqual(self.coder.run(*command)[1], "", command)
                    self.assertIn(shown, self.coder.run(*command)[0], command)
                for window, *command in (self.lead, "find", "retry"), (self.coder, "find", "retry"), (self.coder, "find", "--letter", "coder#3"):
                    out, err = window.run(*command)
                    self.assertEqual(err, "left out: 1 damaged line in the inbox of coder\n", command)
                    self.assertRegex(out, "(?s)retry twice.*retry once|retry once.*retry twice", command)
                read = self.coder.run("read")
                self.assertEqual(read[1], "")
                self.assertRegex(read[0], f"(?s)^#1 .*retry once\n#2 .*agent-bus: {DAMAGED}\n#3 .*retry twice\n")
                self.assertIn("no unread for coder", self.coder.run("read")[0])
                self.letter("retry a third time")
                self.assertRegex(self.coder.run("read")[0], "^#4 .*retry a third time")

    def test_a_letter_in_another_form_stays_a_letter(self):
        """Another program wrote its time in another form, or something else than text. It is read as ever, and `find` finds it. Without a time
        it is as old as the letter behind it."""
        first = "2026-12-01T00:00:00Z"
        for key, value, time in (("ts", "2026-12-01T02:00:00+02:00", first), ("ts", "2026-12-01 00:00:00.123456Z", first), ("ts", "soon", ""), ("ts", 5, ""), ("ts", None, ""),
                                 ("text", ["strange"], first), ("from", None, first), ("topic", ["a"], first), ("topic", {"a": 1}, first)):
            with self.subTest(f"{key} {value}"):
                self.setUp()
                self.letter("before")
                with open(self.box, "a") as f:
                    f.write(json.dumps({"ts": first, "from": "lead", "text": "strange", key: value}) + "\n")
                self.letter("behind")
                for command in ("peek",), ("who",), ("graph",), ("graph", "--mermaid"), ("wait",), ("find", "strange"), ("read",):
                    out, err = self.coder.run(*command)
                    self.assertEqual(err, "", command)
                    self.assertNotIn("damaged", out, command)
                    if command[0] == "find":
                        self.assertRegex(out, "^coder#2 .*strange")
                *_, (at, _), (behind, _) = re.findall(r"^#\d (\S+) (?:lead|\?).*(before|strange|behind)", out, re.M)
                self.assertEqual(at, time or behind)
                self.assertIn("no unread for coder", self.coder.run("read")[0])

    def test_it_is_as_old_as_the_letter_behind_it(self):
        """At every look, so that it is not new again and again. Where its own time can be read, that counts."""
        for line, new in ("{", True), ('{"ts": "2026-12-01T00:00:00Z"}', False):
            with self.subTest(line):
                self.setUp()
                with open(self.box, "a") as f:
                    f.write(line + "\n")
                self.letter("good evening")
                self.assertEqual("agent-bus" in self.coder.run("graph")[0], new)
                self.later(3 * 86400)
                self.assertNotIn("agent-bus", self.coder.run("graph")[0])

    def test_old_ones_go_to_the_archive(self):
        """In their order, once, and whatever comes behind them. What stood in the line is kept, for whoever can still make something of it."""
        for text in "the first", "the second":
            with open(self.box, "a") as f:
                f.write('{"ts": "2026-\n')
            self.letter(text)
            self.later(40 * 86400)
        with open(self.box, "ab") as f:
            f.write(b"\xff\n")
        self.letter("good morning")
        for _ in range(3):
            self.assertEqual(self.coder.run("read")[1], "")
        self.assertTrue(self.box.read_text(errors="replace").startswith("# the first 4 messages"))
        archives = sorted((self.root / "coder").glob("inbox-*.jsonl"))
        self.assertEqual([path.read_text().count("\n") for path in archives], [2, 2])
        self.assertIn('{\\"ts\\": \\"2026-', archives[0].read_text())
        shown = f"(?s)^#1 .*{DAMAGED}\n#2 .*the first\n#3 .*{DAMAGED}\n#4 .*the second\n#5 .*{DAMAGED}\n#6 .*good morning"
        self.assertRegex(self.coder.run("read", "--all")[0], shown)
        with open(archives[1], "a") as f:
            f.write("{\n")
        self.assertEqual(self.coder.run("read", "--all")[1], "")


del Projects
