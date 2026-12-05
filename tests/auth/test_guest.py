"""The shared guest account's helpers (preppath/auth/guest.py)."""

import re
import unittest

from preppath import config
from preppath.auth import guest


class GuestTest(unittest.TestCase):
    def test_the_password_comes_from_the_settings_or_there_is_no_guest(self):
        self.assertEqual(guest.password({config.GUEST_PASSWORD_SETTING: " a guest password 1 "}),
                         "a guest password 1")
        self.assertEqual(guest.password({}), "")
        self.assertEqual(guest.password({config.GUEST_PASSWORD_SETTING: "  "}), "")

    def test_only_the_guest_username_is_the_guest(self):
        self.assertTrue(guest.is_guest("guest"))
        for name in ("guest2", "Guest", "teststudent9", ""):
            self.assertFalse(guest.is_guest(name), name)

    def test_new_keys_are_valid_and_different(self):
        keys = {guest.new_key() for _ in range(50)}
        self.assertEqual(len(keys), 50)
        self.assertTrue(all(guest.valid_key(k) for k in keys))

    def test_odd_keys_are_refused(self):
        for value in (None, 5, "", "short", "a" * 65, 'abcdefghijklmnopqrstuvwxyz"; alert(1)//',
                      "abcdefghijklmnopqrstuvwxyz;Path=/x", "abcdefghijklmnopqrstuvwx yz"):
            self.assertFalse(guest.valid_key(value), value)

    def test_the_browser_script_holds_only_constants_and_checks_the_offered_key(self):
        js = guest.BROWSER_KEY_JS
        self.assertTrue(js.startswith("export default function (component) {"))
        self.assertIn(f'const NAME = "{config.GUEST_COOKIE}";', js)
        self.assertIn(f"/^{config.GUEST_KEY_PATTERN}$/.test(value)", js)
        self.assertIn(f"Max-Age={365 * 24 * 3600}; Path=/; SameSite=Lax", js)
        self.assertIn('if (!ok(key)) key = ok(data) ? data : null;', js)  # the offered key is checked too
        self.assertIn('setStateValue("guest_key", key);', js)
        self.assertNotIn("%(", js)
        self.assertNotRegex(js, r"innerHTML|eval\(|fetch\(|location\s*=")

    def test_the_database_checks_the_same_key_pattern(self):
        sql = (config.ROOT / "supabase" / "migrations" / "0010_guest_chats.sql").read_text(encoding="utf-8")
        self.assertIn(f"guest_key ~ '^{config.GUEST_KEY_PATTERN}$'", sql)
        self.assertTrue(re.fullmatch(config.USERNAME_PATTERN, config.GUEST_USERNAME))


if __name__ == "__main__":
    unittest.main()
