import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("watchdog", Path(__file__).resolve().parents[1] / "macos/colima-krunkit/idle-watchdog.py")
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)

def sample(**changes):
    return dict(dict(browser_idle=True, vm_idle=True, krunkit_cpu=85,
                     browser_bytes=5*w.GIB, guest_available=w.GIB//2), **changes)

class Policy(unittest.TestCase):
    def advance(self, s, state=None, start=0, minutes=30):
        state = state or {}
        for n in range(minutes+1):
            state, action = w.decision(state, s, start+n*60)
        return state, action

    def test_idle_30_minutes(self):
        self.assertIsNone(self.advance(sample(), minutes=29)[1])
        self.assertEqual(self.advance(sample())[1], "browser")

    def test_active_client_never(self):
        self.assertIsNone(self.advance(sample(browser_idle=False), minutes=180)[1])

    def test_not_high(self):
        self.assertIsNone(self.advance(sample(krunkit_cpu=10, browser_bytes=w.GIB), minutes=60)[1])
        self.assertIsNone(self.advance(sample(krunkit_cpu=10, guest_available=2*w.GIB), minutes=60)[1])

    def test_memory_only_first_stage(self):
        state, action = self.advance(sample(krunkit_cpu=10))
        self.assertEqual(action, "browser")
        state = w.record_action(state, action, 1800)
        self.assertIsNone(self.advance(sample(krunkit_cpu=10), state, 1860, 120)[1])

    def test_escalation_and_cooldown(self):
        state, action = self.advance(sample())
        state = w.record_action(state, action, 1800)
        self.assertIsNone(self.advance(sample(), state, 1860, 58)[1])
        state, action = self.advance(sample(), state, 1860, 59)
        self.assertEqual(action, "vm")
        state = w.record_action(state, action, 5400)
        self.assertIsNone(self.advance(sample(), state, 5460, 180)[1])

    def test_quasar_connection_blocks_vm_only(self):
        state, action = self.advance(sample(vm_idle=False))
        self.assertEqual(action, "browser")
        state = w.record_action(state, action, 1800)
        self.assertIsNone(self.advance(sample(vm_idle=False), state, 1860, 180)[1])

    def test_unknown_or_gap_breaks_streak(self):
        state, _ = self.advance(sample(), minutes=29)
        state, action = w.decision(state, None, 1800)
        self.assertIsNone(action)
        self.assertIsNone(self.advance(sample(), state, 1860, 29)[1])
        state, _ = self.advance(sample(), minutes=29)
        self.assertIsNone(w.decision(state, sample(), 2400)[1])

    def test_healthy_period_rearms_but_cooldown_remains(self):
        state, action = self.advance(sample())
        state = w.record_action(state, action, 1800)
        state, _ = self.advance(sample(krunkit_cpu=0, browser_bytes=0), state, 1860, 10)
        self.assertEqual(state["phase"], 0)
        self.assertIsNone(self.advance(sample(), state, 2520, 30)[1])

if __name__ == "__main__":
    unittest.main()
