"""agent-turn NAME -- COMMAND: of all the agents in a project only one runs it at a time. With real programs, for what counts is what the
system does with a lock, a signal and a process that outlives its parent."""
import contextlib
import fcntl
import json
import os
import re
import runpy
import select
import signal
import socket
import subprocess
import sys
import threading
import time
from unittest import mock

from harness import Bus
from test_name_back import sid

PORT = "import socket, sys, time; s = socket.socket(); s.bind(('127.0.0.1', int(sys.argv[1]))); s.listen(); time.sleep(0.6)"  # like tests with a server
FAST = "import runpy, sys, time; real = time.monotonic; time.monotonic = lambda: real() * 100; sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')"


class Turn(Bus):
    def setUp(self):
        super().setUp()
        self.home = self.dir / "home"
        self.shop = self.repository("shop")
        self.turn = self.dir / "agent-turn"
        self.turn.unlink(missing_ok=True)
        self.turn.symlink_to(self.tool)
        self.env = {key: value for key, value in self.env.items() if key not in ("AGENT_BUS_ROOT", "AGENT_BUS_NAME", "HERDR_PANE_ID")}
        self.env.update(HOME=str(self.home), GIT_CONFIG_GLOBAL="/dev/null", PATH=f"{self.dir}:{self.env['PATH']}")

    def repository(self, name):
        folder = self.home / "code" / name
        folder.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", folder], check=True)
        return folder

    def start(self, name, *command, cwd=None, program=None, **env):
        """agent-turn as somebody starts it, with a group of its own, as Claude Code and Codex start a command."""
        args = [*(program or [sys.executable, self.turn]), name, "--", *map(str, command)]
        p = subprocess.Popen(args, cwd=cwd or self.shop, env={**self.env, **env}, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, start_new_session=True)
        self.addCleanup(self.end, p)
        return p

    @staticmethod
    def end(p):
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        p.__exit__(None, None, None)

    def python(self, name, code, *args, **kw):
        return self.start(name, sys.executable, "-c", code, *args, **kw)

    def holder(self, name="tests", code="", **kw):
        """Somebody has the turn until the file `go` is there. Its command is at work when this returns."""
        go, at_work = self.dir / f"go-{name}", self.dir / f"at-work-{name}"
        p = self.python(name, f"import os, pathlib, signal, time; {code or 'pass'}; pathlib.Path({str(at_work)!r}).write_text(str(os.getpid()))\n"
                              f"while not os.path.exists({str(go)!r}): time.sleep(0.02)", "a-word", **kw)
        self.assertTrue(self.soon(lambda: at_work.exists() and at_work.read_text()), "it did not begin")
        return p, go, int(at_work.read_text())

    @staticmethod
    def soon(what):
        end = time.monotonic() + 30
        while not (seen := what()) and time.monotonic() < end:
            time.sleep(0.02)
        return seen

    def waits(self, p, seconds=0.7):
        with self.assertRaises(subprocess.TimeoutExpired, msg="it did not wait"):
            p.wait(seconds)

    def told(self, p):
        """What it reads when it begins to wait. Until then nobody knows how far it is."""
        line = p.stderr.readline()
        self.assertIn(" has ", line)
        return line

    def ends(self, p):
        try:
            return p.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            self.fail("it did not end")

    def done(self, p, code=0):
        out, err = self.ends(p)
        self.assertEqual(p.returncode, code, err)
        return out, err

    def test_two_that_take_the_same_port(self):
        """The problem itself: both at once, and one is red without a fault."""
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = str(s.getsockname()[1])
        both = [subprocess.Popen([sys.executable, "-c", PORT, port], stderr=subprocess.PIPE) for _ in range(2)]
        self.assertEqual(sorted(p.wait(30) and bool(p.stderr.read()) for p in both), [0, True])
        for p in both:
            p.stderr.close()
        for p in [self.python("tests", PORT, port) for _ in range(3)]:
            self.done(p)

    def test_who_has_it(self):
        first, go, _ = self.holder(AGENT_BUS_NAME="codex")
        second = self.start("tests", "echo", "mine")
        self.assertRegex(self.told(second), r"^codex has tests since \d s \([Pp]ython[\d.]*\)\. This goes on when that has ended\n$")
        go.touch()
        self.done(first)
        self.assertEqual(self.done(second), ("mine\n", ""))
        chat, stranger = sid(1), sid(2)
        subprocess.run([sys.executable, self.tool, "join", "bob", "--codex", chat], cwd=self.shop, env=self.env, check=True, capture_output=True, timeout=30)
        for env, name in ({"CODEX_THREAD_ID": chat}, "bob"), ({"CODEX_THREAD_ID": stranger}, "Codex"), ({"CLAUDE_CODE_SESSION_ID": stranger}, "Claude Code"), ({}, "somebody"):
            (self.dir / "at-work-tests").unlink()
            go.unlink()
            first, _, _ = self.holder(**env)
            second = self.start("tests", "true")
            self.assertEqual(self.told(second).partition(" has ")[0], name)
            go.touch()
            self.done(second)

    def test_the_wait_is_told_once_a_minute(self):
        first, go, _ = self.holder()
        begin, second = time.monotonic(), self.start("tests", "true", program=[sys.executable, "-c", FAST, self.turn])  # a hundred seconds in one
        self.waits(second, 3)
        go.touch()
        told = self.done(second)[1].count(" has tests since ")
        self.assertTrue(2 <= told <= (time.monotonic() - begin) * 100 / 60 + 1, told)

    def test_as_without_it(self):
        """What it prints, what it reads, and how it ends."""
        p = self.python("tests", "import sys; print(sys.stdin.read().upper(), end=''); print('no', file=sys.stderr); sys.exit(3)")
        self.assertEqual((*p.communicate("given", timeout=30), p.returncode), ("GIVEN", "no\n", 3))
        self.done(self.start("tests", "true"))
        self.done(self.start("tests", "sh", "-c", "kill -9 $$"), -signal.SIGKILL)
        self.assertEqual(self.done(self.start("tests", "sh", "-c", "yes | head -1")), ("y\n", ""))
        turn = f"{sys.executable} {self.turn} tests -- true"
        self.assertEqual(self.done(self.start("a", "sh", "-c", "; ".join([turn] * 5))), ("", ""))  # one after the other: none waits for the one before
        p = self.start("tests", "sh", "-c", f"echo said; exec >&- 2>&-; while [ ! -e {self.dir}/go ]; do sleep 0.02; done")
        reader = threading.Thread(target=lambda: said.append(p.stdout.read()), daemon=True)
        said = []
        reader.start()
        reader.join(15)
        self.assertEqual(said, ["said\n"])  # nobody else has its output open
        (self.dir / "go").touch()
        self.assertEqual(p.wait(20), 0)
        (self.shop / "script").write_text("echo $1 without a first line")
        (self.shop / "script").chmod(0o755)
        self.assertEqual(self.done(self.start("tests", "./script", "also"))[0], "also without a first line\n")  # as a shell does it
        self.assertIn("no-such-program", self.done(self.start("tests", "no-such-program"), 127)[1])
        (self.shop / "notes").write_text("no program")
        self.assertIn("./notes", self.done(self.start("tests", "./notes"), 126)[1])
        self.done(self.start("tests", "true"))  # none of them kept the turn
        for closed in "<&-", ">&-", "2>&-", "<&- >&- 2>&-":
            r = subprocess.run(["bash", "-c", f"'{sys.executable}' '{self.turn}' tests -- touch ran {closed} && rm ran"], cwd=self.shop, env=self.env, capture_output=True, text=True, timeout=30)
            self.assertEqual((r.returncode, r.stderr), (0, ""), closed)
        r = subprocess.run(["bash", "-c", f"'{sys.executable}' '{self.turn}' tests -- cat <(echo handed down)"], cwd=self.shop, env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual((r.stdout, r.stderr), ("handed down\n", ""))
        ignored = f"trap '' HUP INT; exec '{sys.executable}' '{self.turn}' tests -- '{sys.executable}' -c 'import signal; print(signal.getsignal(signal.SIGHUP) == signal.getsignal(signal.SIGINT) == signal.SIG_IGN)'"
        self.assertEqual(self.ends(subprocess.Popen(["sh", "-c", ignored], cwd=self.shop, env=self.env, stdout=subprocess.PIPE, text=True))[0], "True\n")  # nohup

    def test_what_is_no_command(self):
        for args in ([], ["tests"], ["tests", "touch", "x"], ["tests", "--"], ["../x", "--", "touch", "x"], ["a/b", "--", "touch", "x"]):
            r = subprocess.run([sys.executable, self.turn, *args], cwd=self.shop, env=self.env, capture_output=True, text=True, timeout=30)
            self.assertEqual((r.returncode != 0, r.stdout, "agent-turn NAME -- COMMAND" in r.stderr), (True, "", True), args)
        self.assertIn("test:e2e", self.done(self.start("a b", "true"), 1)[1])  # which names there can be
        self.assertEqual(self.done(self.start("test:e2e", "echo", "x"))[0], "x\n")
        r = subprocess.run([sys.executable, self.tool, "turn", "tests", "--", "touch", "x"], cwd=self.shop, env=self.env, capture_output=True, text=True, timeout=30)
        self.assertNotEqual(r.returncode, 0)  # agent-bus is allowed for good, so it never runs what it is given
        self.assertFalse((self.shop / "x").exists())

    def test_a_signal_comes_once(self):
        """Whether it goes to all of the group, as Ctrl-C at a terminal does and Codex, or to agent-turn alone: twice means something else to many
        programs, and never is worse."""
        count = ("import signal, sys, time; n = []; [signal.signal(s, lambda *_: n.append(1)) for s in (signal.SIGINT, signal.SIGTERM)]; print('ready', flush=True)\n"
                 "end = time.time() + 0.8\nwhile time.time() < end: time.sleep(0.05)\nprint(len(n), flush=True); sys.exit(4)")
        for send, number in (os.kill, signal.SIGINT), (os.killpg, signal.SIGINT), (os.kill, signal.SIGTERM), (os.killpg, signal.SIGTERM):
            p = self.python("tests", count)
            self.assertEqual(p.stdout.readline(), "ready\n")
            send(p.pid, number)
            self.assertEqual(self.done(p, 4)[0], "1\n", (send, number))
        for send in lambda pid, fd: os.write(fd, b"\x03"), lambda pid, fd: os.kill(pid, signal.SIGINT):
            pid, fd = self.terminal(sys.executable, self.turn, "tests", "--", sys.executable, "-c", count)
            self.read_until(fd, "ready")
            send(pid, fd)
            self.assertRegex(self.read_until(fd, r"\d\r?\n"), r"(^|\D)1\r?\n")
            self.assertEqual(os.waitpid(pid, 0)[1] >> 8, 4)

    def terminal(self, *command):
        pid, fd = os.forkpty()
        if not pid:
            os.chdir(self.shop)
            os.execve(command[0], [*map(str, command)], self.env)
        self.addCleanup(os.close, fd)
        return pid, fd

    def read_until(self, fd, pattern, said=""):
        while not re.search(pattern, said):
            more = b""
            with contextlib.suppress(OSError):  # how Linux says that the other end is closed
                more = os.read(fd, 1000)
            self.assertTrue(more, said)
            said += more.decode()
        return said

    def test_ctrl_c_ends_a_script(self):
        (self.shop / "two").write_text(f"'{sys.executable}' '{self.turn}' tests -- sh -c 'echo ready; sleep 9'\necho went on")
        pid, fd = self.terminal("/bin/bash", "two")
        self.read_until(fd, "ready")
        os.write(fd, b"\x03")
        with contextlib.suppress(OSError):
            while os.read(fd, 1000):  # on a Mac a program does not end before somebody has read this
                pass
        self.assertEqual(os.waitpid(pid, 0)[1] & 127, signal.SIGINT)  # the script ends there, too

    def test_stopped_while_it_waits(self):
        first, go, _ = self.holder()
        for number in signal.SIGINT, signal.SIGTERM:
            second = self.start("tests", "touch", "x")
            self.told(second)
            os.kill(second.pid, number)
            self.assertNotIn("Traceback", self.done(second, -number)[1])
        go.touch()
        self.done(first)
        self.assertFalse((self.shop / "x").exists())

    def test_stopped_before_the_command_begins(self):
        """Then it does not begin. To find out who runs it takes long on this bus."""
        subprocess.run([sys.executable, self.tool, "join", "bob"], cwd=self.shop, env=self.env, check=True, capture_output=True, timeout=30)
        file, = self.home.glob(".agent-bus/@shop-*/config.json")
        file.write_text(json.dumps({**json.loads(file.read_text()), "more": [0] * 1000000}))
        p = self.start("tests", "touch", "x")
        self.assertTrue(self.soon(lambda: [*self.home.glob(".agent-bus/@turns/*/tests.lock")]))
        os.kill(p.pid, signal.SIGTERM)
        self.done(p, -signal.SIGTERM)
        self.assertFalse((self.shop / "x").exists())

    def test_term_and_a_command_that_needs_time_to_end(self):
        first, _, _ = self.holder(code=f"signal.signal(signal.SIGTERM, lambda *_: (time.sleep(1.5), pathlib.Path({str(self.dir / 'closed')!r}).touch(), os._exit(5)))")
        second = self.python("tests", f"import os; print(os.path.exists({str(self.dir / 'closed')!r}))")
        os.kill(first.pid, signal.SIGTERM)
        self.waits(second, 0.8)
        self.assertEqual(self.done(second)[0], "True\n")
        self.done(first, 5)

    def test_killed(self):
        first, _, _ = self.holder()
        second = self.start("tests", "true")
        self.told(second)
        first.kill()
        self.done(second)

    def test_a_script_without_a_first_line_has_the_turn(self):
        ready, go = self.dir / "ready", self.dir / "go"
        (self.shop / "script").write_text(f"touch {ready}; while [ ! -e {go} ]; do sleep 0.02; done")
        (self.shop / "script").chmod(0o755)
        first = self.start("tests", "./script")
        self.assertTrue(self.soon(ready.exists))
        second = self.start("tests", "true")
        self.told(second)
        self.waits(second)
        go.touch()
        self.done(second)
        self.done(first)

    def test_where_the_system_does_not_tell_the_end(self):
        """An old Linux, or a sandbox that forbids to ask it."""
        bus = runpy.run_path(str(self.tool))
        pid = int(subprocess.run(["sh", "-c", "sleep 0.6 >/dev/null 2>&1 & echo $!"], capture_output=True, text=True, check=True).stdout)  # nobody's child
        begin = time.monotonic()
        with mock.patch.object(select, "kqueue", side_effect=OSError, create=True), mock.patch.object(os, "pidfd_open", side_effect=OSError, create=True):
            bus["wait_for_end"](pid)
        self.assertTrue(0.3 < time.monotonic() - begin < 20)

    def test_a_command_that_nobody_fetches(self):
        """Its parent does not ask how it has ended, and it ended before the keeper began to look: its number is still there."""
        bus, ended = runpy.run_path(str(self.tool)), subprocess.Popen(["true"])
        self.addCleanup(ended.wait)
        state = ["ps", "-o", "stat=", "-p", str(ended.pid)]
        self.assertTrue(self.soon(lambda: subprocess.run(state, capture_output=True, text=True).stdout.startswith("Z")))
        keeper = threading.Thread(target=bus["wait_for_end"], args=[ended.pid], daemon=True)
        keeper.start()
        keeper.join(5)
        self.assertFalse(keeper.is_alive(), "it waits for ever")

    def test_stopped_by_its_name(self):
        """`pkill -f "npm test"` finds the command and what keeps the turn: that name stands in the line of each."""
        first, _, pid = self.holder(code=f"signal.signal(signal.SIGTERM, lambda *_: (time.sleep(1.5), pathlib.Path({str(self.dir / 'closed')!r}).touch(), os._exit(5)))")
        rows = subprocess.run(["ps", "-ww", "-axo", "pid=,command="], capture_output=True, text=True, check=True).stdout.splitlines()
        found = [int(row.split()[0]) for row in rows if str(self.dir / "closed") in row]
        self.assertEqual((len(found), first.pid, pid in found), (2, pid, True), rows)
        second = self.python("tests", f"import os; print(os.path.exists({str(self.dir / 'closed')!r}))")
        self.told(second)
        for each in found:
            os.kill(each, signal.SIGTERM)
        self.assertEqual(self.done(second)[0], "True\n")
        self.done(first, 5)

    def test_all_are_killed_but_what_it_had_started(self):
        """So Codex stops a command: whoever has a group of its own lives on, such as the daemon of a build tool. It keeps nobody waiting."""
        ready = self.dir / "ready"
        daemon = f"import os, time; os.fork() and os._exit(0); os.setsid(); open({str(ready)!r}, 'w').write(str(os.getpid())); time.sleep(60)"
        first = self.start("tests", "sh", "-c", f"{sys.executable} -c \"{daemon}\"; sleep 60")
        self.assertTrue(self.soon(lambda: ready.exists() and ready.read_text()))
        self.addCleanup(os.kill, int(ready.read_text()), signal.SIGKILL)
        os.killpg(first.pid, signal.SIGKILL)
        note, = self.home.glob(".agent-bus/@turns/*/tests.json")
        self.assertTrue(self.soon(lambda: "run" not in json.loads(note.read_text())))
        self.done(self.start("tests", "true"))

    def test_inside_its_own_turn(self):
        inner = [sys.executable, self.turn, "tests", "--", "echo", "inside"]
        self.assertEqual(self.done(self.start("tests", *inner)), ("inside\n", ""))
        self.done(self.start("tests", *inner[:-2], "no-such-program"), 127)
        self.assertEqual(self.done(self.start("TESTS", *inner))[0], "inside\n")
        first, go, _ = self.holder()
        second = self.start("Tests", "true")
        self.told(second)
        go.touch()
        self.done(second)

    def test_another_turn_inside(self):
        """`make check` with a turn round `lint` and one round `tests`: that is no fault."""
        first, go, _ = self.holder("lint")
        turn = f"{sys.executable} {self.turn}"
        second = self.start("check", "sh", "-c", f"{turn} tests -- echo tested && {turn} lint -- echo linted")
        self.assertIn(" has lint since ", self.told(second))
        go.touch()
        self.assertEqual(self.done(second)[0], "tested\nlinted\n")

    def test_whoever_waits_no_more_is_in_no_circle(self):
        """`check` has waited for `lint` and gone on. So whoever has `lint` now may wait for `check`."""
        first, go, _ = self.holder("lint")
        passed, end = self.dir / "passed", self.dir / "end"
        turn = f"{sys.executable} {self.turn}"
        check = self.start("check", "sh", "-c", f"{turn} lint -- touch {passed}; while [ ! -e {end} ]; do sleep 0.02; done")
        self.told(check)
        go.touch()
        self.assertTrue(self.soon(passed.exists))
        self.assertEqual([*self.home.glob(".agent-bus/@turns/*.wait")], [])
        lint = self.start("lint", sys.executable, self.turn, "check", "--", "echo", "both")
        self.told(lint)
        end.touch()
        self.assertEqual(self.done(lint)[0], "both\n")
        self.done(check)

    def test_a_waiter_that_was_killed(self):
        """`check` goes on without it, and ends. So whoever has `lint` now may wait for `check`."""
        first, go, _ = self.holder("lint")
        pid, end = self.dir / "pid", self.dir / "end"
        turn = f"{sys.executable} {self.turn}"
        check = self.start("check", "sh", "-c", f"{turn} lint -- true & echo $! > {pid}; wait; while [ ! -e {end} ]; do sleep 0.02; done")
        self.told(check)
        os.kill(int(pid.read_text()), signal.SIGKILL)
        go.touch()
        self.done(first)
        lint = self.start("lint", sys.executable, self.turn, "check", "--", "echo", "both")
        self.told(lint)
        end.touch()
        self.assertEqual(self.done(lint)[0], "both\n")
        self.done(check)
        self.assertEqual([*self.home.glob(".agent-bus/@turns/*.wait")], [])

    def test_a_real_circle(self):
        """Each has what the other one waits for. One of them is told, and the other one gets its turn."""
        both = []
        for mine, other in ("a", "b"), ("b", "a"):
            ready, there = self.dir / f"ready-{mine}", self.dir / f"ready-{other}"
            both.append(self.start(mine, "sh", "-c", f"touch {ready}; while [ ! -e {there} ]; do sleep 0.02; done; exec {sys.executable} {self.turn} {other} -- echo {mine}"))
        ends = [(self.ends(p), p.returncode) for p in both]
        self.assertEqual(sorted(bool(code) for _, code in ends), [False, True], ends)
        (out, err), _ = next(end for end in ends if end[1])
        self.assertEqual(out, "")
        self.assertRegex(err, r"(?m)^nothing was run: whoever has [ab] waits for [ab], which this command is inside of")

    def test_a_circle_of_three_and_none_of_two_that_wait_for_the_same(self):
        ready = [self.dir / f"ready-{n}" for n in "abc"]
        wait = "; ".join(f"while [ ! -e {file} ]; do sleep 0.02; done" for file in ready)
        three = [self.start(mine, "sh", "-c", f"touch {self.dir}/ready-{mine}; {wait}; exec {sys.executable} {self.turn} {other} -- true") for mine, other in ("ab", "bc", "ca")]
        self.assertEqual(sorted(bool(self.ends(p) and p.returncode) for p in three), [False, False, True])
        first, go, _ = self.holder("d")
        two = [self.start(mine, sys.executable, self.turn, "d", "--", "true") for mine in "ef"]
        for p in two:
            self.told(p)
        go.touch()
        for p in two:
            self.done(p)

    def test_what_is_left_in_the_background(self):
        """A server does not keep the turn. A watcher that asks for it later has it no more, and waits like everybody."""
        later, go_on = self.dir / "later", self.dir / "go-on"
        watcher = f"while [ ! -e {go_on} ]; do sleep 0.02; done; {sys.executable} {self.turn} tests -- touch {later}"
        self.done(self.start("tests", "sh", "-c", f"({watcher}) </dev/null >/dev/null 2>&1 & exit 0"))
        first, go, _ = self.holder()
        go_on.touch()
        time.sleep(1)
        self.assertFalse(later.exists(), "it went on beside the one that has the turn")
        go.touch()
        self.done(first)
        self.assertTrue(self.soon(later.exists))

    def test_left_over_from_a_run_that_has_ended(self):
        """It asks again at the moment when the next one has the turn and has not said so yet: here this test has the lock, and says nothing."""
        mark, go = self.dir / "mark", self.dir / "go"
        code = f"import os, pathlib, time; pathlib.Path({str(mark)!r}).write_text(os.environ['AGENT_TURN'])\nwhile not os.path.exists({str(go)!r}): time.sleep(0.02)"
        for killed in False, True:
            first = self.python("tests", code)
            self.assertTrue(self.soon(lambda: mark.exists() and mark.read_text()))
            if killed:
                first.kill()
                first.wait(30)
            go.touch()
            file, = self.home.glob(".agent-bus/@turns/*/tests.lock")
            with open(file, "a") as lock:
                self.assertIsNone(fcntl.flock(lock, fcntl.LOCK_EX))
                left = self.start("tests", "true", AGENT_TURN=mark.read_text())
                self.assertRegex(self.told(left), "^somebody has tests. This")
            self.done(left)
            mark.unlink()
            go.unlink()
        self.done(self.start("tests", "true", AGENT_TURN=""))

    def test_whose_turn_it_is(self):
        """Each project has its own; its worktrees and the folders in it are the same one. Nobody has to have joined."""
        blog, tree = self.repository("blog"), self.home / "code/shop-2"
        git = ["git", "-C", self.shop, "-c", "user.name=a", "-c", "user.email=a@b.c"]
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        subprocess.run([*git, "worktree", "add", "-q", tree], check=True, capture_output=True)
        (self.shop / "web").mkdir()
        first, go, _ = self.holder()
        self.done(self.start("tests", "true", cwd=blog))
        self.done(self.start("build", "true"))
        others = [self.start("tests", "true", cwd=folder) for folder in (tree, self.shop / "web")]
        for p in others:
            self.told(p)
        go.touch()
        for p in others:
            self.done(p)

    def test_one_bus_for_everything(self):
        self.done(self.start("tests", "true", AGENT_BUS_ROOT=str(self.root)))
        self.assertEqual((len([*self.root.glob("@turns/*/tests.lock")]), (self.home / ".agent-bus").exists()), (1, False))

    def test_a_damaged_note(self):
        """The lock says whose turn it is, a note only what is told."""
        note = '{"run": "a", "who": "codex", "program": "npm", "since": %s}'
        for damage in "[]", "{", "[" * 100000, note % '"noon"', note % "null", note % "[]", note % "Infinity", '{"run": "a", "since": 1}', b"\xff\xfe{":
            first, go, _ = self.holder()
            for file in self.home.glob(".agent-bus/@turns/*/tests.json"):
                file.write_bytes(damage if isinstance(damage, bytes) else damage.encode())
                (file.parent.parent / "left.wait").write_bytes(file.read_bytes())
            second = self.start("check", sys.executable, self.turn, "tests", "--", "true")
            self.assertEqual(self.told(second), "somebody has tests. This goes on when that has ended\n")
            go.touch()
            self.done(second)
            self.done(first)
            (self.dir / "at-work-tests").unlink()
            go.unlink()

    def test_a_damaged_note_of_one_who_waits(self):
        """Its lock is held, so it counts as one who waits; what it says counts for nothing, and stops nobody."""
        first, go, _ = self.holder("lint")
        file = next(self.home.glob(".agent-bus/@turns/*/lint.lock")).parent.parent / "other.wait"
        with open(file, "wb") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            waits = []
            for damage in b"", b"{", b"[]", b"5", b"null", b"\xff", b"[" * 100000, b'{"for": "x/lint"}', b'{"for": "x/lint", "inside": 5}', b'{"for": 5, "inside": {}}':
                file.write_bytes(damage)
                waits.append(self.start("check", sys.executable, self.turn, "lint", "--", "true"))
                self.told(waits[-1])
                os.killpg(waits[-1].pid, signal.SIGKILL)
            last = self.start("check", sys.executable, self.turn, "lint", "--", "echo", "linted")
            self.told(last)
            go.touch()
            self.assertEqual(self.done(last)[0], "linted\n")
        self.done(first)

    def test_a_folder_without_git(self):
        plain = self.home / "plain"
        (plain / "web").mkdir(parents=True)
        subprocess.run([sys.executable, self.tool, "join", "bob"], cwd=plain, env=self.env, check=True, capture_output=True, timeout=30)
        first, go, _ = self.holder(cwd=plain)
        second = self.start("tests", "true", cwd=plain / "web")
        self.told(second)
        go.touch()
        self.done(second)

    def test_where_it_may_not_write(self):
        """The sandbox of Codex without --add-dir. To run it all the same would be a lie."""
        self.done(self.start("tests", "true"))
        note, = self.home.glob(".agent-bus/@turns/*/tests.json")
        self.assertTrue(self.soon(lambda: "run" not in json.loads(note.read_text())))  # then nobody is at work there any more
        places = [self.home / ".agent-bus", *(self.home / ".agent-bus").rglob("*")]
        for place in places:
            place.chmod(0o555 if place.is_dir() else 0o444)
        self.addCleanup(lambda: [place.chmod(0o755) for place in places])
        for name in "tests", "build":
            out, err = self.done(self.start(name, "touch", "x"), 1)
            self.assertRegex(err, r"^nothing was run: cannot write .*--add-dir")
        self.assertFalse((self.shop / "x").exists())

    def test_join_names_the_turns(self):
        def join(folder):
            return subprocess.run([sys.executable, self.tool, "join", "bob"], cwd=folder, env=self.env, check=True, capture_output=True, text=True, timeout=30).stdout
        self.assertNotIn("agent-turn", join(self.shop))
        self.done(self.start("tests", "echo", "two words"))
        self.assertIn("\n  tests (echo): when you need it, agent-turn tests -- your command\n", join(self.shop))
        self.assertNotIn("agent-turn", join(self.repository("blog")))
        for command in ["/usr/bin/env", "TOKEN=abc", "true"], ["true", "postgres://app:abc@localhost/shop"], ["true", "-pabc", "shop"], ["true", "abc"]:
            self.done(self.start("db", *command))
            said = join(self.shop)  # a word behind the program can be a password
            self.assertIn(f"\n  db ({command[0].split('/')[-1]}): ", said)
            self.assertNotIn("abc", said)
        for name, mode in ("run.sh", 0o755), ("abc", 0o644):
            (self.shop / name).write_text("#!/bin/sh\n")
            (self.shop / name).chmod(mode)
        self.done(self.start("db", "./run.sh"))
        for typed, code in (["TOKEN=abc", "npm", "test"], 127), (["mysql -pabc shop"], 127), (["./abc"], 126):  # what cannot be started takes no turn
            self.done(self.start("db", *typed), code)
            said = join(self.shop)
            self.assertIn("\n  db (run.sh): ", said)
            self.assertNotIn("abc", said)
        self.assertEqual([file for file in self.home.rglob("*.json") if "abc" in file.read_text()], [])
