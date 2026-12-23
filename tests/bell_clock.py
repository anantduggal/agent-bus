"""A clock shared by a test's private copy of the command and its deferred bells."""
import sys
import time as real
from pathlib import Path

HERE = Path(__file__).resolve().parent


def __getattr__(name):
    return getattr(real, name)


def time():
    return float((HERE / "now").read_text())


def gmtime(at=None):
    return real.gmtime(time() if at is None else at)  # stamps go by this clock, too


def monotonic():
    # Read the start before telling the test that it can advance to this bell's deadline.
    now = time()
    if "--mark" in sys.argv:
        mark = sys.argv[sys.argv.index("--mark") + 1]
        (HERE / f"started-{mark}").touch()
    return now


def sleep(seconds):
    # Even with time held still, a replaced bell must wake to check its mark.
    real.sleep(min(seconds, 0.1))
