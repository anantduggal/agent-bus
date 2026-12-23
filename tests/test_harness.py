"""Polling a passing state must return the observation that ended the wait."""
import unittest
from unittest.mock import patch

from harness import Bus


class WaitFor(unittest.TestCase):
    def test_a_slow_start_gets_a_minute_and_no_more(self):
        with patch("harness.time") as clock:
            clock.time = clock.monotonic
            clock.monotonic.side_effect = (0, 15, 59, 60)
            states = iter([False, False, False, "too late"])
            self.assertFalse(Bus().wait_for(lambda: next(states)))
            self.assertEqual(next(states), "too late")

    def test_a_state_seen_only_once_counts_as_seen(self):
        seen = ["bell"]
        states = iter([seen, []])
        self.assertIs(Bus().wait_for(lambda: next(states)), seen)

    def test_the_deadline_uses_the_last_observation(self):
        states = iter([False, True])
        self.assertFalse(Bus().wait_for(lambda: next(states), 0))
