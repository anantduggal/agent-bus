"""Scheduling must keep every test and the original mutation witnesses."""
import unittest
from unittest.mock import patch

import run


class Runner(unittest.TestCase):
    def test_worker_count_uses_the_available_cpus(self):
        with patch.object(run.os, "sched_getaffinity", return_value={1, 2, 3, 4}, create=True):
            self.assertEqual(run.default_workers(), 8)
        with patch.object(run.os, "sched_getaffinity", return_value={1}, create=True):
            self.assertEqual(run.default_workers(), 2)
        with patch.object(run.os, "sched_getaffinity", return_value=set(range(32)), create=True):
            self.assertEqual(run.default_workers(), 12)

    def test_slow_first_without_changing_which_test_a_mutation_uses(self):
        class First(unittest.TestCase):
            def test_same(self):
                pass

        class Last(unittest.TestCase):
            def test_same(self):
                pass

        first, last = First("test_same"), Last("test_same")
        suite = unittest.TestSuite([last, unittest.TestSuite([first])])
        with patch.object(run, "timings", return_value={last.id(): 10, "gone": 1}):
            original, order = run.schedule(suite)
        self.assertEqual(original, [first.id(), last.id()])
        self.assertEqual(order, [last.id(), first.id()])
