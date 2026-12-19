"""离线账本测试。所有目录和编号均为临时合成数据。"""
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
import tempfile
import unittest

from generation.trial_budget import TrialBudget


def _attempt(directory, case):
    budget = TrialBudget(directory, max_fen=92, max_calls=6)
    try:
        budget.reserve(case, 23)
    except ValueError:
        return None
    return case


class TrialBudgetTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "试验 #1"

    def test_reopen_rejects_changed_limits_and_duplicates(self):
        first = TrialBudget(self.path, max_fen=3000, max_calls=130)
        self.assertEqual(first.summary(), dict(calls=0, fen=0, max_fen=3000, max_calls=130))
        first.reserve("round1-case123", 23)
        for fees, calls in [(3100, 130), (3000, 129)]:
            with self.assertRaises(ValueError):
                TrialBudget(self.path, max_fen=fees, max_calls=calls)
        second = TrialBudget(self.path, max_fen=3000, max_calls=130)
        with self.assertRaises(ValueError):
            second.reserve(" round1-case123 ", 1)
        second.reserve("round2-case123", 13)
        self.assertEqual(first.summary(), dict(calls=2, fen=36, max_fen=3000, max_calls=130))
        for f in self.path.iterdir():
            self.assertNotIn(b"case123", f.read_bytes())

    def test_calls_and_cost_are_independent_hard_caps(self):
        ledger = TrialBudget(self.path, max_fen=50, max_calls=2)
        ledger.reserve("one", 23)
        with self.assertRaises(ValueError):
            ledger.reserve("two", 28)
        ledger.reserve("two", 23)
        with self.assertRaises(ValueError):
            ledger.reserve("three", 1)
        self.assertEqual(ledger.summary()["fen"], 46)
        self.assertEqual(ledger.summary()["calls"], 2)

    def test_invalid_inputs_never_spend(self):
        ledger = TrialBudget(self.path, max_fen=50, max_calls=2)
        for invalid in [0, -1, 2**63, True, None, 1.0, "1"]:
            with self.assertRaises(ValueError):
                TrialBudget(self.path / "bad", max_fen=invalid, max_calls=2)
            with self.assertRaises(ValueError):
                TrialBudget(self.path / "bad", max_fen=50, max_calls=invalid)
            with self.assertRaises(ValueError):
                ledger.reserve("one", invalid)
        for invalid in ["", "   ", None, 123]:
            with self.assertRaises(ValueError):
                ledger.reserve(invalid, 23)
        self.assertEqual(ledger.summary()["calls"], 0)

    def test_unavailable_ledger_blocks_requests(self):
        ledger = TrialBudget(self.path, max_fen=50, max_calls=2)
        ledger.reserve("one", 23)
        file = self.path / "trial_budget.sqlite3"
        file.write_bytes(b"broken")
        with self.assertRaises(ValueError):
            TrialBudget(self.path, max_fen=50, max_calls=2)
        file.unlink()
        with self.assertRaises(ValueError):
            ledger.reserve("two", 23)
        self.assertFalse(file.exists())

    def test_processes_cannot_double_spend_or_bypass_cap(self):
        cases = [f"case{i // 3}" for i in range(24)]
        with ProcessPoolExecutor(3, mp_context=get_context("spawn")) as pool:
            attempts = list(pool.map(_attempt, [self.path] * len(cases), cases))
        accepted = [case for case in attempts if case is not None]
        self.assertEqual(len(accepted), 4)
        self.assertEqual(len(set(accepted)), 4)
        ledger = TrialBudget(self.path, max_fen=92, max_calls=6)
        self.assertEqual(ledger.summary(), dict(calls=4, fen=92, max_fen=92, max_calls=6))
