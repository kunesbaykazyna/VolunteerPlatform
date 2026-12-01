"""Brute-force protection for /api/login.

After 5 wrong passwords for the same email from the same IP address in 15 minutes,
that pair is blocked for 15 minutes. A successful login clears the counter.
The data lives in memory: it is reset when the server restarts (enough for this project).
"""

import threading
import time

MAX_FAILED_ATTEMPTS = 5
WINDOW_SECONDS = 15 * 60
BLOCK_SECONDS = 15 * 60


class LoginGuard:
    def __init__(self, max_attempts=MAX_FAILED_ATTEMPTS, window=WINDOW_SECONDS, block=BLOCK_SECONDS):
        self.max_attempts = max_attempts
        self.window = window
        self.block = block
        self._failures = {}  # key -> list of times of wrong passwords
        self._blocked_until = {}  # key -> time when the block ends
        self._lock = threading.Lock()  # FastAPI can handle requests in parallel

    @staticmethod
    def make_key(ip, email):
        return f"{ip}|{email.strip().lower()}"

    def seconds_blocked(self, key, now=None):
        """How many seconds this key is still blocked (0 = not blocked)."""
        now = now or time.time()
        with self._lock:
            until = self._blocked_until.get(key, 0)
            if until <= now:
                self._blocked_until.pop(key, None)
                return 0
            return int(until - now) + 1

    def register_failure(self, key, now=None):
        now = now or time.time()
        with self._lock:
            recent = [t for t in self._failures.get(key, []) if now - t < self.window]
            recent.append(now)
            if len(recent) >= self.max_attempts:
                self._blocked_until[key] = now + self.block
                recent = []
            self._failures[key] = recent

    def register_success(self, key):
        with self._lock:
            self._failures.pop(key, None)
            self._blocked_until.pop(key, None)


login_guard = LoginGuard()
