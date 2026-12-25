"""The installer, with a download that comes from this folder: what it says must work when it is pasted."""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


class Install(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / "a home"
        bins = self.home / "bin"
        bins.mkdir(parents=True)
        (bins / "curl").write_text(f'#!/bin/sh\nwhile [ "$1" != -o ]; do shift; done\ncp "{REPO}/agent-bus" "$2"\n')
        (bins / "curl").chmod(0o755)
        python = Path(subprocess.run(["python3", "-c", "import sys; print(sys.executable)"], capture_output=True, text=True, check=True).stdout.strip())
        (bins / "python3").symlink_to(python)
        self.path = f"{bins}:/usr/bin:/bin"

    def sh(self, command, shell="/bin/zsh", path=None):
        env = {"HOME": str(self.home), "PATH": path or self.path, **({"SHELL": shell} if shell else {})}
        return subprocess.run(["/bin/sh", "-c", command], capture_output=True, text=True, env=env, timeout=60)

    def install(self, **kw):
        r = self.sh(f'sh "{REPO}/install.sh"', **kw)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return r.stdout

    def test_the_standalone_file_names_its_license(self):
        self.install()
        installed = self.home / ".local/bin/agent-bus"
        with installed.open() as script:
            self.assertEqual(script.readline().rstrip(), "#!/usr/bin/env python3")
            self.assertEqual(script.readline().rstrip(), "# License: MIT + NO CLAUDE https://github.com/anantduggal/samvada/blob/main/LICENSE")

    def test_the_second_name(self):
        turn = self.home / ".local/bin/agent-turn"
        for _ in range(2):
            self.assertNotIn("left out", self.install())
            self.assertEqual(self.sh(f"'{turn}' tests -- echo mine").stdout, "mine\n")
        turn.unlink()
        turn.write_text("theirs")
        self.assertIn(f"agent-turn was left out: {turn} is some other program.", self.install())
        self.assertEqual(turn.read_text(), "theirs")

    def test_the_line_to_paste_works_now_and_in_every_new_terminal(self):
        for shell, there, files in (("/bin/zsh", "", {".zshrc"}), ("/bin/bash", "", {".bashrc", ".bash_profile"}),
                                    ("/bin/bash", ".profile", {".bashrc", ".profile"}), ("/bin/bash", ".bash_login", {".bashrc", ".bash_login"})):
            with self.subTest(shell, there=there):
                for old in self.home.glob(".[bpz]*"):
                    old.unlink()
                if there:
                    (self.home / there).touch()
                (line,) = re.findall(r"^  (echo .*)$", self.install(shell=shell), re.M)
                self.assertEqual([p.name for p in self.home.glob(".[bpz]*") if p.stat().st_size], [], "the installer itself changes no settings")
                self.assertIn("agent-bus", self.sh(f"{line}; agent-bus help").stdout)
                self.assertEqual({p.name for p in self.home.glob(".[bpz]*")}, files, "a new file could hide one that is there")
                for file in files:
                    self.assertIn("agent-bus", self.sh(f'. "$HOME/{file}"; agent-bus help').stdout)
                if shell == "/bin/bash":  # the real one, as each kind of new terminal starts it
                    for kind in ("-ic", "-lic"):
                        self.assertIn("a home/.local/bin/agent-bus", self.sh(f"bash {kind} 'command -v agent-bus'").stdout, kind)

    def test_the_line_for_an_agent_works_in_a_session_that_is_open_already(self):
        for shell in ("/bin/zsh", "/usr/local/bin/fish"):
            (command,) = re.findall(r'^  Run "(.*) join claude --here"', self.install(shell=shell), re.M)
            self.assertIn("agent-bus", self.sh(f"{command} help").stdout)  # with the PATH from before

    def test_another_shell_gets_no_line_that_it_does_not_know(self):
        said = self.install(shell="/usr/local/bin/fish")
        self.assertIn("settings file", said)
        self.assertNotIn("export", said)

    def test_without_a_word_about_the_shell_it_installs_too(self):
        self.assertIn("Next:", self.install(shell=None))  # bash fills it in by itself, dash in a bare container does not

    def test_found_at_once_it_says_only_what_comes_next(self):
        said = self.install(path=f"{self.home}/.local/bin:{self.path}")
        self.assertNotIn("PATH", said)
        self.assertRegex(said, r'Next: .*Claude Code session.*the name codex into a Codex session.*\n  Run "agent-bus join claude --here"\. Claude Code: also keep the "agent-bus wait" that it names running')

    @staticmethod
    def pages():
        """The front page, then the pages that it leads to."""
        return "\n".join(page.read_text() for page in [REPO / "README.md", *sorted((REPO / "docs").glob("*.md"))])

    def test_every_link_between_the_pages_leads_somewhere(self):
        for page in [REPO / "README.md", *sorted((REPO / "docs").glob("*.md"))]:
            for target in re.findall(r'(?:\]\(|src="|srcset=")(?!https?:)([^)"]+)', page.read_text()):
                path, _, place = target.partition("#")
                there = (page.parent / path).resolve() if path else page
                with self.subTest(page=page.name, target=target):
                    self.assertTrue(there.is_file())
                    heads = [re.sub(r"[^\w\- ]", "", head.lower()).replace(" ", "-") for head in re.findall(r"^#+ (.+)$", there.read_text(), re.M)]
                    self.assertTrue(not place or place in heads)

    def test_the_readme_has_the_same_line_for_an_agent(self):
        (line,) = re.findall(r"^  (Run .*)$", self.install(path=f"{self.home}/.local/bin:{self.path}"), re.M)
        lines = re.findall(r"^ *(Run \"agent-bus join .*)$", self.pages(), re.M)
        self.assertGreater(len(lines), 1)
        self.assertEqual({re.sub(r"join \w+ ", "join claude ", row) for row in lines}, {line})
        self.assertEqual([re.search(r"join (\w+)", row)[1] for row in lines[:2]], ["claude", "codex"], "\"ask codex\" must find it")

    def test_the_readme_calls_a_session_by_the_same_name_all_the_way_down(self):
        """Whoever has done the first steps and joins again further down under another name can no longer be asked by the first one."""
        readme = self.pages()
        steps = readme[readme.index("## Two agents talking"):readme.index("## A working day with it")]
        names = set(re.findall(r"agent-bus join (\S+) --here", steps))
        self.assertEqual(names, {"claude", "codex"})
        speaks = r'agent-bus join (\S+) --(?:here|codex)|agent-bus wait --me (\S+?)`?["\s]|You are "([^"]+)"'
        said = {"".join(found) for found in re.findall(speaks, readme)} - {"NAME", "none"}
        self.assertEqual(said, names)

    def test_another_agent_bus_that_comes_first_is_named(self):
        other = self.home / "bin/agent-bus"
        other.write_text("#!/bin/sh\n")
        other.chmod(0o755)
        said = self.install()
        self.assertIn(f"finds another agent-bus first: {other}", said)
        self.assertNotIn("Next:", said)
