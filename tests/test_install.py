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

    def test_the_line_to_paste_works_now_and_in_every_new_terminal(self):
        bash = ".bash_profile" if os.uname().sysname == "Darwin" else ".bashrc"
        for shell, file in (("/bin/zsh", ".zshrc"), ("/usr/local/bin/bash", bash)):
            with self.subTest(shell):
                (line,) = re.findall(r"^  (echo .*)$", self.install(shell=shell), re.M)
                self.assertFalse((self.home / file).exists(), "the installer itself changes no settings")
                self.assertIn("agent-bus", self.sh(f"{line}; agent-bus help").stdout)
                self.assertIn("agent-bus", self.sh(f'. "$HOME/{file}"; agent-bus help').stdout)

    def test_another_shell_gets_no_line_that_it_does_not_know(self):
        said = self.install(shell="/usr/local/bin/fish")
        self.assertIn("settings file", said)
        self.assertNotIn("export", said)

    def test_without_a_word_about_the_shell_it_installs_too(self):
        self.assertIn("Next:", self.install(shell=None))  # bash fills it in by itself, dash in a bare container does not

    def test_found_at_once_it_says_only_what_comes_next(self):
        said = self.install(path=f"{self.home}/.local/bin:{self.path}")
        self.assertNotIn("PATH", said)
        self.assertRegex(said, r'Next: .*Claude Code or Codex.*\n  Run "agent-bus join builder --here"\. Messages from agent-bus')

    def test_another_agent_bus_that_comes_first_is_named(self):
        other = self.home / "bin/agent-bus"
        other.write_text("#!/bin/sh\n")
        other.chmod(0o755)
        said = self.install()
        self.assertIn(f"finds another agent-bus first: {other}", said)
        self.assertNotIn("Next:", said)
