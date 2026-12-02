import unittest
from unittest import mock

from preppath import config
from preppath.auth.limits import Limiter, SessionClock, wait_text


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class LimiterTest(unittest.TestCase):
    def test_limit_per_key_in_a_sliding_window(self):
        clock = Clock()
        limiter = Limiter(2, 60, clock)
        limiter.record("a")
        limiter.record("a")
        self.assertEqual(limiter.wait_seconds("a"), 60)
        self.assertEqual(limiter.wait_seconds("b"), 0)
        clock.now += 30
        self.assertEqual(limiter.wait_seconds("a"), 30)
        clock.now += 30
        self.assertEqual(limiter.wait_seconds("a"), 0)  # the first events left the window

    def test_clear_after_success(self):
        limiter = Limiter(1, 60, Clock())
        limiter.record("a")
        limiter.clear("a")
        self.assertEqual(limiter.wait_seconds("a"), 0)

    def test_wait_text(self):
        self.assertIn("1 minute.", wait_text(5))
        self.assertIn("15 minutes.", wait_text(900))


class SessionClockTest(unittest.TestCase):
    def test_idle_and_long_sessions_expire(self):
        clock = Clock()
        session = SessionClock(clock)
        clock.now += config.SESSION_IDLE_MINUTES * 60 - 1
        self.assertFalse(session.expired())
        session.touch()
        clock.now += config.SESSION_IDLE_MINUTES * 60 + 1
        self.assertTrue(session.expired())

    def test_a_busy_session_still_ends_after_the_maximum(self):
        clock = Clock()
        session = SessionClock(clock)
        with mock.patch.object(config, "SESSION_IDLE_MINUTES", 10):
            for _ in range(config.SESSION_MAX_HOURS * 6):
                clock.now += 600
                self.assertFalse(session.expired())
                session.touch()
            clock.now += 1
            self.assertTrue(session.expired())


if __name__ == "__main__":
    unittest.main()
