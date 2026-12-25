"""A small computer for the tests: its own clock, and commands that run in turns inside this one Python.

Every command, deferred bell and watcher is a thread, and only one of them runs at a time. `time.sleep` ends its turn, and the
clock jumps to whoever wakes next. So ten minutes take no time, and the order is the same on every machine. Files, locks and git
are the real ones. test_real.py starts the same commands as real programs."""
import contextlib
import fcntl
import importlib.machinery
import io
import itertools
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

_code = {}


def compiled(path):
    """The program, compiled once for each text and not once for each command."""
    text = Path(path).read_text()
    if text not in _code:
        _code[text] = compile(text, str(path), "exec", dont_inherit=True)
    return _code[text]


class Killed(BaseException):
    """Stopped by a signal or by os._exit, with this exit code."""


def leave(code):
    raise Killed(code)


class Shim:
    """A module with some of its names replaced."""

    def __init__(self, real, **names):
        self.__dict__.update(names, _real=real)

    def __getattr__(self, name):
        return getattr(self._real, name)


class Output:
    """The end of a pipe: reading waits for the command to finish."""

    def __init__(self, process):
        self.process = process

    def read(self):
        self.process.wait()
        return self.process.out.getvalue()

    def close(self):
        pass


class Process:
    """What `subprocess.Popen` gives, for a command that runs in the world."""

    def __init__(self, world, args, env, cwd, given, out, err):
        self.world, self.args, self.env, self.cwd, self.parent = world, args, dict(env), str(cwd or os.getcwd()), world.current
        self.pid, self.returncode, self.wake, self.ready, self.turn = next(world.pids), None, world.now, None, next(world.turns)
        self.stopped = self.killed = False
        self.stdin, self.out, self.err = io.StringIO(given or ""), out or io.StringIO(), err or io.StringIO()
        self.go = threading.Semaphore(0)
        self.thread = threading.Thread(target=self._main, daemon=True)
        world.processes.append(self)

    # what runs in the thread
    def _main(self):
        self.go.acquire()
        code = 0
        try:
            if not self.killed:
                self._run()
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 0 if e.code is None else 1
            if code and not isinstance(e.code, int):
                print(e.code, file=sys.stderr)
        except Killed as e:
            code = e.args[0]
        except KeyboardInterrupt:
            code = -signal.SIGINT
        except BaseException as e:
            traceback.print_exc()
            code = 1
            if type(e).__name__ != "Killed":  # by a test, in the middle of its work
                self.world.broken.append((self.args[1:], repr(e)))
        self.returncode = code
        self.world.back.release()

    def _run(self):
        args = [str(a) for a in self.args[1:]]
        while args[0] == "-B":
            del args[0]
        if args[0] == "-c":
            sys.argv = ["-c", *args[2:]]
            exec(compile(args[1], "<test>", "exec", dont_inherit=True), {"__name__": "__main__"})
        else:
            sys.argv = args
            names = {"__name__": "bus", "__file__": args[0]}  # not "__main__": our clock has to be in place before it starts
            exec(compiled(args[0]), names)
            self.world.connect(names)
            names["main"]()

    def pause(self, seconds=0.0, ready=None):
        self.wake, self.ready, self.turn = self.world.now + max(seconds, 0), ready, next(self.world.turns)
        self.world.back.release()
        self.go.acquire()
        if self.killed:
            raise Killed(-signal.SIGTERM)

    # what a test or another command does with it
    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        if not self.world.until(lambda: self.returncode is not None, timeout):
            raise subprocess.TimeoutExpired(self.args, timeout)
        return self.returncode

    def communicate(self, input=None, timeout=None):
        if input is not None:
            self.stdin = io.StringIO(input)
        self.wait(timeout)
        return tuple(x.getvalue() if isinstance(x, io.StringIO) else None for x in (self.out, self.err))

    @property
    def stdout(self):
        return Output(self)

    def send_signal(self, number):
        if number in (signal.SIGSTOP, signal.SIGCONT):
            self.stopped = number == signal.SIGSTOP
        elif self.returncode is None:
            self.killed = True
            self.stopped = False
            self.world.switch(self)

    def terminate(self):
        self.send_signal(signal.SIGTERM)

    kill = terminate

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.wait()


