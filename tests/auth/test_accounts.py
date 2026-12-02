import types
import unittest

import httpx
from supabase_auth.errors import AuthApiError, AuthWeakPasswordError

from preppath.auth import accounts
from preppath.auth.accounts import AuthError, SupabaseAccounts, User


class CheckTest(unittest.TestCase):
    def test_username_from_what_students_type(self):
        for typed in ("abcd24", " ABCD24 ", "abcd24@iitk.ac.in", "AbCd24@IITK.AC.IN"):
            with self.subTest(typed=typed):
                self.assertEqual(accounts.username_from(typed), "abcd24")
        self.assertEqual(accounts.email_for("ab.cd_e-24"), "ab.cd_e-24@iitk.ac.in")

    def test_other_addresses_and_odd_names_are_refused(self):
        for typed in ("abcd24@gmail.com", "abcd24@iitk.ac.in.evil.com", "abcd24@cse.iitk.ac.in",
                      "", "  ", ".abcd", "ab cd", "ab'cd", "a" * 65, "abçd"):
            with self.subTest(typed=typed), self.assertRaises(AuthError):
                accounts.username_from(typed)

    def test_codes(self):
        self.assertEqual(accounts.check_code(" 123 456 "), "123456")
        for code in ("12345", "12345678901", "12a456", "١٢٣٤٥٦", ""):
            with self.subTest(code=code), self.assertRaises(AuthError):
                accounts.check_code(code)

    def test_passwords(self):
        accounts.check_password("a good long one", "abcd24")
        for password in ("short", "", "my abcd24 password"):
            with self.subTest(password=password), self.assertRaises(AuthError):
                accounts.check_password(password, "abcd24")


class FakeAuth:
    """Mimics supabase.auth: returns `result` or raises `error` for every call."""

    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result, error, []

    def __getattr__(self, name):
        def call(*args):
            self.calls.append((name, args))
            if self.error:
                raise self.error
            return self.result
        return call


def response(user_id="u1", email="abcd24@iitk.ac.in"):
    return types.SimpleNamespace(user=types.SimpleNamespace(id=user_id, email=email))


def connected(result=None, error=None):
    auth = FakeAuth(result, error)
    return SupabaseAccounts(types.SimpleNamespace(auth=auth)), auth


class SupabaseAccountsTest(unittest.TestCase):
    def test_calls_and_results(self):
        found, auth = connected(response())
        found.send_code("abcd24@iitk.ac.in")
        self.assertEqual(found.verify_code("abcd24@iitk.ac.in", "123456"), User("u1", "abcd24@iitk.ac.in"))
        found.set_password("a good long one")
        found.sign_in("abcd24@iitk.ac.in", "a good long one")
        self.assertEqual([name for name, _ in auth.calls],
                         ["sign_in_with_otp", "verify_otp", "update_user", "sign_in_with_password"])
        self.assertEqual(auth.calls[0][1][0],
                         {"email": "abcd24@iitk.ac.in", "options": {"should_create_user": True}})
        self.assertEqual(auth.calls[1][1][0]["type"], "email")

    def test_supabase_errors_become_plain_messages(self):
        cases = (
            (AuthApiError("Invalid login credentials", 400, "invalid_credentials"), "Wrong username or password"),
            (AuthApiError("Token has expired or is invalid", 403, "otp_expired"), "wrong or has expired"),
            (AuthApiError("Rate limit", 429, "over_email_send_rate_limit"), "Too many emails"),
            (AuthApiError("slow down", 429, None), "Too many attempts"),
            (AuthApiError("Only @iitk.ac.in accounts can sign up.", 403, None), "Only @iitk.ac.in"),
            (AuthApiError("Email address not authorized", 400, "email_address_not_authorized"),
             "email service is not set up"),
            (AuthWeakPasswordError("weak", 422, ["length"]), "too weak"),
            (AuthApiError("something new", 500, "unexpected_failure"), "Login failed"),
            (httpx.ConnectError("no route"), "could not be reached"),
            (OSError("network down"), "could not be reached"),
        )
        for error, message in cases:
            with self.subTest(message=message):
                found, _ = connected(error=error)
                with self.assertRaisesRegex(AuthError, message):
                    found.sign_in("abcd24@iitk.ac.in", "a good long one")

    def test_programming_errors_are_not_hidden(self):
        found, _ = connected(error=KeyError("bug"))
        with self.assertRaises(KeyError):
            found.send_code("abcd24@iitk.ac.in")

    def test_current_user_and_sign_out(self):
        session = types.SimpleNamespace(user=response().user)
        found, _ = connected(session)
        self.assertEqual(found.current_user(), User("u1", "abcd24@iitk.ac.in"))
        self.assertEqual(found.current_user().username, "abcd24")
        self.assertIsNone(connected(None)[0].current_user())
        self.assertIsNone(connected(error=OSError("down"))[0].current_user())
        connected(error=OSError("down"))[0].sign_out()  # never raises


if __name__ == "__main__":
    unittest.main()
