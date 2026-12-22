"""Polling a passing state must return the observation that ended the wait."""
import unittest

from harness import Bus


class WaitFor(unittest.TestCase):
    def test_a_state_seen_only_once_counts_as_seen(self):
        seen = ["bell"]
        states = iter([seen, []])
        self.assertIs(Bus().wait_for(lambda: next(states)), seen)

    def test_the_deadline_uses_the_last_observation(self):
        states = iter([False, True])
        self.assertFalse(Bus().wait_for(lambda: next(states), 0))