class Held:
    """Another program that has a file open."""

    def __init__(self, world, path, writes):
        self.pid, self.path, self.writes, self.stopped = next(world.pids), os.path.realpath(path), writes, False


class World:
    def __init__(self, programs=None):
        self.now, self.current, self.processes = time.time(), None, []
        self.pids, self.turns, self.back = itertools.count(100001), itertools.count(), threading.Semaphore(0)
        self.held = []
        self.programs = {"ps": self.ps, **(programs or {})}  # name of a command -> function(args, its file, timeout) -> (exit code, output, errors)
        self.sockets = {}  # path -> function(line)
        self.broken = []  # the commands that ended in an error nobody wrote: (args, error)
        self.loader = loader(self)
        self.time = Shim(time, time=lambda: self.now, monotonic=lambda: self.now, sleep=self.sleep, strftime=self.strftime,
                         gmtime=lambda at=None: time.gmtime(self.now if at is None else at),
                         localtime=lambda at=None: time.localtime(self.now if at is None else at))

    def strftime(self, form, at=None):
        return time.strftime(form, time.localtime(self.now) if at is None else at)

    # turns
    def switch(self, process):
        """Let this one run until it sleeps or ends."""
        mine = sys.stdin, sys.stdout, sys.stderr, sys.argv, importlib.machinery.SourceFileLoader, dict(os.environ), os.getcwd(), self.current
        sys.stdin, sys.stdout, sys.stderr = process.stdin, process.out, process.err
        importlib.machinery.SourceFileLoader = self.loader
        os.environ.clear()
        os.environ.update(process.env)
        with contextlib.suppress(FileNotFoundError):
            os.chdir(process.cwd)
        self.current = process
        try:
            if not process.thread.is_alive():
                process.thread.start()
            process.go.release()
            self.back.acquire()
        finally:
            sys.stdin, sys.stdout, sys.stderr, sys.argv, importlib.machinery.SourceFileLoader, env, folder, self.current = mine
            os.environ.clear()
            os.environ.update(env)
            os.chdir(folder)

    def step(self, end):
        """One turn. False when nobody wakes before `end`; then it is `end`."""
        alive = [p for p in self.processes if p.returncode is None and not p.stopped and p is not self.current]
        due = [(self.now if p.ready and p.ready() else p.wake, p.turn, p) for p in alive]
        at, _, process = min(due, default=(float("inf"), 0, None))
        if at > end:
            self.now = max(self.now, end)
            return False
        self.now = max(self.now, at)
        self.switch(process)
        return True

    def until(self, what, seconds=None):
        """Let time pass until `what` is true, for at most `seconds` on this clock."""
        end = self.now + (3600 if seconds is None else seconds)
        if self.current:  # a command waits for another one
            while not what() and self.now < end:
                self.current.pause(end - self.now, what)
            return what()
        while not (seen := what()):
            if not self.step(end):
                return what()
        return seen

    def sleep(self, seconds):
        if self.current:
            self.current.pause(seconds)
        else:
            self.advance(self.now + seconds)

    def advance(self, to):
        while self.step(to):
            pass

    # programs
    def popen(self, args, env=None, cwd=None, stdin=None, stdout=None, stderr=None, input=None, **_):
        args = [str(a) for a in args]
        env = dict(os.environ if env is None else env)
        if args[0] != sys.executable:
            return subprocess.Popen(args, env=env, cwd=cwd, stdin=stdin, stdout=stdout, stderr=stderr)
        out, err = (x if hasattr(x, "write") else None for x in (stdout, stderr))
        given = input if input is not None else stdin.read() if hasattr(stdin, "read") else None
        process = Process(self, args, env, cwd, given, out, out if stderr is subprocess.STDOUT else err)
        return process

    def run(self, args, *, env=None, cwd=None, input=None, timeout=None, check=False, capture_output=False, **kw):
        args = [str(a) for a in args]
        names = os.environ if env is None else env
        here = self.programs.get(args[0])
        if args[0] == sys.executable:
            process = self.popen(args, env=env, cwd=cwd, input=input, **kw)
            out, err = process.communicate(timeout=timeout)
            done = subprocess.CompletedProcess(args, process.returncode, out, err)
            if not self.current:
                self.advance(self.now)  # what it started gets its first turn
        elif here and (done := here(args, shutil.which(args[0], path=names.get("PATH")), timeout)):
            code, out, err = done
            done = subprocess.CompletedProcess(args, code, out, err)
            if not capture_output:  # it goes where the caller's own output goes
                sys.stdout.write(out)
                sys.stderr.write(err)
        else:
            kw = {"capture_output": capture_output, **kw}
            return subprocess.run(args, env=env, cwd=cwd, input=input, timeout=timeout, check=check, **kw)
        if check:
            done.check_returncode()
        return done

    def ps(self, args, *_):
        """This Python and whoever holds a file, as the two calls of the program want to see them."""
        if "state=" in args:
            return 0, "".join("T\n" if h.stopped else "S\n" for h in self.held if str(h.pid) == args[-1]), ""
        started = "Wed Dec 23 00:00:00 2026"
        rows = [(os.getpid(), 1, "python3"), *((h.pid, 1, "/bin/sleep") for h in self.held)]
        return 0, "".join(f"{pid} {parent} {started} {name}\n" for pid, parent, name in rows), ""

    def file_users(self, path):
        """What this Python has open: the command that asks reads, the test plays the window that writes. And what a test gave to
        others. test_real.py asks the computer."""
        yield from ((str(h.pid), h.writes) for h in self.held if h.path == path)
        file = os.stat(path)
        for number in map(int, os.listdir("/dev/fd")):
            with contextlib.suppress(OSError):
                if os.path.samestat(os.fstat(number), file):
                    writes = fcntl.fcntl(number, fcntl.F_GETFL) & os.O_ACCMODE != os.O_RDONLY
                    yield str(os.getpid() if writes or not self.current else self.current.pid), writes

    def flock(self, file, how):
        while True:
            try:
                return fcntl.flock(file, how | (0 if how & fcntl.LOCK_UN else fcntl.LOCK_NB))
            except BlockingIOError:
                if how & fcntl.LOCK_NB or not self.current:
                    raise
            self.sleep(0.01)

    def socket(self, *args):
        world = self

        class Line:
            settimeout = close = staticmethod(lambda *_: None)

            def connect(self, path):
                self.take = world.sockets.get(str(path))
                if not self.take:
                    raise ConnectionRefusedError(61, "Connection refused")

            def sendall(self, data):
                self.take(data.decode())

        return Line()

    def connect(self, names):
        """Put the clock, the turns and the stand-ins into one loaded copy of the program."""
        me = self.current
        parent = lambda: me.parent.pid if me and me.parent and me.parent.returncode is None else 1 if me and me.parent else os.getpid()
        names.update(time=self.time, subprocess=Shim(subprocess, run=self.run, Popen=self.popen), fcntl=Shim(fcntl, flock=self.flock), file_users=self.file_users,
                     os=Shim(os, getpid=lambda: me.pid if me else os.getpid(), getppid=parent, kill=self.kill, _exit=leave))
        if self.sockets:
            import socket
            names["socket"] = Shim(socket, socket=self.socket)

    def kill(self, pid, number):
        process = next((p for p in self.processes if p.pid == pid), None)
        if process is None:
            return os.kill(pid, number)
        if process.returncode is not None:
            raise ProcessLookupError(3, "No such process")
        if number:
            process.send_signal(number)

    def close(self):
        for p in self.processes:
            if p.returncode is None:
                p.terminate()


def loader(world):
    """With it `SourceFileLoader(...).exec_module(m)` in a test's own snippet gives a copy that lives in this world."""
    class Loader(importlib.machinery.SourceFileLoader):
        def exec_module(self, module):
            exec(compiled(self.path), module.__dict__)
            world.connect(module.__dict__)

    return Loader
