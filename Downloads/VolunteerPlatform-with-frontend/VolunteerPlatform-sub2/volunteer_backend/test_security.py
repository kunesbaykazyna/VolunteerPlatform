"""Tests for the Architecture & Security part. Run: python -m unittest test_security.py"""

import unittest

from fastapi import HTTPException

from login_guard import LoginGuard
import psycopg2.errors

from main import ensure_login_role, safe_error_detail


class LoginRoleTests(unittest.TestCase):
    def test_same_role_can_sign_in(self):
        ensure_login_role("volunteer", "volunteer")  # no error
        ensure_login_role("organizer", "organizer")

    def test_volunteer_cannot_sign_in_as_organizer(self):
        with self.assertRaises(HTTPException) as raised:
            ensure_login_role("organizer", "volunteer")
        self.assertEqual(raised.exception.status_code, 403)
        self.assertEqual(raised.exception.detail["code"], "wrong_role")
        self.assertEqual(raised.exception.detail["actual_role"], "volunteer")

    def test_unknown_role_is_rejected(self):
        with self.assertRaises(HTTPException) as raised:
            ensure_login_role("superuser", "volunteer")
        self.assertEqual(raised.exception.status_code, 400)

    def test_admin_and_old_clients_are_not_blocked(self):
        ensure_login_role("volunteer", "admin")
        ensure_login_role(None, "organizer")


class LoginGuardTests(unittest.TestCase):
    def setUp(self):
        self.guard = LoginGuard(max_attempts=5, window=900, block=900)
        self.key = LoginGuard.make_key("1.2.3.4", " Test@Mail.com ")

    def test_email_is_normalised(self):
        self.assertEqual(self.key, "1.2.3.4|test@mail.com")

    def test_blocked_after_five_wrong_passwords(self):
        for i in range(4):
            self.guard.register_failure(self.key, now=1000 + i)
        self.assertEqual(self.guard.seconds_blocked(self.key, now=1005), 0)  # 4 mistakes: still allowed
        self.guard.register_failure(self.key, now=1005)
        self.assertGreater(self.guard.seconds_blocked(self.key, now=1006), 0)  # 5th mistake: blocked

    def test_block_ends_after_fifteen_minutes(self):
        for i in range(5):
            self.guard.register_failure(self.key, now=1000)
        self.assertEqual(self.guard.seconds_blocked(self.key, now=1000 + 901), 0)

    def test_old_mistakes_are_forgotten(self):
        for i in range(4):
            self.guard.register_failure(self.key, now=1000)
        self.guard.register_failure(self.key, now=1000 + 901)  # 15 minutes later
        self.assertEqual(self.guard.seconds_blocked(self.key, now=1000 + 902), 0)

    def test_success_clears_the_counter(self):
        for i in range(4):
            self.guard.register_failure(self.key, now=1000)
        self.guard.register_success(self.key)
        self.guard.register_failure(self.key, now=1001)
        self.assertEqual(self.guard.seconds_blocked(self.key, now=1002), 0)


class SafeErrorTests(unittest.TestCase):
    def test_database_details_are_hidden(self):
        error = Exception('relation "users" does not exist\nLINE 1: SELECT * FROM users')
        with self.assertLogs("main", level="ERROR"):
            self.assertEqual(safe_error_detail(error), "request_failed")

    def test_duplicate_becomes_simple_code(self):
        with self.assertLogs("main", level="ERROR"):
            self.assertEqual(safe_error_detail(psycopg2.errors.UniqueViolation("duplicate key")), "already_exists")

    def test_our_trigger_message_is_kept(self):
        error = psycopg2.errors.RaiseException("Project 5 is full (max capacity 10)\nCONTEXT: PL/pgSQL")
        self.assertEqual(safe_error_detail(error), "Project 5 is full (max capacity 10)")


if __name__ == "__main__":
    unittest.main()
