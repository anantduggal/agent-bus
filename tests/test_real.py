"""The real program on the real clock, for what world.py only plays: processes that outlive their caller, really at the same time,
real sockets, and who has a file open."""
import json
import os
import re
import runpy
import signal
import socket
import subprocess
import sys
import time

from harness import TOOL, Bus


class Real(Bus):
    def setUp(self):
        super().setUp()
        self.addCleanup(self.stop_the_rest)

    def begin(self, *args, env=None):
        p = subprocess.Popen([sys.executable, self.tool, *args], env={**self.env, **(env or {})}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(p.__exit__, None, None, None)
        self.addCleanup(p.kill)
        return p

    def soon(self, what):
        end = time.monotonic() + 30
        while not (seen := what()) and time.monotonic() < end:
            time.sleep(0.02)
        return seen

    def stop_the_rest(self):
        """A deferred bell is nobody's child; it is known by this test's folder."""
        out = subprocess.run(["ps", "-ww", "-axo", "pid=,command="], capture_output=True, text=True, check=True).stdout
        for line in out.splitlines():
            if f"{self.dir.name}/agent-bus bell" in line:
                os.kill(int(line.split()[0]), signal.SIGTERM)

    def test_a_held_bell_rings_after_its_sender_has_ended(self):
        self.cfg["agents"]["a"]["bell_s"] = 1
        self.save()
        (self.root / "a").mkdir()
        (self.root / "a/last_bell").write_text(str(time.time()))
        self.assertIn("a deferred bell rings", self.begin("send", "--to", "a", "--from", "b", "hi").communicate()[0])
        self.assertEqual(self.bells(), [])
        self.assertTrue(self.soon(self.bells))

    def test_the_watcher_rings_for_a_sender_that_cannot(self):
        blocked = self.dir / "sandbox"
        blocked.mkdir()
        (blocked / "herdr").symlink_to("/usr/bin/false")
        self.begin("ping", "--to", "g", "--watch", "30")
        self.assertTrue(self.soon((self.root / "pinger.json").exists))
        said = self.begin("send", "--to", "a", "--from", "b", "hi", env={"PATH": f"{blocked}:/usr/bin:/bin"}).communicate()[0]
        self.assertIn("the pinger rings the bell", said)
        self.assertTrue(self.soon(self.bells))

    def test_wait_ends_with_mail(self):
        p = self.begin("wait", "--me", "boss")
        self.assertTrue(self.soon((self.root / "boss/wait.lock").exists))
        self.begin("send", "--to", "boss", "--from", "a", "hi").communicate()
        self.assertIn("1 unread for boss from a", p.communicate(timeout=30)[0])

    def test_at_the_same_moment(self):
        """Six join a bus that does not exist yet, then six write to one agent: nothing is lost, each has its number, one bell rings."""
        new = self.dir / "new"
        joins = [self.begin("join", f"n{i}", "--group", "team", env={"AGENT_BUS_ROOT": str(new)}) for i in range(6)]
        self.assertEqual([p.wait(30) for p in joins], [0] * 6)
        cfg = json.loads((new / "config.json").read_text())
        self.assertEqual((len(cfg["agents"]), len(cfg["groups"]["team"])), (6, 6))
        said = "".join([p.communicate()[0] for p in [self.begin("send", "--to", "a", "--from", f"n{i}", "hi") for i in range(6)]])
        self.assertEqual(sorted(re.findall(r"^sent #(\d) to a", said, re.M)), list("123456"), said)
        self.assertEqual((len(self.inbox("a")), len(self.bells())), (6, 1))

    def test_files_are_utf8_whatever_the_locale(self):
        env = {**self.env, "LC_ALL": "en_US.ISO8859-1", "PYTHONUTF8": "0", "PYTHONIOENCODING": "utf-8", "PYTHONCOERCECLOCALE": "0"}
        for args in (("task", "add", "--owner", "a", "--pri", "P1", "--from", "a", "-"), ("board",)):
            out = subprocess.run([sys.executable, self.tool, *args], env=env, input="caf\u00e9", check=True, capture_output=True, text=True, encoding="utf-8").stdout
            self.assertIn("caf\u00e9", out)
        self.assertIn("caf\u00e9".encode(), (self.root / "board.json").read_bytes())

    def test_a_line_arrives_on_a_real_socket(self):
        path = self.dir / "s"
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(os.path.relpath(path))  # a socket's path must be short
            server.listen()
            runpy.run_path(str(TOOL))["put_line"]({"messagingSocketPath": os.path.relpath(path)}, "hi")
            with server.accept()[0] as line:
                self.assertEqual(json.loads(line.makefile().readline()), {"type": "user", "message": {"role": "user", "content": "hi"}})

    def test_who_writes_a_file(self):
        writers, path = runpy.run_path(str(TOOL))["writers"], self.dir / "chat"
        with open(path, "w") as chat:
            p = subprocess.Popen(["/bin/sleep", "600"], stdin=chat)
        try:
            with open(path):  # somebody may read along
                self.assertEqual(writers(str(path)), [str(p.pid)])
        finally:
            p.kill()
            p.wait()
        self.assertEqual(writers(str(path)), [])

