"""Tests for the Architecture & Security part. Run: python -m unittest test_security.py"""

import unittest

from fastapi import HTTPException

from main import ensure_login_role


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


if __name__ == "__main__":
    unittest.main()
